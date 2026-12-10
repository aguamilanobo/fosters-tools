import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, call

from fastapi import FastAPI
from fastapi.testclient import TestClient
import dispatch_pancake_pilot as pilot
from dispatch_tag_queue import router

app = FastAPI()
app.include_router(router)
BASE = "/dispatch/pancake"


class PilotTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"queue.sqlite"
        self.settings = dict(FOSTERS_DISPATCH_PILOT_ENABLED="1", FOSTERS_DISPATCH_ACCOUNT="fake",
            FOSTERS_DISPATCH_PAGE="waba_demo", FOSTERS_DISPATCH_PILOT_CONVERSATION="own:demo",
            FOSTERS_DISPATCH_PILOT_TAG_ID="17", FOSTERS_DISPATCH_PILOT_START="2026-12-09T18:00:00Z",
            FOSTERS_DISPATCH_PANCAKE_PAGE_TOKEN="p"*40, FOSTERS_DISPATCH_PILOT_SECRET="k"*32,
            FOSTERS_DISPATCH_INGEST_SECRET="w"*32,FOSTERS_DISPATCH_READ_SECRET="r"*32,
            FOSTERS_DISPATCH_DB=str(self.path))
        for patcher in (patch.dict(os.environ,self.settings), patch.object(pilot,"_now",
                return_value=datetime(2026,12,9,19,tzinfo=timezone.utc)), patch.object(pilot,"_last_call",-10),
                patch.object(pilot,"monotonic",side_effect=range(100))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(app)
        self.auth={"Authorization":"Bearer "+"k"*32}
        self.read={"Authorization":"Bearer "+"r"*32}

    def sync(self, headers=None, **kwargs):
        return self.client.post(BASE+"/pilot/sync", headers=self.auth if headers is None else headers, **kwargs)

    def pending(self):
        return self.client.get(BASE+"/pilot/pending",headers=self.read).json()["items"]

    def meta(self, cid="own:demo", action="add", date="18:08:00"):
        return {"id":cid, "page_id":"waba_demo", "type":"INBOX", "tags":[{"id":17}],
                "tag_histories":[{"conversation_id":cid,"inserted_at":"2026-12-09T"+date,
                                  "payload":{"action":action,"tag":{"id":17}}}]}

    def messages(self):
        base = dict(page_id="waba_demo", conversation_id="own:demo", type="INBOX")
        return {"success":True,"conversation_id":"own:demo","conv_from":{"id":"buyer-test"},"messages":[
            base | {"id":"m-2","inserted_at":"2026-12-09T18:05:00","from":{"id":"buyer-test"},
                    "original_message":"Nombre: Persona Prueba. Departamento: Cochabamba."},
            base | {"id":"m-1","inserted_at":"2026-12-09T18:03:00","from":{"id":"buyer-test"},
                    "original_message":"Quiero una Henley blanca talle M"}],
            "customer_private_demo":"never persist this unrelated context"}

    def test_end_to_end_exact_owned_thread_sqlite_restart_and_dedup(self):
        tags = {"tags":[{"id":17,"text":"Prep. despacho"}]}
        meta = {"conversations":[self.meta(cid="another:thread"),self.meta()]}
        with patch.object(pilot.PancakeInbox,"_get",side_effect=[tags,meta,self.messages(),meta,tags,meta]) as provider:
            result = self.sync()
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["result"],"queued")
            expected_id=result.json()["id"]
            items=self.pending()
            self.assertEqual(len(items),1)
            self.assertEqual(self.client.get(BASE+'/pending',headers=self.read).json()['items'],[])
            self.assertEqual(items[0]["id"],expected_id)
            self.assertEqual(items[0]["status"],"review")
            self.assertEqual(items[0]["fields"]["ci"],"")
            self.assertEqual(items[0]["fields"]["telefono"],"")
            self.assertIn("Henley",items[0]["fields"]["pedido"])
            self.assertEqual(provider.call_args_list[2],call(1,"conversations/own%3Ademo/messages"))
            self.client = TestClient(app)
            self.assertEqual(self.sync().json(),{"result":"duplicate","id":expected_id})
            self.assertEqual(provider.call_count,6)
            self.assertNotIn(b"never persist",self.path.read_bytes())

    def test_bad_auth_disabled_wrong_body_no_upstream(self):
        with patch.object(pilot.PancakeInbox,"_get") as provider:
            self.assertEqual(self.sync(headers={}).status_code,401)
            self.assertEqual(self.sync(headers=self.read).status_code,401)
            self.assertEqual(self.sync(json={"cid":"other"}).status_code,400)
            with patch.dict(os.environ,{"FOSTERS_DISPATCH_PILOT_ENABLED":"0"}):
                self.assertEqual(self.sync().status_code,503)
            provider.assert_not_called()
            self.assertFalse(self.path.exists())

    def test_old_removed_other_thread_and_wrong_tag(self):
        tags = {"tags":[{"id":17,"text":"Prep. despacho"}]}
        with patch.object(pilot.PancakeInbox,"_get",side_effect=[tags,{"conversations":[
                self.meta(cid="other:thread"),self.meta(date="17:59:00")]},
                tags,{"conversations":[self.meta(action="remove")]},
                {"tags":[{"id":18,"text":"Prep. despacho"}]}]) as provider:
            self.assertEqual(self.sync().json(),{"result":"no_verified_tag"})
            self.assertEqual(self.sync().json(),{"result":"no_verified_tag"})
            self.assertEqual(self.sync().status_code,502)
            self.assertTrue(all("/messages" not in args.args[1] for args in provider.call_args_list))
            self.assertFalse(self.path.exists())

    def test_tag_changes_between_message_and_commit(self):
        tags = {"tags":[{"id":17,"text":"Prep. despacho"}]}
        with patch.object(pilot.PancakeInbox,"_get",side_effect=[tags,{"conversations":[self.meta()]},
                self.messages(),{"conversations":[self.meta(action="remove")]}]):
            self.assertEqual(self.sync().json(),{"result":"no_verified_tag"})
            self.assertEqual(self.pending(),[])

    def test_reuse_existing_token_requires_explicit_opt_in(self):
        env = {"FOSTERS_DISPATCH_PANCAKE_PAGE_TOKEN":"", "PANCAKE_API_TOKEN":"x"*40,
               "FOSTERS_DISPATCH_REUSE_PANCAKE_API_TOKEN":"0"}
        with patch.dict(os.environ, env), patch.object(pilot.PancakeInbox,"_get") as provider:
            self.assertEqual(self.sync().status_code,503)
            provider.assert_not_called()
            with patch.dict(os.environ,{"FOSTERS_DISPATCH_REUSE_PANCAKE_API_TOKEN":"1"}):
                provider.side_effect = [
                    {"tags":[{"id":17,"text":"Prep. despacho"}]}, {"conversations":[]}]
                self.assertEqual(self.sync().json(),{"result":"no_verified_tag"})

    def test_expired_window_uses_no_api(self):
        with patch.dict(os.environ,{"FOSTERS_DISPATCH_PILOT_START":"2026-12-07T17:00:00Z"}), \
                patch.object(pilot.PancakeInbox,"_get") as provider:
            self.assertEqual(self.sync().status_code,409)
            provider.assert_not_called()

    def test_feed_is_read_only_and_scoped_to_pilot(self):
        self.assertEqual(self.client.get(BASE+"/pilot/pending",headers=self.auth).status_code,401)
        self.assertEqual(self.client.get(BASE+"/pilot/pending?account=other",headers=self.read).status_code,400)
        self.assertEqual(self.pending(),[])
        self.assertFalse(self.path.exists())
        from dispatch_tag_queue import _db
        with _db(str(self.path)) as db:
            db.execute("INSERT INTO queue VALUES(?,?,?,?)",
                    ("pancake:waba_demo:normal-order","fake","waba_demo","{}"))
            db.commit()
        self.assertEqual(self.pending(),[])
        self.assertEqual(len(self.client.get(BASE+"/pending",headers=self.read).json()["items"]),1)
