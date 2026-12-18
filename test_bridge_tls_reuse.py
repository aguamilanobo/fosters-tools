import ssl
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest
from unittest.mock import patch
from urllib.request import HTTPSHandler
import dispatch_pancake_source as ds

class TLSReuse(unittest.TestCase):
    def test_empty_claim_never_constructs_transport(self):
        with patch.object(ds, "_worker_opener", side_effect=AssertionError):
            for _ in range(1000):
                ds.PancakeInbox("waba_12345","x"*40)
    def test_openers_reused_without_disabling_validation(self):
        barrier=Barrier(4)
        def read_worker(_):
            first=ds._worker_opener()
            barrier.wait(timeout=5)
            for _ in range(100):
                assert first is ds._worker_opener()
            return first
        with ThreadPoolExecutor(max_workers=4) as pool:
            openers=list(pool.map(read_worker,range(4)))
        self.assertEqual(len({id(o) for o in openers}),4)
        for opener in openers:
            tls=next(h for h in opener.handlers if isinstance(h,HTTPSHandler))
            self.assertIs(tls._context,ds._tls_context)
            self.assertTrue(tls._context.check_hostname)
            self.assertEqual(tls._context.verify_mode,ssl.CERT_REQUIRED)
            redirect=next(h for h in opener.handlers if isinstance(h,ds._NoRedirect))
            self.assertIsNone(redirect.redirect_request(None,None,302,"",{}, "https://example.invalid/"))
