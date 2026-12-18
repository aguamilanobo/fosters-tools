import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient

from fosters_close_note import PancakeNote, PilotConfig, router_for, signed_body

STAMP = 1_800_000_000
PAGE = "fixture-page"
SIGNING_KEY = b"s" * 32
LEDGER_KEY = b"l" * 32
PATH = "/fosters/close-note-pilot"
BASE = {
    "page_id": PAGE, "conversation_id": "fixture-chat", "page_customer_id": "fixture-customer",
    "order_id": "fixture-order-one",
    "delivery": {"city": "Cochabamba", "mode": "interior", "evidence_source_id": "confirmed-city-name-msg", "full_name_confirmed": True},
    "changes": [
        {"line_id": "a", "revision": 1, "explicit_source_id": "msg-a1",
         "item": {"product": "henley", "color": "Negro", "size": "L", "quantity": 2}},
        {"line_id": "a", "revision": 2, "explicit_source_id": "msg-a2",
         "item": {"product": "henley", "color": "Negro", "size": "L", "quantity": 1}},
        {"line_id": "b", "revision": 1, "explicit_source_id": "msg-b1",
         "item": {"product": "henley", "color": "Blanco", "size": "L", "quantity": 1}},
    ],
    "total_bs": 600,
}


class ClosureTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "ledger.sqlite3")
        self.notes = []
        self.order = copy.deepcopy(BASE)
        self.client = self.boot()

    def writer(self, customer, note):
        self.notes.append((customer, note))
        return True

    def boot(self, *, enabled=True, writer=None, key=SIGNING_KEY):
        config = PilotConfig(enabled=enabled, page_id=PAGE, signing_key=key, ledger_key=LEDGER_KEY, ledger_path=self.path)
        app = FastAPI()
        app.include_router(router_for(config, writer or self.writer, clock=lambda: STAMP))
        return TestClient(app)

    def send(self, client=None, order=None, *, stamp=STAMP, signed=True, key=SIGNING_KEY):
        body = json.dumps(order or self.order).encode()
        proof = signed_body(key, stamp, body) if signed else "f" * 64
        return (client or self.client).post(PATH, content=body, headers={
            "x-fosters-timestamp": str(stamp), "x-fosters-signature": proof,
        })

    def test_disabled_returns_404(self):
        self.assertEqual(self.send(self.boot(enabled=False)).status_code, 404)
        self.assertFalse(self.notes)

    def test_tampered_evidence(self):
        self.assertEqual(self.send(signed=False).status_code, 401)
        self.assertFalse(self.notes)

    def test_expired_evidence(self):
        self.assertEqual(self.send(stamp=STAMP-91).status_code, 401)

    def test_wrong_page(self):
        self.order["page_id"] = "other-page"
        self.assertEqual(self.send().status_code, 403)

    def test_model_extra_field_denied_without_echo(self):
        self.order["delivery"]["phone"] = "PRIVATE-FIXTURE"
        response = self.send()
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("PRIVATE-FIXTURE", response.text)

    def test_interior_name_missing_never_writes(self):
        self.order["delivery"]["full_name_confirmed"] = False
        self.assertEqual(self.send().json()["reason"], "full_name")
        self.assertFalse(self.notes)

    def test_local_without_pin_fails_then_succeeds(self):
        self.order["delivery"] = {"city": "SCZ", "mode": "local", "evidence_source_id": "msg-pin"}
        self.assertEqual(self.send().json()["reason"], "location")
        self.order["delivery"]["location_confirmed"] = True
        self.assertTrue(self.send().json()["handoff_ready"])

    def test_name_is_not_location(self):
        self.order["delivery"] = {"city": "Santa Cruz", "mode": "local", "full_name_confirmed": True, "evidence_source_id": "msg-name"}
        self.assertEqual(self.send().json()["reason"], "location")

    def test_latest_correction_does_not_repeat_or_expose_customer(self):
        self.order["changes"].append(copy.deepcopy(self.order["changes"][0]))
        self.assertEqual(self.send().json(), {"state": "stored", "handoff_ready": True})
        self.assertEqual(len(self.notes), 1)
        customer, note = self.notes[0]
        self.assertEqual(customer, self.order["page_customer_id"])
        self.assertNotIn("fixture-", note)
        self.assertIn("1 × Henley Fosters | Negro | L", note)
        self.assertIn("1 × Henley Fosters | Blanco | L", note)
        self.assertNotIn("2 ×", note)
        self.assertIn("Bs 600", note)
        self.assertNotIn("pagado", note.lower())

    def test_conflicting_same_revision_requires_review(self):
        c = copy.deepcopy(self.order["changes"][2])
        c["item"]["quantity"] = 3
        self.order["changes"].append(c)
        self.assertEqual(self.send().json()["reason"], "conflicting_correction")
        self.assertFalse(self.notes)

    def test_removal_of_variant_preserves_other_line(self):
        self.order["changes"].append({"line_id": "a", "revision": 3, "explicit_source_id": "msg-c", "item": None})
        self.order["total_bs"] = 300
        self.assertTrue(self.send().json()["handoff_ready"])
        self.assertNotIn("Negro", self.notes[0][1])

    def test_unknown_variant_fails(self):
        self.order["changes"][2]["item"]["color"] = "Fucsia"
        self.assertEqual(self.send().json()["reason"], "variant")

    def test_order_reference_is_not_customer_reference(self):
        self.assertTrue(self.send().json()["handoff_ready"])
        self.order["order_id"] = "fixture-order-two"
        self.assertTrue(self.send().json()["handoff_ready"])
        self.assertEqual(len(self.notes), 2)

    def test_persistence_duplicate_and_rotation(self):
        self.assertTrue(self.send().json()["handoff_ready"])
        other_key = b"x" * 32
        new_instance = self.boot(key=other_key)
        self.assertEqual(self.send(new_instance, key=other_key).json(), {"state": "already_stored", "handoff_ready": False})
        self.assertEqual(len(self.notes), 1)
        with sqlite3.connect(self.path) as db:
            raw = str(db.execute("SELECT * FROM close_note").fetchall())
        self.assertNotIn("fixture", raw)

    def test_changed_order_after_writing_goes_to_review(self):
        self.assertTrue(self.send().json()["handoff_ready"])
        self.order["changes"][2]["item"]["color"] = "Azul"
        self.assertEqual(self.send().json(), {"state": "changed_after_claim", "handoff_ready": False})
        self.assertEqual(len(self.notes), 1)

    def test_ambiguous_write_never_automatically_replays(self):
        def uncertain(customer, note):
            self.notes.append((customer, note))
            raise TimeoutError("provider write may have succeeded")
        c = self.boot(writer=uncertain)
        self.assertEqual(self.send(c).json(), {"state": "manual_check", "handoff_ready": False})
        self.assertEqual(self.send(self.boot()).json(), {"state": "manual_check", "handoff_ready": False})
        self.assertEqual(len(self.notes), 1)

    def test_concurrent_retry_at_most_one_client_write(self):
        started, finish = threading.Event(), threading.Event()
        def slow(customer, note):
            started.set()
            finish.wait(5)
            return self.writer(customer, note)
        c = self.boot(writer=slow)
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.send, c)
            self.assertTrue(started.wait(4))
            try:
                self.assertEqual(self.send().json()["handoff_ready"], False)
            finally:
                finish.set()
            self.assertTrue(first.result().json()["handoff_ready"])
        self.assertEqual(len(self.notes), 1)

    def test_note_provider_contract_requires_explicit_success(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size): return self.raw
        class Opener:
            def open(self, req, timeout):
                self.req = req
                return resp
        resp = Response()
        op = Opener()
        p = PancakeNote(PAGE, "fixture" * 4, opener=op)
        resp.raw = b'{"success":true}'
        self.assertTrue(p("fixture-customer", "summary"))
        self.assertEqual(op.req.method, "POST")
        u = urlsplit(op.req.full_url)
        self.assertEqual(u.netloc, "pages.fm")
        self.assertTrue(u.path.endswith("/page_customers/fixture-customer/notes"))
        self.assertIn("page_access_token", parse_qs(u.query))
        self.assertEqual(json.loads(op.req.data), {"message": "summary"})
        resp.raw = b'{"status":"ok"}'
        self.assertFalse(p("fixture-customer", "summary"))


if __name__ == "__main__":
    unittest.main()
