"""Fosters V20 sales API — single source of truth for Botcake (read-only).

Stock rules (verified 2026-12-29):
- Own stock tracked: Polo, Shorts (lino), Shorts de baño, Pantalón largo de lino.
- Available WITHOUT own stock: Camisa Fosters manga larga con cuello (Bs 300).
- Paused / inactive until January (supplier out of stock, no own stock): Henley, camisa de lino.

Prices are a verified storefront snapshot. Unknown offers, stock and sizing
never produce an order/payment confirmation. The API does not send media.
"""
from collections import Counter
from typing import Literal
import re
import unicodedata

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix='/fosters/v2', tags=['Fosters V20 read-only sales'])
STORE = 'https://fostersbolivia.shop'
MIX = STORE + '/pages/arma-tu-pack'
POLICIES = STORE + '/pages/cambios-y-envios'
VERIFIED_ON = '2026-12-29'
SIZES = ['M', 'L', 'XL']

STUDIO_PRODUCT_NAMES = {
    'camisa': 'Camisas manga larga',
    'polo': 'Polo',
    'shorts': 'Short',
    'shorts_de_bano': 'Shorts de baño',
    'pantalon': 'Pantalones largos de lino',
}

PRODUCTS = {
    'camisa': {
        'name': 'Camisa Fosters con cuello',
        'price_bs': 300,
        'packs_bs': {1: 300, 2: 600, 3: 840, 4: 1080, 5: 1300},
        'colors': ['Celeste', 'Azul marino', 'Negro', 'Blanco', 'Crema', 'Gris'],
        'sizes': SIZES,
        'own_stock_tracked': False,
        'url': STORE + '/products/camisa-fosters',
        'measurements_cm': {
            'M': {'width': 48, 'length': 66, 'sleeve': 50},
            'L': {'width': 52, 'length': 70, 'sleeve': 53},
            'XL': {'width': 54, 'length': 71, 'sleeve': 55},
        },
        'measurement_note': 'Disponible sin stock propio (confirmar con proveedor). Medidas de prenda plana.',
    },
    'polo': {
        'name': 'Polo Fosters',
        'price_bs': 280,
        'packs_bs': {1: 280, 2: 560, 3: 810, 4: 1040, 5: 1250, 6: 1470},
        'colors': ['Negro', 'Beige', 'Blanco', 'Azul marino'],
        'sizes': SIZES,
        'own_stock_tracked': True,
        'url': STORE + '/products/polo-fosters',
        'measurement_note': 'Stock propio. La tabla web difiere de medidas físicas anteriores; validar con talle habitual o equipo si hay duda.',
    },
    'shorts': {
        'name': 'Shorts Fosters',
        'price_bs': 250,
        'packs_bs': {1: 250, 2: 500, 3: 720, 4: 950, 5: 1150, 6: 1380, 7: 1610},
        'colors': ['Crema', 'Ocre', 'Beige', 'Verde claro', 'Blanco', 'Negro', 'Celeste'],
        'sizes': ['S', 'M', 'L', 'XL'],
        'own_stock_tracked': True,
        'url': STORE + '/products/short-fosters',
        'measurements_cm': {
            'M': {'length': 47, 'width': 33},
            'L': {'length': 48, 'width': 35},
            'XL': {'length': 49, 'width': 38},
        },
        'size_reference': {'S': '32/34', 'M': '36/38', 'L': '40/42', 'XL': '44/46'},
        'measurement_note': 'Stock propio. Talla habitual es solo referencia; ancho plano sin punto de medición confirmado; sin medida S.',
    },
    'shorts_de_bano': {
        'name': 'Shorts de baño Fosters',
        'price_bs': 275,
        'packs_bs': {1: 275},
        'colors': ['Negro', 'Blanco', 'Marfil', 'Arena', 'Celeste', 'Verde Oliva', 'Verde Agua', 'Rojo'],
        'sizes': SIZES,
        'own_stock_tracked': True,
        'url': MIX,
        'measurement_note': 'Stock propio. Talles M, L y XL. Consultá tu talle habitual o compará con un short de baño cómodo.',
    },
    'pantalon': {
        'name': 'Pantalón largo Fosters',
        'price_bs': 300,
        'packs_bs': {1: 300, 2: 560, 3: 810, 4: 1040, 5: 1250, 6: 1470},
        'colors': ['Beige', 'Blanco', 'Azul marino', 'Bordó', 'Celeste', 'Verde claro'],
        'sizes': SIZES,
        'own_stock_tracked': True,
        'url': STORE + '/products/pantalon-fosters',
        'measurements_cm': {
            'M': {'length': 100, 'hem': 21, 'waist': 52},
            'L': {'length': 102.5, 'hem': 22, 'waist': 54},
            'XL': {'length': 104, 'hem': 23, 'waist': 56},
        },
        'measurement_note': 'Stock propio. Guía original: no inferir contorno corporal ni duplicar cintura; comparar prenda o validar con equipo.',
    },
}


