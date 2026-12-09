"""A synthetic tagged conversation becomes an importable label; no live connector."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from dispatch_summary import summarize_window
from dispatch_tag_queue import router

class TestProjection(unittest.TestCase):
    def test_tag_to_bandeja(self):
        app=FastAPI()
        app.include_router(router)
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{
            'FOSTERS_DISPATCH_ACCOUNT':'fake-account',
            'FOSTERS_DISPATCH_PAGE':'fake-page',
            'FOSTERS_DISPATCH_INGEST_SECRET':'i'*32,
            'FOSTERS_DISPATCH_READ_SECRET':'r'*32,
            'FOSTERS_DISPATCH_DB':str(Path(d)/'queue.sqlite'),
        }):
            client=TestClient(app)
            base='/dispatch/pancake'
            write={'Authorization':'Bearer '+'i'*32}
            read={'Authorization':'Bearer '+'r'*32}
            def event(version,tag,order=None):
                return dict(account='fake-account',page='fake-page',conversation_id='wa:demo',
                    request_id='event-'+str(version),version=version,tag_present=tag,order=order)
            self.assertEqual(client.post(base+'/events',headers=write,json=event(1,False)).status_code,200)
            m=lambda who,txt:{'role':who,'text':txt}
            s=summarize_window([m('staff','¿Qué talle y color querés de la Henley?'),
                m('customer','Quiero negra en L'),m('customer','Cochabamba'),m('staff','¿Nombre completo?'),
                m('customer','Ana Persona Ficticia'),m('customer','Sucursal: Agencia Centro'),
                m('customer','Mejor XL')],verified_window=True,verified_phone='+591 70000001')
            self.assertEqual(s['status'],'ready')
            e=event(2,True,dict(order_id='demo-7',aliases=['shopify:fosters-demo:42'],status=s['status'],fields=s['fields']))
            self.assertEqual(client.post(base+'/events',headers=write,json=e).json()['result'],'queued')
            self.assertEqual(client.post(base+'/events',headers=write,json=e).json()['result'],'duplicate')
            rows=client.get(base+'/pending',headers=read).json()['items']
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['id'],'pancake:fake-page:demo-7')
            self.assertEqual(rows[0]['fields']['pedido'],'1 × Henley negro XL')
            self.assertEqual(rows[0]['fields']['departamento'],'Cochabamba')
            self.assertEqual(rows[0]['fields']['ci'],'')
