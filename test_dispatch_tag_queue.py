import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from dispatch_tag_queue import router

app = FastAPI()
app.include_router(router)
BASE = '/dispatch/pancake'


class DispatchTagQueue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / 'queue.sqlite')
        self.env = patch.dict(os.environ, dict(FOSTERS_DISPATCH_ACCOUNT='fake-account',
            FOSTERS_DISPATCH_PAGE='fake-page', FOSTERS_DISPATCH_INGEST_SECRET='i'*32,
            FOSTERS_DISPATCH_READ_SECRET='r'*32, FOSTERS_DISPATCH_DB=self.db))
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app)
        self.wh = {'Authorization': 'Bearer '+'i'*32}
        self.rh = {'Authorization': 'Bearer '+'r'*32}

    def event(self, version, active=False, order=None, conv='wa:test', rid=None, **kw):
        return dict(account='fake-account', page='fake-page', conversation_id=conv,
                    request_id=rid or f'ev-{version}', version=version,
                    tag_present=active, order=order) | kw

    def order(self, id='ord-1', alias=None, status='ready', **fields):
        return dict(order_id=id, aliases=[alias] if alias else [], status=status,
                    fields=dict(nombre='Prueba', departamento='Cochabamba', sucursal='Sucursal 1',
                                pedido='Henley M') | fields)

    def post(self, event, status=200, result=None, headers=None):
        r = self.client.post(BASE+'/events', json=event, headers=self.wh if headers is None else headers)
        self.assertEqual(r.status_code, status, r.text)
        if result is not None:
            self.assertEqual(r.json()['result'], result)

    def pending(self):
        r = self.client.get(BASE+'/pending', headers=self.rh)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers['cache-control'], 'no-store')
        return r.json()['items']

    def test_transition_and_retry_and_restart(self):
        self.assertEqual(self.pending(), [])
        self.assertFalse(Path(self.db).exists())
        self.post(self.event(10), result='baseline')
        self.post(self.event(11, True), status=409)
        e = self.event(11, True, self.order(alias='shopify:mock-store:41'))
        self.post(e, result='queued')
        self.client = TestClient(app)
        self.post(e, result='duplicate')
        self.post(self.event(9, rid='late'), result='stale')
        self.post(self.event(12, True), result='no_transition')
        self.assertEqual(self.pending(), [{
            'id':'pancake:fake-page:ord-1','aliases':['shopify:mock-store:41'],
            'status':'ready','fields':{'nombre':'Prueba','departamento':'Cochabamba',
            'sucursal':'Sucursal 1','pedido':'Henley M','ci':'','telefono':''}}])
        with sqlite3.connect(self.db) as db:
            self.assertNotIn('Sucursal', repr(db.execute('SELECT * FROM events').fetchall()))

    def test_historical_tag_and_new_order_same_conversation(self):
        self.post(self.event(1, True, self.order()), result='baseline')
        self.assertEqual(self.pending(), [])
        self.post(self.event(2), result='no_transition')
        self.post(self.event(3, True, self.order()), result='queued')
        self.post(self.event(4), result='no_transition')
        self.post(self.event(5, True, self.order()), result='already_queued')
        self.post(self.event(6), result='no_transition')
        self.post(self.event(7, True, self.order('ord-2', status='review', nombre='')), result='queued')
        self.assertEqual([x['status'] for x in self.pending()], ['ready','review'])

    def test_authentication_validation_and_privacy(self):
        self.post(self.event(1), 401, headers={})
        self.post(self.event(1), 401, headers=self.rh)
        self.assertEqual(self.client.get(BASE+'/pending', headers=self.wh).status_code, 401)
        with patch.dict(os.environ, {'FOSTERS_DISPATCH_READ_SECRET':''}):
            self.post(self.event(1), 503)
        self.post(self.event(1, page='other'), 403)
        self.post(self.event(1, account='other'), 403)
        self.post(self.event(1, transcript='fake chat'), 422)
        self.post(self.event(1, True, self.order(nombre='')), 422)
        self.post(self.event(1, True, self.order(alias='contact:123')), 422)
        self.post(self.event(1, order=self.order()), 422)
        self.post(self.event(1) | {'version':'1'}, 422)
        r = self.client.post(BASE+'/events', content=' '*8193,
                             headers=self.wh|{'Content-Type':'application/json'})
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.client.get(BASE+'/pending?after=other',headers=self.rh).status_code,422)
        self.assertFalse(Path(self.db).exists())

    def test_conflicting_marker_alias_and_order_are_atomic(self):
        self.post(self.event(1), result='baseline')
        self.post(self.event(1, conv='wa:other'), 409)
        order = self.order(alias='shopify:mock-store:42')
        self.post(self.event(2, True, order), result='queued')
        self.post(self.event(3, conv='wa:other'), result='baseline')
        self.post(self.event(4, True, self.order('ord-2', 'shopify:mock-store:42'), conv='wa:other'), 409)
        self.post(self.event(4, True, self.order(pedido='other'), conv='wa:other'), 409)
        self.post(self.event(4, True, self.order('ord-2'), conv='wa:other'), result='queued')
        self.assertEqual(len(self.pending()), 2)

if __name__ == '__main__':
    unittest.main()
