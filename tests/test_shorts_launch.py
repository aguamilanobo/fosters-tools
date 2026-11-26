import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from fosters_products import product_key, media_plan, product_opening, product, named_products
from fosters_ad_source import classify_metadata
from fosters_sales_voice import selected_colors
from main import app, API_TOKEN


class ShortsLaunchTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def decide(self, **data):
        response = self.client.post('/decide-next-action', json=data)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_catalog_and_feed_have_28_short_variants_at_250(self):
        short = product(product='shorts')['product']
        self.assertEqual(short['sizes'], ['S', 'M', 'L', 'XL'])
        self.assertEqual(short['colors'], ['Crema', 'Ocre', 'Beige', 'Verde claro', 'Blanco', 'Negro', 'Celeste'])
        self.assertEqual(short['price_bs'], 250)
        feed = self.client.get('/products').json()
        item = next(p['product'] for p in feed['data'] if p['product']['id'] == 'fosters-shorts')
        self.assertEqual(len(item['variations']), 28)
        self.assertEqual(len({v['api_variation_id'] for v in item['variations']}), 28)
        self.assertTrue(all(v['retail_price'] == v['last_imported_price'] == 250 for v in item['variations']))

    def test_short_aliases_and_ambiguous_multi_product_requests(self):
        for name in ['shorts', 'short', 'bermuda', 'bermudas', 'shorts-lino', 'shorts_lino', 'pantalón corto']:
            self.assertEqual(product_key(name), 'shorts', name)
        for name in ['Henley + shorts', 'Polo y bermuda', 'Henley Polo Shorts']:
            self.assertIsNone(product_key(name))
            self.assertEqual(product(product=name)['next_action'], 'ask_product')
        self.assertEqual(named_products('polonio shortstop'), set())

    def test_crema_and_beige_are_distinct_only_for_shorts(self):
        self.assertEqual(selected_colors('crema y beige', 'shorts'), ['Crema', 'Beige'])
        self.assertEqual(selected_colors('crema', 'henley'), ['Beige'])
        self.assertEqual(selected_colors('crema', 'polo'), ['Beige'])
        self.assertEqual(selected_colors('verde claro y ocre', 'shorts'), ['Verde claro', 'Ocre'])
        for color in ['Perla', 'Gris', 'Azul']:
            self.assertFalse(product(product='shorts', color=color)['found'])
        self.assertNotEqual(media_plan('Crema', 'shorts')['photo_attachments'], media_plan('Beige', 'shorts')['photo_attachments'])

    def test_first_price_inquiry_always_includes_seven_short_photos(self):
        for message in ['Hola, precio de los shorts?', 'Quiero una bermuda', 'Info de shorts']:
            result = self.decide(message=message)
            self.assertEqual(result['campaign_key'], 'shorts')
            self.assertEqual(result['photo_count'], 7)
            self.assertEqual(result['required_media_count'], 7)
            self.assertTrue(result['opening_required'])
            self.assertFalse(result['text_only_allowed'])
            self.assertFalse(result['send_size_chart'])
            self.assertIsNone(result['size_chart'])
            self.assertEqual([s['type'] for s in result['delivery_steps']], ['text', 'product_photos', 'text'])
            self.assertEqual(result['opening_intro'], 'Hola querido, estos son los Shorts de lino y algodón. Tenemos en 7 colores en S M L XL, y cuestan 250bs cada uno.')
            self.assertEqual(result['delivery_steps'][-1]['text'], 'Que talla y colores buscas?')
            self.assertFalse(result['media_sent'])

    def test_bindings_and_explicit_resend_stay_product_specific(self):
        opening = product_opening('shorts')
        keys = {a['attachment_key'] for a in opening['photo_attachments']}
        self.assertEqual(len(keys), 7)
        self.assertIn('shorts_verde_claro', keys)
        self.assertTrue(all(a['binding_required'] and a['filename'] is None for a in opening['photo_attachments']))
        result = self.decide(product='shorts', color='crema', asks_for_photos=True, opening_sent=True)
        self.assertEqual(result['photo_count'], 1)
        self.assertEqual(result['photo_attachments'][0]['attachment_key'], 'shorts_crema')
        result = self.decide(product='shorts', opening_sent=True)
        self.assertNotEqual(result['next_action'], 'send_catalog')

    def test_s_selection_moves_directly_to_shipping_then_name_then_handoff(self):
        selection = dict(product='shorts', color='Crema y Beige', size='S', opening_sent=True)
        result = self.decide(**selection)
        self.assertEqual(result['next_action'], 'ask_destination')
        self.assertEqual(result['selected_colors'], ['Crema', 'Beige'])
        result = self.decide(**selection, city='La Paz', ci='123456')
        self.assertEqual(result['missing_fields'], ['full_name'])
        self.assertEqual(result['message'], '¿Me pasás tu nombre completo?')
        result = self.decide(**selection, city='La Paz', full_name='Juan Pérez')
        self.assertEqual(result['next_action'], 'handoff')
        self.assertFalse(result['must_end_with_question'])
        order = self.client.post('/prepare-order', json={
            'product': 'shorts_lino', 'color': 'Verde claro', 'size': 'S', 'city': 'Santa Cruz'}).json()
        self.assertTrue(order['ready_to_order'])
        self.assertEqual(order['product'], 'shorts')
        self.assertFalse(order['order_created'])

    def test_short_followup_price_and_material_do_not_inherit_polo(self):
        price = self.decide(product='shorts', opening_sent=True, message='¿Qué precio tiene?', color='Crema')
        self.assertEqual(price['message'], 'Cada short está a 250 Bs. ¿Qué talle buscás?')
        material = self.decide(product='shorts', opening_sent=True, message='¿De qué material es?')
        self.assertNotIn('algodón texturizado', material['message'])
        self.assertTrue(material['message'].startswith('Son de lino y algodón.'))
        self.assertTrue(material['message'].endswith('¿Qué talle y color buscás?'))

    def test_short_discounts_never_apply_the_shirt_table(self):
        for message in ['Quiero dos shorts', '¿Me hacés descuento por dos shorts?']:
            result = self.client.get('/fosters/discount', params={
                'quantity': 2, 'product': 'shorts', 'message': message}).json()
            self.assertFalse(result['promotion_allowed'])
            self.assertFalse(result['found'])
            self.assertEqual(result['regular_total_bs'], 500)
            self.assertNotIn('total_bs', result)
            self.assertFalse(result['show_discount_table'])
        # A stale product field cannot cause an explicit shorts request to use shirt prices.
        result = self.client.get('/fosters/discount', params={
            'quantity': 2, 'product': 'henley', 'message': '¿Hay descuento en shorts?'}).json()
        self.assertEqual(result['regular_total_bs'], 500)
        for message in ['¿Hay descuento?', '¿Hay descuento en Henley y shorts?']:
            result = self.client.get('/fosters/discount', params={'quantity': 2, 'message': message}).json()
            self.assertFalse(result['promotion_allowed'])

    def test_short_sizing_preserves_old_measurements_without_inventing_weight_rule(self):
        auth = {'Authorization': 'Bearer ' + API_TOKEN}
        result = self.client.get('/recommend-size', params={
            'product': 'shorts', 'height_cm': 180, 'weight_kg': 83}, headers=auth).json()
        self.assertIsNone(result['recommended_size'])
        self.assertFalse(result['height_weight_rule_configured'])
        self.assertEqual(result['measurements_cm']['M'], {'numeric_equivalent': '36 / 38', 'length': 47, 'width': 33})
        self.assertNotIn('S', result['measurements_cm'])
        result = self.client.get('/recommend-size', params={
            'product': 'shorts', 'height_cm': 180, 'weight_kg': 83, 'usual_size': '40/42'}, headers=auth).json()
        self.assertEqual(result['recommended_size'], 'L')
        # The existing shirt rule is unchanged, including low-weight M.
        result = self.client.get('/recommend-size', params={'height_cm': 170, 'weight_kg': 60}, headers=auth).json()
        self.assertEqual(result['recommended_size'], 'M')
        result = self.decide(product='shorts', asks_for_size_help=True, opening_sent=True)
        self.assertEqual(result['next_action'], 'ask_usual_short_size')
        self.assertNotIn('pesás', result['message'])

    def test_ads_resolve_shorts_and_reject_conflicts_with_shirts(self):
        for name in ['FOSTERS | SHORTS | Noviembre', 'Bermudas siete colores', 'Shorts_lino']:
            self.assertEqual(classify_metadata({'id': '12345', 'name': name}, '12345')['product'], 'shorts')
        for data in [{'id': '12345', 'name': 'Henley y shorts'},
                     {'id': '12345', 'name': 'Shorts', 'campaign': {'name': 'Polo'}}]:
            self.assertFalse(classify_metadata(data, '12345')['resolved'])

    def test_short_payment_summary_can_omit_ci_without_changing_items(self):
        with patch.dict('os.environ', {'PRINTER_TELEGRAM_BOT_TOKEN': '', 'PRINTER_TELEGRAM_CHAT_ID': ''}):
            result = self.client.post('/fosters/payment-summary', json={
                'items': 'Shorts Crema S', 'full_name': 'Juan Pérez', 'department': 'La Paz', 'phone': 'TEST'}).json()
        self.assertTrue(result['ready_for_payment'])
        self.assertIn('Shorts Crema S', result['summary_message'])
        self.assertNotIn('CI', result['summary_message'])
        self.assertNotIn('Henley', result['summary_message'])
