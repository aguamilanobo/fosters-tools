import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from fosters_products import product_key, product_opening, PRODUCTS
from fosters_ad_source import classify_metadata
from main import app, API_TOKEN


class PantsLaunchTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def decide(self, **data):
        r = self.client.post('/decide-next-action', json=data)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_four_products_and_pants_feed_variants_agree(self):
        catalog = self.client.get('/fosters/products').json()
        self.assertEqual(len(catalog['products']), 4)
        p = next(p for p in catalog['products'] if p['id'] == 'pantalon')
        self.assertEqual(p['price_bs'], 300)
        self.assertEqual(p['material_label'], 'Lino y algodón')
        self.assertEqual(p['sizes'], ['M', 'L', 'XL'])
        self.assertEqual(p['colors'], ['Beige', 'Blanco', 'Azul marino', 'Bordó', 'Celeste', 'Verde claro'])
        feed = self.client.get('/products').json()
        p = next(p['product'] for p in feed['data'] if p['product']['id'] == 'fosters-pantalon')
        self.assertEqual(len(p['variations']), 18)
        self.assertEqual(len({v['api_variation_id'] for v in p['variations']}), 18)
        self.assertTrue(all(v['retail_price'] == v['last_imported_price'] == 300 for v in p['variations']))

    def test_aliases_keep_long_pants_separate_from_shorts_and_mixed_requests(self):
        for name in ['pantalón', 'pantalones largos', 'pantalon-lino', 'pantalones_largos', 'pantalón de lino']:
            self.assertEqual(product_key(name), 'pantalon', name)
        for name in ['pantalón corto', 'pantalones cortos', 'bermuda', 'shorts']:
            self.assertEqual(product_key(name), 'shorts', name)
        self.assertIsNone(product_key('shorts y pantalones largos'))
        self.assertIsNone(product_key('Henley y pantalón'))
        self.assertIsNone(product_key('jean'))

    def test_chart_has_exact_supplied_measurements_without_body_conversions(self):
        p = self.client.get('/fosters/product', params={'product':'pantalon'}).json()['product']
        self.assertEqual(p['measurements_cm'], {
            'M': {'length':100,'hem':21,'waist':52},
            'L': {'length':102.5,'hem':22,'waist':54},
            'XL': {'length':104,'hem':23,'waist':56}})
        self.assertNotIn('S', p['measurements_cm'])
        self.assertIn('no duplicar', p['measurement_note'])
        self.assertNotEqual(p['measurements_cm'], PRODUCTS['shorts']['measurements_cm'])

    def test_opening_requires_six_correct_photos_then_own_chart_and_question(self):
        for message in ['Hola, precio de pantalones?', 'Quiero un pantalón largo', 'Info pantalón de lino']:
            r = self.decide(message=message)
            self.assertEqual(r['campaign_key'], 'pantalon')
            self.assertEqual(r['photo_count'], 6)
            self.assertEqual(r['required_media_count'], 7)
            self.assertTrue(r['opening_required'])
            self.assertFalse(r['text_only_allowed'])
            self.assertFalse(r['media_sent'])
            self.assertEqual(r['size_chart']['attachment_key'], 'pantalon_size_chart')
            self.assertEqual([s['type'] for s in r['delivery_steps']], ['text','product_photos','size_chart','text'])
            self.assertEqual(r['delivery_steps'][-1]['text'], '¿Qué talle y color buscás?')
            self.assertIn('300 Bs', r['opening_intro'])
            self.assertEqual({p['attachment_key'] for p in r['photo_attachments']}, {
                'pantalon_beige','pantalon_blanco','pantalon_azul_marino','pantalon_bordo','pantalon_celeste','pantalon_verde_claro'})
        p = self.client.get('/fosters/campaign-reply', params={'product':'pantalon'}).json()
        self.assertEqual(p, product_opening('pantalon'))

    def test_bordo_and_navy_photo_aliases_and_resend(self):
        for alias,color,key in [('bordo','Bordó','pantalon_bordo'),('bordeaux','Bordó','pantalon_bordo'),
                                ('navy','Azul marino','pantalon_azul_marino'),('verde','Verde claro','pantalon_verde_claro')]:
            r = self.decide(product='pantalon', color=alias, asks_for_photos=True, opening_sent=True)
            self.assertEqual(r['photo_count'],1)
            self.assertEqual(r['photo_attachments'][0]['color'],color)
            self.assertEqual(r['photo_attachments'][0]['attachment_key'],key)
        r = self.decide(product='pantalon',opening_sent=True)
        self.assertNotEqual(r['next_action'],'send_catalog')

    def test_valid_purchase_advances_and_invalid_colors_or_s_are_rejected(self):
        order = dict(product='pantalon',color='bordo',size='L',city='La Paz')
        r = self.client.post('/prepare-order',json=order).json()
        self.assertTrue(r['ready_to_order'])
        self.assertEqual(r['color'],'Bordó')
        self.assertFalse(r['order_created'])
        for color,size,missing in [('Negro','L','color'),('Crema','S','size'),('Ocre','M','color'),('Beige','S','size')]:
            r = self.client.post('/prepare-order',json={**order,'color':color,'size':size}).json()
            self.assertFalse(r['ready_to_order'])
            self.assertIn(missing,r['missing_fields'])
        selection = dict(product='pantalon',color='bordo y blanco',size='L',opening_sent=True)
        r = self.decide(**selection)
        self.assertEqual(r['next_action'],'ask_destination')
        self.assertEqual(r['selected_colors'],['Bordó','Blanco'])
        r = self.decide(**selection,city='La Paz',ci='TEST')
        self.assertEqual(r['missing_fields'],['full_name'])
        r = self.decide(**selection,city='La Paz',full_name='Juan Pérez')
        self.assertEqual(r['next_action'],'handoff')
        self.assertFalse(r['must_end_with_question'])
        r = self.decide(**selection,city='Santa Cruz',location_shared=True)
        self.assertEqual(r['next_action'],'handoff')

    def test_short_followups_answer_price_material_and_continue_sale(self):
        for message,answer in [('¿Cuánto cuesta?','Cada pantalón está a 300 Bs.'),
                               ('¿De qué material es?','Son de lino y algodón.')]:
            r = self.decide(product='pantalon',message=message,color='Beige',opening_sent=True)
            self.assertEqual(r['message'],answer+' ¿Qué talle buscás?')
        r = self.decide(product='pantalon',message='¿Qué colores tienen?',opening_sent=True)
        self.assertIn('bordó',r['message'])
        self.assertNotIn('negro',r['message'])
        self.assertTrue(r['message'].endswith('¿Qué talle y color buscás?'))

    def test_sizing_uses_own_guide_without_short_numeric_or_shirt_weight_rules(self):
        headers={'Authorization':'Bearer '+API_TOKEN}
        for usual,expected in [(None,None),('36/38',None),('S',None),('L','L')]:
            params={'product':'pantalon','height_cm':180,'weight_kg':83}
            if usual:params['usual_size']=usual
            r=self.client.get('/recommend-size',params=params,headers=headers).json()
            self.assertEqual(r['recommended_size'],expected)
            self.assertFalse(r['height_weight_rule_configured'])
            self.assertEqual(r['measurements_cm']['L']['length'],102.5)
        r=self.decide(product='pantalon',asks_for_size_help=True,opening_sent=True)
        self.assertEqual(r['next_action'],'ask_usual_pants_size')
        self.assertNotIn('pesás',r['message'])

    def test_no_automatic_or_shirt_discounts_for_pants(self):
        for message in ['Quiero dos pantalones','¿Hay descuento por dos pantalones?']:
            r=self.client.get('/fosters/discount',params={'product':'pantalon','quantity':2,'message':message}).json()
            self.assertFalse(r['promotion_allowed'])
            self.assertEqual(r['regular_total_bs'],600)
            self.assertNotIn('total_bs',r)
            self.assertNotIn('560',str(r))

    def test_meta_pants_detection_and_mixed_campaigns(self):
        for name in ['FOSTERS | PANTALONES LARGOS | Diciembre','Pantalon_lino']:
            r=classify_metadata({'id':'12345','name':name},'12345')
            self.assertTrue(r['resolved'])
            self.assertEqual(r['product'],'pantalon')
        r=classify_metadata({'id':'12345','name':'Shorts','campaign':{'name':'Pantalones largos'}},'12345')
        self.assertFalse(r['resolved'])
        self.assertEqual(classify_metadata({'id':'12345','name':'Pantalón corto'},'12345')['product'],'shorts')

    def test_pants_summary_keeps_items_and_legacy_web_and_upsell_stay_disabled(self):
        with patch.dict('os.environ',{'PRINTER_TELEGRAM_BOT_TOKEN':'','PRINTER_TELEGRAM_CHAT_ID':''}):
            r=self.client.post('/fosters/payment-summary',json={'items':'Pantalón Bordó L',
                'full_name':'Juan Pérez','department':'La Paz','phone':'TEST'}).json()
        self.assertTrue(r['ready_for_payment'])
        self.assertIn('Pantalón Bordó L',r['summary_message'])
        self.assertNotIn('Henley',r['summary_message'])
        self.assertNotIn('CI',r['summary_message'])
        r=self.decide(product='pantalon',web_order=True)
        self.assertEqual(r['reason'],'web_orders_disabled')
        self.assertEqual(self.client.get('/fosters/upsell/config').status_code,410)
