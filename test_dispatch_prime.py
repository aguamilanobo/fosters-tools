from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import dispatch_prime as prime
import dispatch_remote_label as remote
from dispatch_tag_queue import router

app=FastAPI()
app.include_router(router)
BASE="/dispatch/pancake/prime/"
PAGE="waba_12345"
CID="waba_12345_ownedtest"
NOW=datetime(2026,12,10,16,40,tzinfo=timezone.utc)
BODY={"nombre":"Mateo prueba","departamento":"Cochabamba","sucursal":"Agencia Centro","pedido":"1 Polo negro L"}

class PrimeTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=str(Path(tmp.name)/"prime.sqlite")
        self.source=Mock()
        self.source.resolve_tag.return_value=11
        self.source.find_active_additions.return_value=[(CID,NOW-timedelta(minutes=1))]
        self.source.read_recent_messages.return_value={
            "success":True,"conversation_id":CID,"conv_from":{"id":"buyer"},
            "messages":[{"id":str(i),"conversation_id":CID,"page_id":PAGE,"type":"INBOX",
                         "from":{"id":"buyer"},"original_message":t,"inserted_at":(NOW-timedelta(minutes=5-i)).isoformat()}
                         for i,t in enumerate(["Polo negro talla L","Cochabamba","Mateo prueba"])]}
        self.now=NOW
        for ctx in [
            patch.object(prime,"_last",None),
            patch.object(prime,"_utc",side_effect=lambda:self.now),
            patch.object(prime,"_config",return_value=(self.db,PAGE,NOW-timedelta(hours=1),self.source)),
            patch.dict(os.environ,{"FOSTERS_DISPATCH_PRIME_ENABLED":"1","FOSTERS_DISPATCH_PRIME_KEY":"r"*43})]:
            ctx.start(); self.addCleanup(ctx.stop)
        self.c=TestClient(app); self.auth={"Authorization":"Bearer "+"r"*43}
    def feed(self):
        return self.c.get(BASE+"pending",headers=self.auth).json()["items"]
    def reserve(self,row,fields=BODY):
        return self.c.post(BASE+"reserve",json=[{"id":row["id"],"fields":fields}],headers=self.auth)
    def test_end_to_end_edit_confirmation_spool_marker_and_restart(self):
        first=self.feed()
        self.assertEqual(len(first),1)
        row=first[0]
        self.assertEqual(row["fields"]["pedido"],"1 × Polo negro L")
        self.assertEqual(row["fields"]["nombre"],"Mateo prueba")
        self.assertEqual(self.reserve(row,row["fields"]).status_code,422)
        self.assertEqual(self.reserve(row).status_code,200)
        self.assertEqual(self.reserve(row).status_code,409)
        self.assertEqual(self.feed()[0]["status"],"reserved")
        self.assertEqual(self.c.post(BASE+"done",json={"id":row["id"]},headers=self.auth).status_code,200)
        prime._last=None
        self.assertEqual(self.feed(),[])
        self.assertEqual(self.source.read_recent_messages.call_count,1)
        self.assertNotIn(b"Mateo prueba", self._stored_fields())
    def _stored_fields(self):
        with prime._db(self.db) as db:
            return db.execute("SELECT fields FROM prime").fetchone()["fields"].encode()
    def test_removed_tag_prevents_print_even_if_visible(self):
        row=self.feed()[0]
        self.source.find_active_additions.return_value=[]
        self.assertEqual(self.reserve(row).status_code,409)
    def test_retag_cannot_queue_same_messages_again(self):
        self.feed()
        prime._last=None
        self.source.find_active_additions.return_value=[(CID,NOW-timedelta(seconds=2))]
        self.assertEqual(self.feed(),[])
    def test_unauthenticated_has_no_provider_effect(self):
        self.assertEqual(self.c.get(BASE+"pending").status_code,401)
        self.source.resolve_tag.assert_not_called()
        self.assertFalse(Path(self.db).exists())

    def test_launch_cutoff_applies_to_tags_not_conversations_or_messages(self):
        cutoff=NOW-timedelta(minutes=3)
        prior=NOW-timedelta(minutes=4)
        self.source.find_active_additions.return_value=[
            ("older_prelaunch_tag",prior),(CID,NOW-timedelta(minutes=1))
        ]
        with patch.object(prime,"_config",return_value=(self.db,PAGE,cutoff,self.source)):
            loaded=self.feed()
        self.assertEqual(len(loaded),1)
        self.assertEqual(loaded[0]["fields"]["pedido"],"1 × Polo negro L")
        self.source.find_active_additions.assert_called_with(
            tag_id=11,since=NOW-prime.WINDOW,until=NOW,max_pages=4,by_label=True
        )
        self.source.read_recent_messages.assert_called_once()
        self.assertEqual(self.source.read_recent_messages.call_args.args, (CID,))
        self.assertIn("floor", self.source.read_recent_messages.call_args.kwargs)

    def test_existing_empty_review_backfills_without_changing_id(self):
        self.source.read_recent_messages.return_value["messages"]=[]
        blank=self.feed()[0]
        self.assertFalse(any(blank["fields"].values()))
        with prime._db(self.db) as db:
            db.execute("DELETE FROM prime_projection_v6")
            db.commit()
        self.source.read_recent_messages.return_value["messages"]=[
            {"id":"new","conversation_id":CID,"page_id":PAGE,"type":"INBOX",
             "from":{"id":"buyer"},"original_message":"Quiero hacer mi pedido:\n1 Polo negro talle L\nNombre: Ana Persona Ficticia",
             "inserted_at":(NOW-timedelta(minutes=5)).isoformat()}]
        prime._last=None
        filled=self.feed()[0]
        self.assertEqual(filled["id"],blank["id"])
        self.assertEqual(filled["fields"]["pedido"],"1 × Polo negro L")
        self.assertEqual(filled["fields"]["nombre"],"Ana Persona Ficticia")


    def test_incomplete_cached_draft_recovers_without_retag(self):
        self.source.read_recent_messages.return_value["messages"] = []
        first = self.feed()[0]
        prime._last = None
        self.assertEqual(self.feed(), [first])
        self.assertEqual(self.source.read_recent_messages.call_count, 1)
        self.source.read_recent_messages.return_value["messages"] = [
            {"id":"later_synced","conversation_id":CID,"page_id":PAGE,"type":"INBOX",
             "from":{"id":PAGE},"original_message":"Perfecto, te confirmo tu pedido de Fosters:\nNombre completo: María Pérez\nPedido:\n- 1 × Henley | Celeste | L\nDepartamento: La Paz\nTransporte: El Dorado\nSucursal: Zona Sur",
             "inserted_at":(NOW-timedelta(minutes=2)).isoformat()}]
        prime._last = None
        self.now += prime.RETRY_AFTER
        row = self.feed()[0]
        self.assertEqual(row["id"], first["id"])
        self.assertEqual(row["fields"]["nombre"],"María Pérez")
        self.assertEqual(row["fields"]["departamento"],"La Paz")
        self.assertIn("Zona Sur",row["fields"]["sucursal"])

    def test_retry_has_persistent_cap(self):
        self.source.read_recent_messages.return_value["messages"] = []
        for _ in range(prime.MAX_PROJECTIONS + 2):
            self.feed()
            prime._last = None
            self.now += prime.RETRY_AFTER
        self.assertEqual(self.source.read_recent_messages.call_count, prime.MAX_PROJECTIONS)

    def test_retry_does_not_combine_conflicting_recipients(self):
        first = self.feed()[0]
        self.assertFalse(first["fields"]["sucursal"])
        self.source.read_recent_messages.return_value["messages"] = [
            {"id":"different","conversation_id":CID,"page_id":PAGE,"type":"INBOX",
             "from":{"id":PAGE},"original_message":"Resumen de pedido\nNombre completo: Ana Persona Ficticia\nPedido: 1 Polo negro talle L\nDepartamento: Cochabamba\nSucursal: Agencia Centro",
             "inserted_at":(NOW-timedelta(minutes=2)).isoformat()}]
        self.now += prime.RETRY_AFTER
        prime._last = None
        self.assertEqual(self.feed(), [first])

    def test_remote_view_reports_verified_tag_add_time_without_changing_prime_feed(self):
        remote_url="/dispatch/pancake/remote-label/view"
        key="s"*43
        cfg=(self.db,PAGE,NOW-timedelta(hours=1),self.source)
        with patch.dict(os.environ,{"FOSTERS_REMOTE_LABEL_ENABLED":"1","FOSTERS_REMOTE_LABEL_APP_KEY":key}), patch.object(remote,"_config",return_value=cfg):
            self.assertEqual(self.c.get(remote_url).status_code,401)
            self.source.resolve_tag.assert_not_called()
            outcome=self.c.get(remote_url,headers={"Authorization":"Bearer "+key})
        self.assertEqual(outcome.status_code,200,outcome.text)
        data=outcome.json()
        self.assertEqual(data["items"][0]["tagAddedAt"],(NOW-timedelta(minutes=1)).isoformat())
        self.assertEqual(data["jobs"],[])
        self.assertNotIn("tagAddedAt",self.feed()[0])

    def test_remote_pilot_has_no_operational_tag_timestamp(self):
        source=remote._PilotInbox(PAGE,NOW-timedelta(minutes=1))
        data=remote._view(self.db,PAGE,NOW-timedelta(hours=1),source)
        self.assertTrue(data["items"])
        self.assertNotIn("tagAddedAt",data["items"][0])

    def test_remote_recent_scan_fallback_keeps_verified_timestamp(self):
        added=NOW-timedelta(minutes=2)
        def provider(**kwargs):
            if kwargs.get("by_label"):
                raise prime.SourceUnavailable("test scoped scan")
            return [(CID,added)]
        self.source.find_active_additions.side_effect=provider
        data=remote._view(self.db,PAGE,NOW-timedelta(hours=1),self.source)
        self.assertEqual(data["items"][0]["tagAddedAt"],added.isoformat())
