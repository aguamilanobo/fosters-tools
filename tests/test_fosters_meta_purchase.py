import unittest
from tempfile import TemporaryDirectory
from fosters_web_whatsapp_attribution import store
from fosters_meta_purchase import Purchase, config, run_purchase, candidate

NOW = 1797610000
REF = 'FST-'+'A'*32
ID = 'V-STUDIO-'+'b'*32
MODE = ("test","123456","v25.0","mock", "TEST000")
BODY = dict(sale_id=ID,ref=REF,amount_centavos=50000,paid_at=NOW-10,
    paid_source="studio_verified_payment",prior_event_review="no_other_emitter",product_scope="shorts_only",delivery_mode="test")

class Pilot(unittest.TestCase):
    def setUp(self):
        self.root = TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.path = self.root.name + "/db"
        self.calls = []
        self.record = Purchase(**BODY)
    def click(self, db, landing="/products/short-fosters", seconds=50):
        db.execute("INSERT INTO attribution_ref VALUES(?,?,?,?,?,?)",
            (REF,f"fb.1.{(NOW-seconds)*1000}.mockClickOnly",None,landing,NOW-seconds,NOW-seconds))
        db.commit()
    def send(self, url, token, body):
        self.calls.append((url,body))
        return True
    def runit(self, db, options=MODE, send=None, sale=None):
        return run_purchase(db,sale or self.record,options,NOW,send or self.send)
    def test_test_intent_never_goes_to_live(self):
        with store(self.path) as db:
            self.click(db)
            self.assertEqual(self.runit(db,options=("live", *MODE[1:]))["status"],"mode_mismatch")
        self.assertFalse(self.calls)
    def test_unknown_click_no_send(self):
        with store(self.path) as db:
            self.assertEqual(self.runit(db)["status"],"missing_click")
        self.assertFalse(self.calls)
    def test_old_demo_preview_is_not_eligible(self):
        with store(self.path) as db:
            self.click(db)
            db.execute("UPDATE attribution_ref SET fbc=?", (f"fb.1.{NOW*1000}.fixture_shopify_theme_do_not_send",))
            db.commit()
            self.assertEqual(self.runit(db)["status"],"invalid_click")
        self.assertFalse(self.calls)
    def test_no_backdating(self):
        with store(self.path) as db:
            self.click(db,seconds=5)
            self.assertEqual(self.runit(db)["status"],"invalid_payment_time")
        self.assertFalse(self.calls)
    def test_prior_emitter_and_wrong_landing(self):
        with store(self.path) as db:
            self.click(db,landing="/products/other")
            self.assertEqual(self.runit(db)["status"],"outside_shorts_pilot")
            db.execute("UPDATE attribution_ref SET landing='/products/short-fosters'")
            db.execute("INSERT INTO attribution_order VALUES(?,?,?,?,?,?)",
                ("shopify:1",REF,50000,NOW-10,"shopify_orders_paid","old-event"))
            db.commit()
            self.assertEqual(self.runit(db)["status"],"already_reported")
        self.assertFalse(self.calls)
    def test_expired_click(self):
        with store(self.path) as db:
            self.click(db, seconds=8*86400)
            self.assertEqual(candidate(db,REF,now=NOW)[0],"outside_window")
            self.assertFalse(self.calls)
    def test_test_code_amount_id_and_dedup_survive_restart(self):
        with store(self.path) as db:
            self.click(db)
            self.assertTrue(self.runit(db)["meta_sent"])
        with store(self.path) as db:
            self.assertTrue(self.runit(db)["meta_sent"])
            self.assertEqual(self.runit(db,sale=Purchase(**(BODY|{"amount_centavos":49000})))["status"],"conflict")
        self.assertEqual(len(self.calls),1)
        url,payload = self.calls[0]
        self.assertEqual(url,"https://graph.facebook.com/v25.0/123456/events")
        self.assertEqual(payload["test_event_code"],"TEST000")
        event, = payload["data"]
        self.assertEqual(event["custom_data"],{"currency":"BOB","value":500})
        self.assertEqual(event["event_time"],NOW-10)
        self.assertEqual(event["action_source"],"chat")
        self.assertEqual(set(event["user_data"]),{"fbc"})
        self.assertNotIn(REF,str(payload))
    def test_uncertain_transport_is_not_retried(self):
        def lost(*args):
            self.calls.append(args)
            raise TimeoutError
        with store(self.path) as db:
            self.click(db)
            self.assertEqual(self.runit(db,send=lost)["status"],"needs_review")
        with store(self.path) as db:
            self.assertEqual(self.runit(db)["status"],"needs_review")
        self.assertEqual(len(self.calls),1)
    def test_feature_defaults_off_and_requires_one_explicit_sale(self):
        self.assertIsNone(config({}, ID))
        self.assertIsNone(config({"FOSTERS_META_PURCHASE_MODE":"live"},ID))
        env=dict(FOSTERS_META_PURCHASE_MODE="test",FOSTERS_META_CANARY_SALE_ID=ID,
                 FOSTERS_META_GRAPH_VERSION="v25.0",FOSTERS_META_DATASET_ID="123456",FOSTERS_META_CAPI_TOKEN="mock")
        self.assertIsNone(config(env,ID))
        env["FOSTERS_META_TEST_EVENT_CODE"]="TEST000"
        env["FOSTERS_META_TEST_DATASET_ID"]="123456"
        self.assertIsNone(config(env,ID))
        env["FOSTERS_META_TEST_DATASET_ID"]="234567"
        self.assertEqual(config(env,ID),("test","234567",*MODE[2:]))
        self.assertIsNone(config(env,'V-STUDIO-'+'c'*32))

if __name__=="__main__":
    unittest.main()
