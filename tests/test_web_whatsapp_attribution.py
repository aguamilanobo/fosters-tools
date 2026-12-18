import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from fosters_web_whatsapp_attribution import (
    ConfirmedOrder, parse_click, reconcile, router, store,
)

NOW = 1797120000
REF = "FST-" + "A" * 32
OTHER = "FST-" + "B" * 32
VALID = dict(ref=REF, fbclid="fixture_click_A", ad_id="123456", landing_path="/products/polo",
             clicked_at_ms=str((NOW - 120) * 1000))


class AttributionTests(unittest.TestCase):
    def parse(self, **kw):
        return parse_click(urlencode({**VALID, **kw}).encode(), NOW)

    def test_full_path_and_replay(self):
        with TemporaryDirectory() as tmp, store(tmp + "/ledger.db") as db:
            db.execute("INSERT INTO attribution_ref VALUES(?, ?, ?, ?, ?, ?)", self.parse())
            db.commit()
            paid = dict(order_id="shopify:1234", message="Hola Foster, quiero consultar.\nRef: " + REF,
                        amount_centavos=28000, source="verified_payment_ledger", paid_at=NOW + 10)

            def attempt(**change):
                data = ConfirmedOrder(**{**paid, **change})
                result = reconcile(db, data, NOW + 30)
                db.commit()
                return result

            self.assertEqual(attempt(message="Hola sin código")["status"], "missing_reference")
            self.assertEqual(attempt(message=OTHER)["status"], "unknown_reference")
            self.assertEqual(attempt(message=REF + " " + OTHER)["status"], "ambiguous_reference")
            self.assertEqual(attempt(paid_at=NOW - 300)["status"], "outside_window")
            self.assertEqual(attempt(existing_meta_event_id="existing-A"), {
                "status": "linked", "meta_sent": False, "ad_candidate": "123456",
                "already_reported": True, "currency": "BOB",
            })
            self.assertEqual(attempt(existing_meta_event_id="existing-A")["status"], "already_reconciled")
            self.assertEqual(attempt(amount_centavos=29000)["status"], "order_conflict")
            self.assertEqual(attempt(order_id="shopify:4321")["status"], "reference_already_used")
            db.execute("INSERT INTO attribution_ref VALUES(?, ?, ?, ?, ?, ?)", self.parse(ref=OTHER, ad_id=""))
            db.commit()
            new = attempt(order_id="shopify:4321", message=OTHER)
            self.assertEqual(new["status"], "linked")
            self.assertIsNone(new["ad_candidate"])
            self.assertFalse(new["meta_sent"])

    def test_malformed_expired_or_invented_markers(self):
        for patch in ({"ref":"FST-not-a-valid-reference"}, {"fbclid":"fake value"}, {"ad_id":"{{ad.id}}"},
                      {"clicked_at_ms":str((NOW-9*86400)*1000)}, {"landing_path":"//example.com"},
                      {"landing_path":"/product?private=1"}):
            with self.subTest(patch=patch), self.assertRaises(HTTPException):
                self.parse(**patch)

    def test_cannot_enter_paid_from_a_tag(self):
        with self.assertRaises(ValueError):
            ConfirmedOrder(order_id="order:1234", message=REF, amount_centavos=28000,
                           paid_at=NOW, source="whatsapp_label")


    def test_http_default_off_then_consent_reference_to_verified_order(self):
        import time
        epoch = int(time.time())
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        endpoint = "/fosters/attribution/"
        token = "T" * 40
        origin = "https://store.test"
        paid = dict(order_id="shopify:1234", message=REF, amount_centavos=28000,
                    source="verified_payment_ledger", paid_at=epoch)
        self.assertEqual(client.post(endpoint + "capture").status_code, 404)
        with TemporaryDirectory() as tmp, patch.dict("os.environ", {
            "FOSTERS_ATTRIBUTION_DB": tmp + "/ledger.db", "FOSTERS_ATTRIBUTION_PILOT": "1",
            "FOSTERS_ATTRIBUTION_ORIGIN": origin, "FOSTERS_ATTRIBUTION_INTERNAL_TOKEN": token,
        }):
            form = {**VALID, "clicked_at_ms": str((epoch - 120) * 1000)}
            self.assertEqual(client.post(endpoint + "capture", data=form).status_code, 403)
            wrong_origin = client.post(endpoint + "capture", data=form, headers={"Origin": "https://other.store.test"})
            self.assertEqual(wrong_origin.status_code, 403)
            self.assertNotIn("access-control-allow-origin", wrong_origin.headers)
            headers = {"Origin": origin}
            captured = client.post(endpoint + "capture", data=form, headers=headers)
            self.assertEqual(captured.status_code, 204)
            self.assertEqual(captured.headers["access-control-allow-origin"], origin)
            self.assertEqual(captured.headers["vary"], "Origin")
            self.assertIn("no-store", captured.headers["cache-control"])
            with store(tmp + "/ledger.db") as db:
                self.assertEqual(db.execute("SELECT fbc FROM attribution_ref WHERE ref=?", (REF,)).fetchone(),
                                 ("fb.1." + form["clicked_at_ms"] + "." + form["fbclid"],))
            self.assertEqual(client.post(endpoint + "capture", data=form, headers=headers).status_code, 204)
            self.assertEqual(client.post(endpoint + "capture", data={**form, "fbclid": "different_click"},
                                         headers=headers).status_code, 409)
            self.assertEqual(client.post(endpoint + "capture", data={**form, "landing_path": "//invalid.test"},
                                         headers=headers).status_code, 422)
            self.assertEqual(client.post(endpoint + "reconcile", json=paid).status_code, 401)
            self.assertEqual(client.post(endpoint + "reconcile", json=paid, headers={
                "Authorization": "Bearer " + token,
            }).json()["status"], "linked")


if __name__ == "__main__":
    unittest.main()
