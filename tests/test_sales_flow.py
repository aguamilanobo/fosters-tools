import unittest

from main import (
    NextActionRequest, decide_next_action,
    AguaNextActionRequest, decide_agua_next_action,
    OrderPrepRequest, prepare_order, ShippingPrepRequest, prepare_shipping,
)
from agua_sales_v2 import Lead, next_action
from sales_policy import LOCATION_REPLY, store_info


class SalesFlowTests(unittest.TestCase):
    def test_fosters_location_is_short_and_agua_policy_is_unchanged(self):
        routes = [
            (AguaNextActionRequest, decide_agua_next_action),
            (Lead, next_action),
        ]
        for model, handler in routes:
            with self.subTest(model=model.__name__):
                result = handler(model(asks_for_store_location=True, wants_to_buy=True))
                self.assertEqual(result['message'], LOCATION_REPLY)
                self.assertTrue(result['stop_after_reply'])
                self.assertEqual(result['missing_fields'], [])
        self.assertEqual(store_info()['message'], LOCATION_REPLY)
        result = decide_next_action(NextActionRequest(asks_for_store_location=True))
        self.assertEqual(result['message'], 'Somos tienda online de Santa Cruz. Enviamos a domicilio y a todo Bolivia. ¿Buscás Henley, Polo, shorts o pantalón?')
        self.assertTrue(result['stop_after_reply'])

    def test_human_payment_and_complaint_keep_priority(self):
        for field in ['asks_for_human', 'asks_for_payment', 'has_complaint']:
            for model, handler in [(NextActionRequest, decide_next_action),
                                   (AguaNextActionRequest, decide_agua_next_action),
                                   (Lead, next_action)]:
                with self.subTest(field=field, model=model.__name__):
                    result = handler(model(asks_for_store_location=True, **{field: True}))
                    self.assertEqual(result['next_action'], 'handoff')

    def test_explicit_photos_work_with_selected_color(self):
        for field in ['asks_for_photos', 'asks_for_catalog']:
            for model, handler in [(NextActionRequest, decide_next_action),
                                   (AguaNextActionRequest, decide_agua_next_action)]:
                with self.subTest(field=field, model=model.__name__):
                    result = handler(model(product='henley', color='Negro', **{field: True}))
                    self.assertEqual(result['next_action'], 'send_catalog')
                    self.assertEqual(result['color'], 'Negro')
                    self.assertTrue(result['send_product_photos'])
                    self.assertEqual(result['media_delivery'], 'botcake_flow_required')

    def test_ready_order_does_not_reopen_sale(self):
        for model, handler in [(NextActionRequest, decide_next_action),
                               (AguaNextActionRequest, decide_agua_next_action)]:
            for delivery in [dict(city='Santa Cruz', location_shared=True),
                             dict(city='La Paz', full_name='Cliente de prueba', ci='TEST')]:
                with self.subTest(model=model.__name__, delivery=delivery):
                    result = handler(model(product='henley', color='Negro', size='M',
                                           wants_to_buy=True, **delivery))
                    self.assertEqual(result['next_action'], 'handoff')

    def test_santa_cruz_order_needs_no_name_or_ci(self):
        result = prepare_order(OrderPrepRequest(product='henley', color='Negro',
                                                size='M', city='Santa Cruz'))
        self.assertTrue(result['ready_to_order'])
        self.assertFalse(result['order_created'])
        result = prepare_shipping(ShippingPrepRequest(city='Santa Cruz',
                                  order_confirmed=True, location_shared=True))
        self.assertTrue(result['handoff_required'])
        self.assertEqual(result['missing_fields'], [])

    def test_shipping_asks_destination_before_documents(self):
        result = prepare_shipping(ShippingPrepRequest(order_confirmed=True))
        self.assertEqual(result['next_step'], 'ask_destination')
        self.assertNotIn('ci', result['missing_fields'])

    def test_shipping_does_not_repeat_known_name(self):
        result = prepare_shipping(ShippingPrepRequest(city='La Paz',
                                  full_name='Cliente de prueba', order_confirmed=True))
        self.assertEqual(result['missing_fields'], [])
        self.assertTrue(result['handoff_required'])
        self.assertNotIn('nombre completo', result['message'])

    def test_known_quantity_one_does_not_loop(self):
        result = decide_next_action(NextActionRequest(message="¿Hay descuento?", asks_for_discount=True, quantity=1))
        self.assertEqual(result['next_action'], 'get_discount')
        result = decide_next_action(NextActionRequest(message="¿Hay descuento?", asks_for_discount=True, quantity=None))
        self.assertEqual(result['next_action'], 'ask_quantity_for_discount')

    def test_regular_price_matches_catalog_and_sync(self):
        from fosters_products import product, campaign_reply
        from main import get_catalog, build_pancake_variations
        self.assertEqual(product(product='henley')['product']['price_bs'], 300)
        self.assertEqual(get_catalog(product='henley')['product']['price_bs'], 300)
        self.assertIn('300 Bs', campaign_reply(product='henley')['suggested_reply'])
        for variant in build_pancake_variations('henley'):
            self.assertEqual(variant['retail_price'], 300)
            self.assertEqual(variant['last_imported_price'], 300)


if __name__ == '__main__':
    unittest.main()
