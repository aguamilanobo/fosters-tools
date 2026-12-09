"""Fosters complement HTTP contract without production services."""
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fosters_complement import make_router

app = FastAPI()
app.include_router(make_router("synthetic-test-key"))
client = TestClient(app)
PATH = "/fosters/recommend-complement"
HEADERS = {"Authorization": "Bearer synthetic-test-key"}
BASE = {
    "product": "polo", "order_products": ["polo"], "stage": "choosing",
    "explicit_interest": True, "already_offered": False, "rejected": False,
    "delivery_started": False, "asks_for_payment": False,
    "human_takeover_active": False, "handed_off": False,
}


class ComplementHttpTests(unittest.TestCase):
    def test_single_relevant_complement(self):
        for product, expected in [("polo", "shorts"), ("henley", "pantalon")]:
            with self.subTest(product=product):
                result = client.post(PATH, json={**BASE, "product": product, "order_products": [product]}, headers=HEADERS)
                self.assertEqual(result.status_code, 200)
                out = result.json()
                self.assertTrue(out["should_offer"])
                self.assertEqual(out["complement_product"], expected)
                self.assertEqual(out["next_action"], "offer_complement")
                self.assertEqual(out["message_hint"].count("?"), 1)
                self.assertFalse({"available", "stock", "price", "discount", "reserved"} & set(out))

    def test_skip_closing_and_unknowns(self):
        overrides = [
            {"stage": "checkout", "asks_for_payment": True},
            {"stage": "shipping", "delivery_started": True},
            {"stage": "payment"},
            {"stage": "human"},
            {"stage": "closed"},
            {"stage": "unknown"},
            {"stage": None},
            {"already_offered": True},
            {"rejected": True},
            {"handed_off": True},
            {"human_takeover_active": True},
            {"asks_for_payment": True},
            {"delivery_started": True},
            {"order_products": ["polo", "shorts"]},
            {"order_products": ["unknown"]},
            {"order_products": None},
            {"explicit_interest": None},
            {"explicit_interest": False},
            {"already_offered": None},
            {"product": "old_polo"},
            {"product": None},
            {"product": "shorts"},
        ]
        for override in overrides:
            with self.subTest(override=override):
                result = client.post(PATH, json={**BASE, **override}, headers=HEADERS)
                self.assertEqual(result.status_code, 200)
                out = result.json()
                self.assertFalse(out["should_offer"])
                self.assertEqual(out["next_action"], "continue_closing")
                self.assertIsNone(out["complement_product"])
                self.assertIsNone(out["message_hint"])

    def test_authentication(self):
        for headers in ({}, {"Authorization": "Bearer other-test-key"}):
            with self.subTest(headers=headers):
                self.assertEqual(client.post(PATH, json=BASE, headers=headers).status_code, 401)

    def test_no_state_or_bad_boolean(self):
        self.assertFalse(client.post(PATH, json={}, headers=HEADERS).json()["should_offer"])
        self.assertEqual(client.post(PATH, json={**BASE, "already_offered": "false"}, headers=HEADERS).status_code, 422)


if __name__ == "__main__":
    unittest.main()
