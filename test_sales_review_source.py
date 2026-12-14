from datetime import datetime, timedelta, timezone
from unittest import TestCase
from copy import deepcopy
from sales_review_source import candidates, parse_message, scan, SourceUnavailable

PAGE = 'waba_12345'
CID = 'test.cohabitation'
NOW = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
BASE = NOW - timedelta(minutes=15)
FST = 'FST-' + 'A' * 32
ORDER = 'VR-0000123456AB'
BODY = f'''VENTA FOSTERS
Pedido ID: {ORDER}
Nombre completo: Persona Ficticia
Teléfono: +591 70000000
Departamento: Santa Cruz
Ciudad: Santa Cruz de la Sierra
Transporte: El Dorado
Sucursal: Zona Sur
Pedido:
- 1 x Shorts | Beige | L
Total: Bs 250
Pago: confirmado
Ref: {FST}'''
def row(sender=None,text=BODY, ts=NOW):
    return {'page_id':PAGE,'conversation_id':CID,'type':'INBOX',
            'from':sender or {'id':'12345'},'original_message':text,'inserted_at':ts.isoformat()}
def msg(r):
    return parse_message(r,'customer',PAGE,CID,BASE,NOW)
def response(*messages):
    return dict(success=True,conversation_id=CID,conv_from={'id':'customer'},messages=list(messages))

class ReviewTests(TestCase):
    def test_native_business_sender_and_staff(self):
        self.assertTrue(msg(row()))
        self.assertTrue(msg(row({'id':'operator','uid':'uuid'})))
    def test_customer_and_bot_excluded(self):
        self.assertIsNone(msg(row({'id':'customer','uid':'forged'})))
        self.assertIsNone(msg(row({'id':'12345','ai_generated':True})))
        self.assertIsNone(msg(row({'id':'12345','page_customer_id':'customer-record'})))
    def test_redacts_customer_and_shipping(self):
        data=msg(row())[2]
        self.assertIn(FST,data)
        self.assertIn('Shorts | Beige | L',data)
        self.assertNotIn('Persona Ficticia',data)
        self.assertNotIn('70000000',data)
        self.assertNotIn('El Dorado',data)
    def test_bad_scope_or_date(self):
        self.assertIsNone(msg({**row(),'page_id':'other'}))
        self.assertIsNone(msg({**row(),'conversation_id':'other'}))
        self.assertIsNone(msg(row(ts=BASE-timedelta(minutes=1))))
        self.assertIsNone(msg({**row(),'is_removed':True}))
    def test_unpaid_or_multiple_ids(self):
        self.assertIsNone(msg(row(text=BODY.replace('Pago: confirmado','Pago: pendiente'))))
        self.assertIsNone(msg(row(text=BODY+'\nPedido ID: VR-0000123456AC')))
    def test_no_inbox_scan_without_explicit_chat(self):
        class NoRequestsAllowed:
            def __getattr__(self, key):
                raise AssertionError(key)
        with self.assertRaises(SourceUnavailable):
            scan(NoRequestsAllowed(), PAGE, BASE, NOW)
    def test_dedup_and_second_order_in_same_chat(self):
        class In:
            def read_recent_messages(self,c):
                return response(row(),row(),row(text=BODY.replace('0000123456AB','0000123456AC')))
        out=scan(In(),PAGE,BASE,NOW,CID,throttle=lambda _:None)
        self.assertEqual(2,len(out['items']))
        self.assertEqual(0,out['conflicts'])
    def test_conflict_held_out(self):
        class In:
            def read_recent_messages(self,c):
                return response(row(),row(text=BODY.replace('Bs 250','Bs 300')))
        out=scan(In(),PAGE,BASE,NOW,CID,throttle=lambda _:None)
        self.assertEqual([],out['items'])
        self.assertEqual(1,out['conflicts'])

class RouteSafetyTests(TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from sales_review_source import router
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)

    def test_disabled_and_no_live_mode(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.client.get('/fosters/sales-review/recent').status_code, 503)
        with patch.dict(os.environ, {'FOSTERS_SALES_REVIEW_SOURCE': 'live'}, clear=True):
            self.assertEqual(self.client.get('/fosters/sales-review/recent').status_code, 503)

    def test_requires_key_and_fixed_test_scope(self):
        from unittest.mock import patch
        import os
        key = 'X' * 32
        headers = {'Authorization': 'Bearer ' + key}
        settings = {'FOSTERS_SALES_REVIEW_SOURCE': 'pilot',
                    'FOSTERS_SALES_REVIEW_APP_KEY': key,
                    'FOSTERS_DISPATCH_PRIME_PAGE': PAGE,
                    'FOSTERS_SALES_REVIEW_START': BASE.isoformat()}
        with patch.dict(os.environ, settings, clear=True):
            with patch('sales_review_source._read') as mocked:
                self.assertEqual(self.client.get('/fosters/sales-review/recent').status_code, 401)
                self.assertEqual(self.client.get('/fosters/sales-review/recent', headers=headers).status_code, 503)
                mocked.assert_not_called()
        with patch.dict(os.environ, {**settings, 'FOSTERS_SALES_REVIEW_TEST_CHAT': CID}, clear=True):
            with patch('sales_review_source._read', return_value={'items': []}) as mocked:
                resp = self.client.get('/fosters/sales-review/recent?conversation=someone-else', headers=headers)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(mocked.call_args.args[-1], CID)

    def test_probe_does_not_become_a_paid_draft(self):
        probe = BODY.replace('Pago: confirmado', 'Pago: prueba') + '\nPRUEBA INTERNA - NO REGISTRAR'
        self.assertEqual(candidates(response(row(text=probe)), PAGE, CID, BASE, NOW), [])
