import unittest
from fastapi.testclient import TestClient
from main import app


class SalesFollowupTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def decide(self, **data):
        r = self.client.post('/decide-next-action', json=data)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_identified_color_is_answered_then_asks_missing_size(self):
        r = self.decide(product='henley', color='Beige', message='¿De qué color es?', opening_sent=True)
        self.assertEqual(r['message'], 'Es beige. ¿Qué talle buscás?')
        self.assertEqual(r['next_question'], '¿Qué talle buscás?')
        self.assertTrue(r['must_end_with_question'])

    def test_known_size_is_not_asked_again(self):
        r = self.decide(product='polo', color='Beige', size='L', message='¿De qué color es?', opening_sent=True)
        self.assertEqual(r['message'], 'Es beige. ¿De qué ciudad sos?')
        self.assertNotIn('talle', r['message'])
        r = self.decide(product='polo', color='Beige', size='L', city='Santa Cruz', opening_sent=True)
        self.assertEqual(r['message'], '¿Me pasás tu ubicación para coordinar el envío?')

    def test_price_and_material_answers_continue_the_sale(self):
        for product,price in [('henley',300), ('polo',280)]:
            r = self.decide(product=product, message='¿Cuál es el precio?', opening_sent=True)
            self.assertIn(str(price)+' Bs.', r['message'])
            self.assertTrue(r['message'].endswith('¿Qué talle y color buscás?'))
            self.assertLessEqual(len(r['message'].split()),25)
        r = self.decide(product='polo', color='Beige', message='¿De qué material es?', opening_sent=True)
        self.assertEqual(r['message'], 'Es de algodón texturizado. ¿Qué talle buscás?')

    def test_regular_selection_does_not_add_an_unasked_color_confirmation(self):
        r = self.decide(product='henley', color='Beige', size='L', message='Quiero color beige en L', opening_sent=True)
        self.assertEqual(r['message'], '¿De qué ciudad sos?')

    def test_photo_requests_keep_the_media_and_add_the_next_question(self):
        r = self.decide(product='polo', color='navy', asks_for_photos=True, opening_sent=True)
        self.assertEqual(r['photo_count'],1)
        self.assertEqual(r['photo_attachments'][0]['color'],'Azul marino')
        self.assertEqual(r['message'],'¿Qué talle buscás?')

    def test_handoffs_have_no_question_or_sales_restart(self):
        for data in [dict(asks_for_human=True), dict(asks_for_payment=True), dict(has_complaint=True),
                     dict(product='henley', color='Negro', size='L', city='Santa Cruz', location_shared=True),
                     dict(product='polo', color='Beige', size='M', city='La Paz', full_name='Cliente Prueba',ci='TEST')]:
            r = self.decide(**data)
            self.assertEqual(r['next_action'],'handoff')
            self.assertFalse(r['must_end_with_question'])
            self.assertIsNone(r['next_question'])
            self.assertNotIn('?', r['message'])
            self.assertTrue(r['stop_after_handoff'])

    def test_general_and_store_location_end_in_a_sales_question(self):
        for data in [dict(is_opening=True),dict(asks_for_store_location=True)]:
            r = self.decide(**data)
            text=r.get('message') or r['suggested_reply']
            self.assertTrue(text.endswith('?'))
            self.assertTrue(r['must_end_with_question'])
            self.assertEqual(text.count('¿'),1)

    def test_complete_name_hands_off_without_requiring_ci(self):
        r = self.decide(product='henley', color='Negro', size='L', city='La Paz', full_name='Cliente Prueba')
        self.assertEqual(r['next_action'],'handoff')
        self.assertNotIn('?',r['message'])

    def test_no_image_color_is_invented_without_identified_color(self):
        r = self.decide(product='henley', message='¿De qué color es?', opening_sent=True)
        self.assertNotIn('message',r)
        self.assertIn('Terminar con:',r['message_hint'])
        self.assertNotIn('beige',str(r).lower())

    def test_product_lookup_advises_followup_without_changing_opening(self):
        r = self.client.get('/catalog?product=polo&color=beige').json()
        self.assertEqual(r['next_question'],'¿Qué talle buscás?')
        self.assertTrue(r['must_end_with_question'])
        opening = self.decide(product='polo', message='Hola, precio?')
        self.assertEqual(opening['required_media_count'],5)
        self.assertEqual(opening['delivery_steps'][-1]['text'],opening['next_question'])
        self.assertEqual(opening['response_style'],'complete_product_opening')