def clean(value):
    return ''.join(
        c for c in unicodedata.normalize('NFKD', str(value or '').strip().lower())
        if not unicodedata.combining(c)
    )


def product_key(value):
    # Explicit canonical aliases only. A mixed sentence must not auto-select a product.
    aliases = {
        'henley': 'henley', 'henleys': 'henley', 'camisa henley': 'henley',
        'camisa de lino brasilera': 'retired', 'camisa de lino brasilero': 'retired',
        'camisa de lino': 'ambiguous', 'camisa lino': 'ambiguous',
        'camisa': 'camisa', 'camisas': 'camisa', 'camisa fosters': 'camisa', 'camisa nueva': 'camisa',
        'camisa con cuello': 'camisa', 'camisa manga larga': 'camisa', 'camisa de manga larga': 'camisa',
        'camisas manga larga': 'camisa', 'camisa de vestir': 'camisa', 'camisa cuello mao': 'camisa',
        'polo': 'polo', 'polos': 'polo', 'polo fosters': 'polo',
        'short de bano': 'shorts_de_bano', 'shorts de bano': 'shorts_de_bano',
        'malla': 'shorts_de_bano', 'mallas': 'shorts_de_bano', 'malla de bano': 'shorts_de_bano',
        'traje de bano': 'shorts_de_bano', 'trajes de bano': 'shorts_de_bano',
        'banador': 'shorts_de_bano', 'banadores': 'shorts_de_bano',
        'short': 'shorts', 'shorts': 'shorts', 'bermuda': 'shorts', 'bermudas': 'shorts', 'shorts fosters': 'shorts',
        'pantalon corto': 'shorts', 'pantalones cortos': 'shorts',
        'pantalon': 'pantalon', 'pantalones': 'pantalon', 'pantalon largo': 'pantalon',
        'pantalones largos': 'pantalon', 'pantalon de lino': 'pantalon', 'pantalon fosters': 'pantalon',
    }
    return aliases.get(re.sub(r'\s+', ' ', clean(value).replace('_', ' ').replace('-', ' ')))


def base():
    return {
        'policy_verified_on': VERIFIED_ON,
        'currency': 'BOB',
        'website_url': STORE,
        'mix_url': MIX,
        'policy_url': POLICIES,
        'stock_verified': False,
        'order_created': False,
        'payment_verified': False,
        'requires_live_stock_confirmation': True,
    }


def catalog_card(key):
    p = PRODUCTS[key]
    return {
        'id': key,
        **p,
        'stock_status': 'unverified',
        'availability': 'confirm_variant' if p['own_stock_tracked'] else 'confirm_supplier_availability',
        'media_delivery': 'botcake_bound_originals_only',
        'media_sent': False,
        'height_weight_required': True,
        'automatic_size_recommendation': False,
    }


def rejected_product(key):
    if key in ('henley', 'retired'):
        return {
            'reason': 'product_unavailable',
            'message': (
                'Por el momento Henley y la camisa de lino están pausadas hasta enero porque el proveedor se quedó sin stock. '
                'Ahora mismo tenemos disponible la camisa manga larga con cuello (Bs 300, sin stock propio), '
                'Polo (Bs 280), Shorts de lino (Bs 250), Shorts de baño (Bs 275) y Pantalón largo (Bs 300).'
            ),
            'suggested_alternative': 'camisa',
            'url': PRODUCTS['camisa']['url'],
        }
    return {
        'reason': 'product_not_resolved',
        'message': '¿Buscás camisa con cuello, polo, shorts de lino, shorts de baño o pantalón largo?',
        'url': STORE,
    }


@router.get('/catalog')
def catalog(product: str | None = None):
    if product is None:
        return {
            **base(),
            'products': [catalog_card(key) for key in PRODUCTS],
            'unavailable_products': [
                'Henley (pausada hasta enero)',
                'Camisa de lino (pausada hasta enero)',
            ],
            'own_stock_products': ['polo', 'shorts', 'shorts_de_bano', 'pantalon'],
            'no_own_stock_products': ['camisa'],
            'message': 'Elegí una prenda o armá tu pack. Confirmamos disponibilidad antes de cobrar.',
            'shipping': {
                'scz_capital': {
                    'free_from_units': 3,
                    'payment': 'QR al recibir',
                    'below_threshold': 'confirmar costo por zona',
                },
                'interior': {
                    'shipping_bs': 25,
                    'payment': 'prepago antes del despacho',
                },
            },
            'changes': '7 días, prenda sin uso y con etiqueta; confirmar proceso con humano.',
        }
    key = product_key(product)
    if key not in PRODUCTS:
        return {**base(), **rejected_product(key), 'products': []}
    return {**base(), 'products': [catalog_card(key)]}


