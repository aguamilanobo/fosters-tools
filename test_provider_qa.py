from copy import deepcopy
import unittest

import fosters_note_provider_qa as qa

PROFILE="9a06de37-e812-4ab0-ad9a-75d9cb973b2b"

class Stub:
    def __init__(self):
        self.tags=[{"id":9,"text":qa.TAG}]
        self.rows=[{"id":"wa:controlled","page_id":qa.PAGE,"type":"INBOX","tags":[{"id":9}],
                    "customers":[{"id":PROFILE}],
                    "page_customer":{"id":PROFILE,"notes":[{"message":qa.PREVIOUS}]} }]
        self.sent=[]
        self.claimed=False
    def _get(self, version, path, **kwargs):
        if path=="tags":
            return {"tags":deepcopy(self.tags)}
        assert kwargs["tags"]=="9"
        return {"conversations":deepcopy(self.rows)}
    def write(self, target):
        assert target==PROFILE
        self.sent.append(target)
        self.rows[0]["page_customer"]["notes"].append({"message":qa.NOTE})
        return True
    def claim(self):
        if self.claimed: return False
        self.claimed=True
        return True

class ProviderQaTest(unittest.TestCase):
    def test_unique_and_idempotent(self):
        x=Stub()
        self.assertEqual(qa.run(x,x.write,x.claim),"note_written_and_verified")
        self.assertEqual(qa.run(x,x.write,x.claim),"note_already_verified")
        self.assertEqual(len(x.sent),1)
    def test_wrong_or_ambiguous_targets(self):
        for mode in ("multiple","wrong_page","wrong_profile","no_marker","untagged"):
            with self.subTest(mode=mode):
                x=Stub()
                if mode=="multiple": x.rows+=deepcopy(x.rows)
                if mode=="wrong_page": x.rows[0]["page_id"]="waba_999999"
                if mode=="wrong_profile": x.rows[0]["customers"][0]["id"]="different"
                if mode=="no_marker": x.rows[0]["page_customer"]["notes"]=[]
                if mode=="untagged": x.rows[0]["tags"]=[]
                qa.run(x,x.write,x.claim)
                self.assertFalse(x.sent)
                self.assertFalse(x.claimed)
    def test_ambiguous_does_not_retry(self):
        x=Stub()
        self.assertEqual(qa.run(x,lambda profile:False,x.claim),"write_uncertain_no_retry")
        self.assertEqual(qa.run(x,x.write,x.claim),"already_attempted_no_retry")
        self.assertFalse(x.sent)
    def test_success_without_readback_stays_unverified(self):
        x=Stub()
        self.assertEqual(qa.run(x,lambda profile:True,x.claim),"readback_unverified_no_retry")
        self.assertFalse(x.sent)

if __name__=="__main__":
    unittest.main()
