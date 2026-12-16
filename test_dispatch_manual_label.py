import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
import dispatch_prime as base
import dispatch_remote_label as remote

A='a'*32
B='b'*32
FIELDS={'nombre':'Prueba Fosters','pedido':'1 polo L','departamento':'La Paz','sucursal':'El Dorado · Zona Sur','telefono':'','ci':''}

class ManualTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=str(Path(temp.name)/'print.sqlite')
        self.now=base._utc()
        self.cfg=(self.path,'waba_12345',self.now-timedelta(days=1),object())

    def test_manual_is_independent_of_pancake_and_claimed_once(self):
        with patch.object(remote,'_active',side_effect=AssertionError('No Pancake for manual')):
            self.assertEqual(remote._queue(*self.cfg,{A:FIELDS},{A}),{'queued':[A]})
            with self.assertRaises(HTTPException):
                remote._queue(*self.cfg,{A:FIELDS},{A})
            with ThreadPoolExecutor(max_workers=2) as pool:
                claims=list(pool.map(lambda _:remote._claim(*self.cfg)['job'],range(2)))
            self.assertEqual(claims.count(None),1)
            job=next(x for x in claims if x)
            self.assertEqual((job['id'],job['fields']),(A,FIELDS))
            result=remote._finish(self.path,A,job['lease'],17)
            self.assertEqual(result,{'state':'spooled'})
            self.assertEqual(remote._finish(self.path,A,job['lease'],17),result)
            self.assertIsNone(remote._claim(*self.cfg)['job'])
        with base._db(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM prime').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM remote_label_manual').fetchone()[0],0)

    def test_mixed_invalid_batch_is_atomic_and_valid_batch_preserves_pancake(self):
        with patch.object(remote,'_active',return_value=([],False)):
            with self.assertRaises(HTTPException):
                remote._queue(*self.cfg,{A:FIELDS,B:FIELDS},{A})
            self.assertIsNone(remote._claim(*self.cfg)['job'])
        with base._db(self.path) as db:
            db.execute("INSERT INTO prime VALUES(?,?,?,?,?,'review')",(B,'test','evt',self.now.isoformat(),json.dumps(FIELDS)))
            db.commit()
        with patch.object(remote,'_active',return_value=([('a',self.now,'b','evt')],False)):
            self.assertEqual(remote._queue(*self.cfg,{A:FIELDS,B:FIELDS},{A}),{'queued':[A,B]})
            self.assertEqual(remote._claim(*self.cfg)['job']['id'],A)
            self.assertEqual(remote._claim(*self.cfg)['job']['id'],B)

    def test_expired_manual_does_not_print_and_erases_payload(self):
        remote._queue(*self.cfg,{A:FIELDS},{A})
        with patch.object(remote,'_utc',return_value=self.now+timedelta(hours=13)):
            self.assertIsNone(remote._claim(*self.cfg)['job'])
        with base._db(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM remote_label_manual').fetchone()[0],0)
            self.assertEqual(db.execute("SELECT state FROM remote_label_v1 WHERE id=?",(A,)).fetchone()[0],'expired')