class V2QuoteItem(BaseModel):
    product: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=100)


class V2QuoteRequest(BaseModel):
    items: list[V2QuoteItem] = Field(min_length=1, max_length=20)
    destination: Literal['scz_capital', 'interior', 'unknown'] = 'unknown'


@router.post('/quote')
def quote(data: V2QuoteRequest):
    counts = Counter()
    for item in data.items:
        key = product_key(item.product)
        if key not in PRODUCTS:
            return {
                **base(),
                **rejected_product(key),
                'quote_verified': False,
                'merchandise_total_bs': None,
                'payable_total_bs': None,
            }
        counts[key] += item.quantity
    units = sum(counts.values())
    subtotal = sum(PRODUCTS[key]['price_bs'] * qty for key, qty in counts.items())
    total, reason, url = None, 'verify_checkout_offer', MIX
    if len(counts) == 1:
        key, qty = next(iter(counts.items()))
        total = PRODUCTS[key]['packs_bs'].get(qty)
        if total is not None:
            reason, url = 'verified_same_product_pack', PRODUCTS[key]['url']
    elif dict(counts) == {'camisa': 1, 'pantalon': 1}:
        total, reason = 580, 'verified_camisa_pantalon_set'
    elif dict(counts) == {'camisa': 1, 'polo': 1, 'shorts': 1, 'pantalon': 1}:
        total, reason = 1027, 'verified_four_product_mix'
    elif dict(counts) == {'camisa': 1, 'polo': 1}:
        total, reason = subtotal, 'verified_no_mix_discount_camisa_polo'
    shipping = None
    if data.destination == 'scz_capital' and units >= 3:
        shipping = 0
    elif data.destination == 'interior':
        shipping = 25
    return {
        **base(),
        'reason': reason,
        'quote_verified': total is not None,
        'products': dict(counts),
        'units': units,
        'regular_subtotal_bs': subtotal,
        'merchandise_total_bs': total,
        'pack_savings_bs': subtotal - total if total is not None else None,
        'shipping_bs': shipping,
        'payable_total_bs': None,
        'estimated_total_with_shipping_bs': total + shipping if total is not None and shipping is not None else None,
        'requires_checkout_or_human_confirmation': True,
        'additional_prepaid_discount_verified': False,
        'url': url,
        'message': (
            'Precio publicado en la web; confirmar stock, envío y total final antes de pedir QR.'
            if total is not None
            else 'Para esta combinación o cantidad, revisá el total en Armá tu Pack; no corresponde inventar descuento.'
        ),
    }


@router.get('/quote')
def quote_single_product(
    product: str = Query(min_length=1, max_length=100),
    quantity: int = Query(ge=1, le=100),
    destination: Literal['scz_capital', 'interior', 'unknown'] = 'unknown',
):
    """Simple Botcake query adapter: same quote core; no customer identifiers."""
    return quote(V2QuoteRequest(items=[V2QuoteItem(product=product, quantity=quantity)], destination=destination))


class V2SizeRequest(BaseModel):
    product: str = Field(min_length=1, max_length=100)
    height_cm: float | None = Field(default=None, gt=0, le=250)
    weight_kg: float | None = Field(default=None, gt=0, le=300)
    chosen_size: str | None = Field(default=None, max_length=16)


@router.post('/recommend-size')
def recommend_size(data: V2SizeRequest):
    key = product_key(data.product)
    if key not in PRODUCTS:
        return {**base(), **rejected_product(key), 'recommended_size': None, 'size_validated': False, 'missing_fields': []}
    height = data.height_cm
    if height and 1 <= height <= 2.5:
        height *= 100
    missing = []
    if height is None or height < 100:
        missing.append('height_cm')
    if data.weight_kg is None or data.weight_kg < 25:
        missing.append('weight_kg')
    chosen = (data.chosen_size or '').strip().upper()
    p = PRODUCTS[key]
    if missing:
        message = {'height_cm': '¿Cuánto medís?', 'weight_kg': '¿Cuánto pesás?'}.get(missing[0]) if len(missing) == 1 else '¿Cuánto medís y cuánto pesás?'
        reason = 'ask_missing_wearer_measurements'
    else:
        message = 'Comparemos la guía con una prenda que te quede bien; si hay dudas, lo revisamos antes de cerrar.'
        reason = 'requires_product_guide_or_human_validation'
    return {
        **base(),
        'product': key,
        'reason': reason,
        'missing_fields': missing,
        'message': message,
        'recommended_size': None,
        'chosen_size_reference': chosen if chosen in p['sizes'] else None,
        'size_validated': False,
        'height_weight_rule_configured': False,
        'available_sizes': p['sizes'],
        'measurements_cm': p.get('measurements_cm'),
        'size_reference': p.get('size_reference'),
        'measurement_note': p['measurement_note'],
        'url': p['url'],
    }


