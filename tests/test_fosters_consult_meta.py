import os, sqlite3, unittest
from unittest.mock import patch, Mock
from fosters_consult_meta import prepare, submit

NOW = 1797123600
SALE = "control:V-fosters-test-0001"
CRED = "A" * 60

class Sender(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
          CREATE TABLE attribution_order(order_id TEXT, ref TEXT, amount INTEGER, paid_at INTEGER, source TEXT, meta_event TEXT);
          CREATE TABLE attribution_ref(ref TEXT, fbc TEXT, clicked INTEGER, captured INTEGER);
        """)
        self.db.execute("INSERT INTO attribution_order VALUES (?,?,?,?,?,?)",
                        (SALE,"local-fixture", 32050, NOW-10,"verified_payment_ledger",None))
        self.db.execute("INSERT INTO attribution_ref VALUES (?,?,?,?)",
                        ("local-fixture",f"fb.1.{(NOW-200)*1000}.local_fixture_only",NOW-200,NOW-100))
        self.db.commit()
        self.post = Mock(return_value="accepted")
        self.patch = patch.dict(os.environ, {"FOSTERS_ATTRIBUTION_META_MODE":"manual"})
        self.patch.start()
        self.addCleanup(self.patch.stop)
    def run_sender(self, verified=True, access=CRED):
        return submit(self.db, SALE, "1234567890123456", "v27.0", access, verified, self.post, NOW)
    def test_payload_bob_chat_cents_and_stable_id(self):
        e = prepare(self.db,SALE,NOW)
        self.assertEqual(e["custom_data"],{"currency":"BOB","value":320.5})
        self.assertEqual((e["event_name"],e["action_source"],e["event_time"]),("Purchase","chat",NOW-10))
        self.assertEqual(e,prepare(self.db,SALE,NOW+1))
        self.assertNotIn(SALE,str(e))
        self.assertEqual(set(e["user_data"]),{"fbc"})
    def test_one_delivery_attempt(self):
        self.assertEqual(self.run_sender(),"accepted")
        self.assertEqual(self.run_sender(),"already_attempted")
        self.post.assert_called_once()
    def test_uncertainty_does_not_repeat(self):
        self.post.side_effect=TimeoutError()
        self.assertEqual(self.run_sender(),"uncertain")
        self.assertEqual(self.run_sender(),"already_attempted")
        self.post.assert_called_once()
    def test_disabled_without_operator_checks(self):
        with self.assertRaisesRegex(ValueError,"not_authorized"):
            self.run_sender(False)
        with patch.dict(os.environ,{"FOSTERS_ATTRIBUTION_META_MODE":""}):
            with self.assertRaisesRegex(ValueError,"not_authorized"):
                self.run_sender()
        with self.assertRaisesRegex(ValueError,"not_authorized"):
            self.run_sender(access="")
        self.post.assert_not_called()
    def test_blocks_shopify_and_existing_meta(self):
        for field, val in (("source","shopify_orders_paid"),("meta_event","already_in_meta")):
            self.db.execute(f"UPDATE attribution_order SET {field}=?",(val,))
            with self.assertRaisesRegex(ValueError,"purchase_overlap"):
                self.run_sender()
            self.db.rollback()
        self.post.assert_not_called()
    def test_blocks_missing_old_and_invalid_clicks(self):
        with self.assertRaisesRegex(ValueError,"invalid_click_or_payment"):
            prepare(self.db,SALE,NOW+7*86400)
        self.db.execute("UPDATE attribution_ref SET fbc='bad'")
        with self.assertRaisesRegex(ValueError,"invalid_click_or_payment"):
            self.run_sender()
        self.db.execute("DELETE FROM attribution_ref")
        with self.assertRaisesRegex(ValueError,"no_matched_consultation"):
            self.run_sender()
        self.post.assert_not_called()

if __name__ == "__main__":
    unittest.main()
