import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from main import app
from fosters_sales_voice import has_full_name


class NameAndDiscountPolicyTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.selection = dict(product='henley', color='Negro', size='L', city='La Paz', opening_sent=True)

    def decide(self, **data):
        r = self.client.post('/decide-next-action', json=data)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_national_shipping_requests_name_even_if_ci_was_received(self):
        for fields in [{}, {'ci': '123456'}, {'full_name': 'Juan', 'ci': '123456'}]:
            r = self.decide(**self.selection, **fields)
            self.assertEqual(r['message'], '¿Me pasás tu nombre completo?')
            self.assertEqual(r['missing_fields'], ['full_name'])
            self.assertNotIn('ci', r['missing_fields'])
            self.assertTrue(r['ci_optional'])

    def test_complete_name_closes_without_ci_in_both_endpoints(self):
        r = self.decide(**self.selection, full_name='Juan Pérez')
        self.assertEqual(r['next_action'], 'handoff')
        self.assertFalse(r['must_end_with_question'])
        r = self.client.post('/prepare-shipping', json={
            'city': 'La Paz', 'order_confirmed': True, 'full_name': 'Juan Pérez'}).json()
        self.assertTrue(r['handoff_required'])
        self.assertEqual(r['missing_fields'], [])
        self.assertTrue(r['ci_optional'])

    def test_first_name_only_is_not_treated_as_complete(self):
        for name in ['Juan', '', '  ', 'Juan 123', 'Juan CI', 'Juan de']:
            self.assertFalse(has_full_name(name), name)
        for name in ['Juan Pérez', 'María de la Cruz', "Ana-María O’Neill"]:
            self.assertTrue(has_full_name(name), name)

    def test_santa_cruz_still_only_requires_location(self):
        r = self.decide(product='polo', color='Beige', size='L', city='Santa Cruz', location_shared=True)
        self.assertEqual(r['next_action'], 'handoff')
        self.assertEqual(r['missing_fields'], [])

    def test_payment_summary_omits_ci_if_not_provided(self):
        with patch.dict('os.environ', {'PRINTER_TELEGRAM_BOT_TOKEN': '', 'PRINTER_TELEGRAM_CHAT_ID': ''}):
            r = self.client.post('/fosters/payment-summary', json={
                'items': 'Henley Negro L', 'full_name': 'Juan Pérez', 'department': 'La Paz', 'phone': 'TEST'}).json()
        self.assertTrue(r['ready_for_payment'])
        self.assertIn('Juan Pérez', r['summary_message'])
        self.assertNotIn('CI', r['summary_message'])
        self.assertNotIn('None', r['summary_message'])

    def test_an_invented_discount_flag_is_not_consent(self):
        for message in ['¿Qué colores tienen?', 'Quiero tres Polo', '¿Dónde están?',
                        'Solo el precio normal', 'No quiero descuentos']:
            r = self.decide(product='polo', message=message, opening_sent=True,
                            asks_for_discount=True, quantity=3)
            self.assertFalse(r['discount_requested_explicitly'])
            self.assertFalse(r['show_discount_table'])
            self.assertNotIn(r['next_action'], ['get_discount', 'ask_quantity_for_discount'])

    def test_explicit_request_is_detected_without_trusting_the_ai_flag(self):
        for message in ['¿Hay descuento?', '¿Me hacés precio por tres?',
                        '¿Tenés alguna promoción?', '¿Cuál es el precio por cantidad?']:
            r = self.decide(product='polo', message=message, opening_sent=True,
                            asks_for_discount=False, quantity=3)
            self.assertEqual(r['next_action'], 'get_discount')
            self.assertTrue(r['discount_requested_explicitly'])
            self.assertFalse(r['show_discount_table'])

    def test_guarded_discount_endpoint_returns_regular_price_without_opt_in(self):
        for message in ['', 'Quiero tres Polo', '¿Qué colores tienen?', 'No quiero descuentos']:
            r = self.client.get('/fosters/discount', params={
                'quantity': 3, 'product': 'polo', 'message': message}).json()
            self.assertFalse(r['found'])
            self.assertFalse(r['promotion_allowed'])
            self.assertEqual(r['regular_total_bs'], 840)
            self.assertNotIn('total_bs', r)
            self.assertFalse(r['show_discount_table'])

    def test_guarded_endpoint_quotes_only_requested_quantity(self):
        r = self.client.get('/fosters/discount', params={
            'quantity': 3, 'product': 'polo', 'message': '¿Me hacés descuento por tres?'}).json()
        self.assertTrue(r['found'])
        self.assertEqual(r['total_bs'], 810)
        self.assertNotIn('offers', r)
        self.assertNotIn('1250', str(r))
        self.assertFalse(r['show_discount_table'])

    def test_shared_calculator_stays_compatible(self):
        for quantity, total in [(2,560),(3,810),(4,1050),(5,1250)]:
            r = self.client.get('/discount', params={'quantity': quantity}).json()
            self.assertTrue(r['found'])
            self.assertEqual(r['total_bs'], total)