class V2NextActionRequest(V2SizeRequest):
    asks_for_photos: bool = False
    asks_for_catalog: bool = False
    asks_for_size_help: bool = False
    wants_to_buy: bool = False
    asks_for_human: bool = False
    payment_proof_received: bool = False
    has_complaint: bool = False


@router.post('/decide-next-action')
def decide_next_action(data: V2NextActionRequest):
    key = product_key(data.product)
    if data.asks_for_human or data.payment_proof_received or data.has_complaint:
        return {**base(), 'next_action': 'handoff', 'should_handoff': True, 'message': 'Te paso con nuestro equipo para que lo revise.'}
    if key not in PRODUCTS:
        if data.asks_for_catalog and key not in ('henley', 'retired'):
            return {**catalog(), 'next_action': 'send_catalog_original_media', 'send_original_media': True, 'media_sent': False, 'message': 'Te muestro las prendas que tenemos disponibles. ¿Cuál te gusta?'}
        return {**base(), **rejected_product(key), 'next_action': 'answer_product_unavailable' if key in ('henley', 'retired') else 'ask_product'}
    p = PRODUCTS[key]
    if data.asks_for_photos or data.asks_for_catalog:
        return {
            **base(),
            'next_action': 'send_product_original_media',
            'product': key,
            'send_original_media': True,
            'media_sent': False,
            'url': p['url'],
            'message': 'Usar fotos originales vinculadas; si no están disponibles, pasar el enlace.',
        }
    if data.wants_to_buy or data.asks_for_size_help or data.chosen_size:
        size = recommend_size(data)
        return {
            **size,
            'next_action': 'ask_missing_wearer_measurements' if size['missing_fields'] else 'validate_fit_and_live_stock',
            'should_handoff': False,
            'ready_to_order': False,
        }
    return {
        **base(),
        'next_action': 'answer_product',
        'product': catalog_card(key),
        'message': f"{p['name']}: Bs {p['price_bs']} cada prenda. ¿Qué color buscás?",
    }


class V2SummaryItem(BaseModel):
    product: str = Field(min_length=1, max_length=100)
    color: str = Field(min_length=1, max_length=50)
    size: str = Field(min_length=1, max_length=10)
    quantity: int = Field(ge=1, le=99)


class V2SummaryRequest(BaseModel):
    customer_name: str = Field(min_length=2, max_length=100)
    department: str = Field(min_length=2, max_length=60)
    city: str = Field(min_length=2, max_length=80)
    carrier: str | None = Field(default=None, max_length=80)
    branch: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    items: list[V2SummaryItem] = Field(min_length=1, max_length=50)
    total_bs: float | None = Field(default=None, gt=0, le=1000000)


@router.post('/build-order-summary')
def build_order_summary(data: V2SummaryRequest):
    """Build a canonical RESUMEN DE PEDIDO block compatible with Fosters Studio & Preparar despacho."""
    lines = []
    regular_subtotal = 0
    for item in data.items:
        key = product_key(item.product)
        if key not in PRODUCTS:
            return {
                **base(),
                **rejected_product(key),
                'summary_ready': False,
                'summary_message': None,
            }
        studio_name = STUDIO_PRODUCT_NAMES[key]
        color = item.color.strip()
        size = item.size.strip().upper()
        lines.append(f'- {item.quantity} × {studio_name} | {color} | {size}')
        regular_subtotal += PRODUCTS[key]['price_bs'] * item.quantity

    total_value = data.total_bs if data.total_bs is not None else regular_subtotal
    total_str = str(int(total_value)) if float(total_value).is_integer() else f'{total_value:.2f}'

    msg_lines = [
        'RESUMEN DE PEDIDO',
        f'Nombre completo: {data.customer_name.strip()}',
        f'Departamento: {data.department.strip()}',
        f'Ciudad: {data.city.strip()}',
    ]
    if data.carrier and data.carrier.strip():
        msg_lines.append(f'Transporte: {data.carrier.strip()}')
    if data.branch and data.branch.strip():
        msg_lines.append(f'Sucursal: {data.branch.strip()}')
    if data.phone and data.phone.strip():
        msg_lines.append(f'Teléfono: {data.phone.strip()}')
    msg_lines.append('Pedido:')
    msg_lines.extend(lines)
    msg_lines.append(f'Total: Bs {total_str}')
    msg_lines.append('Pago: pendiente de verificación')

    return {
        **base(),
        'summary_ready': True,
        'summary_message': '\n'.join(msg_lines),
        'regular_subtotal_bs': regular_subtotal,
        'total_bs': total_value,
        'item_count': sum(i.quantity for i in data.items),
        'next_action': 'send_summary_and_handoff_payment',
        'should_handoff': True,
    }
