import unittest
from dispatch_summary import summarize_window
def t(who,text): return {'role':who,'text':text}
case=[
t('staff','¿Qué color y talle de la Henley querés?'),t('customer','Quiero negra en L.'),
t('staff','¿De qué departamento sos?'),t('customer','Soy de Cochabamba.'),
t('staff','¿Me pasás tu nombre completo?'),t('customer','Lucía Ejemplo Pérez'),
t('staff','¿A qué sucursal te lo mandamos?'),t('customer','Sucursal: Terminal Central')
]
def result(ms):return summarize_window(ms,verified_window=True,verified_phone='+591 70000001')
class Test(unittest.TestCase):
 def test_separate_messages(self):
  x=result(case);self.assertEqual(x['status'],'ready');self.assertEqual(x['fields']['pedido'],'1 × Henley negro L');self.assertEqual(x['fields']['departamento'],'Cochabamba');self.assertEqual(x['fields']['nombre'],'Lucía Ejemplo Pérez');self.assertEqual(x['fields']['ci'],'')
 def test_latest_correction(self):
  x=result(case+[t('customer','Mejor en XL')]);self.assertTrue(x['fields']['pedido'].endswith('XL'))
 def test_missing_variant(self):
  x=result(case[1:]);self.assertEqual(x['status'],'review');self.assertIn('falta producto',x['review'])
 def test_city_is_not_name(self):
  x=result([t('staff','¿Nombre y apellido?'),t('customer','Cochabamba')]);self.assertEqual(x['fields']['nombre'],'')
 def test_hedge_or_multipart_kept_in_review(self):
  for y in ('Mejor en XL o L','Quiero un polo y otro short','Cancelame el pedido'):
   x=result(case+[t('customer',y)]);self.assertEqual(x['status'],'review',y)
 def test_price_color_question_does_not_change_order(self):
  x=result(case+[t('customer','¿Cuánto sale en blanco?')]);self.assertTrue(x['fields']['pedido'].endswith('negro L'))
 def test_missing_destination_reviews(self):
  x=result(case[:-1]);self.assertIn('falta entrega',x['review'])
 def test_unknown_window_does_not_mix_orders(self):
  x=summarize_window(case);self.assertEqual(x['status'],'review');self.assertEqual(x['fields']['nombre'],'')
 def test_unsupported_variant(self):
  x=result(case+[t('customer','Mejor un polo celeste L')]);self.assertIn('variante fuera del catálogo confirmado',x['review'])
if __name__=='__main__':unittest.main()
