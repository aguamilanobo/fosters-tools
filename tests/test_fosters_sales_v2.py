import unittest
from fastapi.testclient import TestClient
from main import app

class FostersSalesV2Tests(unittest.TestCase):
    def setUp(self): self.c = TestClient(app)
    def post(self,path,**body):
        r=self.c.post('/fosters/v2/'+path,json=body)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()

    def test_catalog_preserves_legacy_feed_and_henley_out(self):
        new=self.c.get('/fosters/v2/catalog').json()
        self.assertEqual({p['id'] for p in new['products']},{'camisa','polo','shorts','pantalon','shorts_de_bano'})
        by_id={p['id']:p for p in new['products']}
        self.assertFalse(by_id['camisa']['own_stock_tracked'])
        for k in ('polo','shorts','pantalon','shorts_de_bano'):
            self.assertTrue(by_id[k]['own_stock_tracked'])
        self.assertTrue(all(not p['media_sent'] and p['stock_status']=='unverified' for p in new['products']))
        old=self.c.get('/products').json()['data']
        self.assertEqual({p['product']['id'] for p in old},{'fosters-henley','fosters-polo','fosters-shorts','fosters-pantalon'})
        henley=self.c.get('/fosters/v2/catalog',params={'product':'Henley'}).json()
        self.assertEqual(henley['reason'],'product_unavailable')
        self.assertEqual(henley['suggested_alternative'],'camisa')
        self.assertIn('enero',henley['message'].lower())
        self.assertEqual(self.c.get('/fosters/v2/catalog',params={'product':'camisa de lino'}).json()['reason'],'product_not_resolved')

    def test_shorts_de_bano_and_order_summary(self):
        c=self.c.get('/fosters/v2/catalog',params={'product':'short de baño'}).json()
        self.assertEqual(len(c['products']),1)
        self.assertEqual(c['products'][0]['id'],'shorts_de_bano')
        self.assertEqual(c['products'][0]['price_bs'],275)
        self.assertTrue(c['products'][0]['own_stock_tracked'])
        q=self.post('quote',items=[{'product':'malla','quantity':1}],destination='interior')
        self.assertEqual(q['merchandise_total_bs'],275)
        self.assertEqual(q['shipping_bs'],25)
        self.assertEqual(q['estimated_total_with_shipping_bs'],300)
        summary=self.post('build-order-summary',
            customer_name='Carlos Méndez',
            department='Santa Cruz',
            city='Santa Cruz de la Sierra',
            carrier='Yango',
            branch='Domicilio',
            phone='70012345',
            items=[
                {'product':'short de baño','color':'Verde Oliva','size':'M','quantity':1},
                {'product':'camisa manga larga','color':'Crema','size':'L','quantity':1},
            ],
            total_bs=575,
        )
        self.assertTrue(summary['summary_ready'])
        self.assertFalse(summary['payment_verified'])
        self.assertIn('RESUMEN DE PEDIDO',summary['summary_message'])
        self.assertIn('- 1 × Shorts de baño | Verde Oliva | M',summary['summary_message'])
        self.assertIn('- 1 × Camisas manga larga | Crema | L',summary['summary_message'])
        self.assertIn('Total: Bs 575',summary['summary_message'])
        self.assertIn('Pago: pendiente de verificación',summary['summary_message'])
        blocked=self.post('build-order-summary',
            customer_name='Carlos Méndez',department='La Paz',city='La Paz',
            items=[{'product':'henley','color':'Negro','size':'L','quantity':1}],
        )
        self.assertFalse(blocked['summary_ready'])
        self.assertEqual(blocked['reason'],'product_unavailable')

    def test_prices_all_verified_and_unverified(self):
        verified={'camisa':[300,600,840,1080,1300], 'polo':[280,560,810,1040,1250,1470],
                  'short':[250,500,720,950,1150,1380,1610], 'pantalón':[300,560,810,1040,1250,1470]}
        for product,totals in verified.items():
            for quantity,total in enumerate(totals,1):
                with self.subTest(product=product,quantity=quantity):
                    q=self.post('quote',items=[{'product':product,'quantity':quantity}]); self.assertEqual(q['merchandise_total_bs'],total)
                    self.assertFalse(q['stock_verified']); self.assertFalse(q['payment_verified']); self.assertIsNone(q['payable_total_bs'])
            self.assertIsNone(self.post('quote',items=[{'product':product,'quantity':len(totals)+1}])['merchandise_total_bs'])

    def test_mix_and_shipping(self):
        p=lambda product,quantity=1: {'product':product,'quantity':quantity}
        q=self.post('quote',items=[p('camisa'),p('polo'),p('short'),p('pantalon')],destination='scz_capital')
        self.assertEqual((q['merchandise_total_bs'],q['pack_savings_bs'],q['shipping_bs']),(1027,103,0))
        q=self.post('quote',items=[p('camisa'),p('pantalon')],destination='interior')
        self.assertEqual((q['merchandise_total_bs'],q['estimated_total_with_shipping_bs']),(580,605)); self.assertIsNone(q['payable_total_bs'])
        q=self.post('quote',items=[p('camisa'),p('polo')]); self.assertEqual(q['merchandise_total_bs'],580)
        q=self.post('quote',items=[p('pantalon'),p('short')]); self.assertIsNone(q['merchandise_total_bs'])
        q=self.post('quote',items=[p('henley')]); self.assertEqual(q['reason'],'product_unavailable')
        q=self.post('quote',items=[p('camisa'),p('camisa')]); self.assertEqual(q['merchandise_total_bs'],600)
        q=self.post('quote',items=[p('camisa')],destination='scz_capital'); self.assertIsNone(q['shipping_bs'])
        self.assertFalse(q['additional_prepaid_discount_verified'])

    def test_sizing_always_gates_selected_size(self):
        for product in ('camisa','polo','short','shorts_de_bano','pantalon'):
            for payload,expected in [({},['height_cm','weight_kg']),({'height_cm':175},['weight_kg']),({'weight_kg':70},['height_cm']),({'height_cm':1.75,'weight_kg':70},[])]:
                r=self.post('recommend-size',product=product,chosen_size='M',**payload)
                self.assertEqual(r['missing_fields'],expected); self.assertIsNone(r['recommended_size']); self.assertFalse(r['size_validated'])
            r=self.post('decide-next-action',product=product,wants_to_buy=True,chosen_size='M')
            self.assertEqual(r['next_action'],'ask_missing_wearer_measurements'); self.assertFalse(r['ready_to_order'])
        r=self.post('recommend-size',product='unknown',height_cm=180,weight_kg=80); self.assertIsNone(r['recommended_size'])

    def test_media_handoff_no_side_effect(self):
        for flags in ({'payment_proof_received':True},{'has_complaint':True},{'asks_for_human':True}):
            r=self.post('decide-next-action',product='camisa',wants_to_buy=True,**flags)
            self.assertTrue(r['should_handoff']); self.assertFalse(r['order_created']); self.assertFalse(r['payment_verified'])
        r=self.post('decide-next-action',product='camisa',asks_for_photos=True)
        self.assertTrue(r['send_original_media']); self.assertFalse(r['media_sent'])
        r=self.post('decide-next-action',product='henley',asks_for_photos=True)
        self.assertEqual(r['next_action'],'answer_product_unavailable')
        r=self.post('decide-next-action',product='general',asks_for_catalog=True)
        self.assertTrue(r['send_original_media']); self.assertFalse(r['media_sent'])

    def test_simple_get_quote_adapter(self):
        for product,quantity,destination in [('camisa',3,'scz_capital'),('polo',6,'interior'),('shorts',7,'unknown'),('pantalon',2,'unknown'),('Henley',1,'unknown'),('camisa',6,'unknown')]:
            with self.subTest(product=product,quantity=quantity):
                payload={'product':product,'quantity':quantity,'destination':destination}
                get=self.c.get('/fosters/v2/quote',params=payload)
                self.assertEqual(get.status_code,200)
                self.assertEqual(get.json(),self.post('quote',items=[{'product':product,'quantity':quantity}],destination=destination))
        r=self.c.get('/fosters/v2/quote',params={'product':'camisa','quantity':3})
        self.assertIsNone(r.json()['shipping_bs'])
        for params in ({'product':'camisa','quantity':0},{'product':'camisa','quantity':101},{'product':'camisa','quantity':'bad'},{'product':'camisa','quantity':2,'destination':'invalid'},{'product':'x'*101,'quantity':1}):
            self.assertEqual(self.c.get('/fosters/v2/quote',params=params).status_code,422)

    def test_openapi_no_conflicts(self):
        s=self.c.get('/openapi.json').json()
        for path in ('catalog','quote','recommend-size','decide-next-action'):
            self.assertIn('/fosters/v2/'+path,s['paths'])
        self.assertIn('NextActionRequest',s['components']['schemas'])
