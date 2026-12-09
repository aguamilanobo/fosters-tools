"""Fosters-only sales wording and variant parsing; no inventory lookup."""
import re

from fosters_products import PRODUCTS, clean, product_key, color_aliases

HANDOFF_REPLY = "Perfecto. Enseguida te contacta alguien del equipo."


def preferred_address(message=None, saved_preference=None):
    """Honor a direct request; never infer address from a name or stereotypes."""
    text = clean(message)
    match = re.search(
        r"\b(?:decime|dime|digame|llamame|tratame(?:\s+de)?|"
        r"prefiero\s+que\s+me\s+digas|me\s+podes\s+decir)\s+"
        r"(querida|querido)\b", text,
    )
    if not match:
        match = re.search(r"\b(?:soy mujer|no me digas querido)[,. ]+(?:decime\s+)?(querida)\b|\b(querida)\s*,?\s+no\s+querido\b", text)
    if match:
        return next(group for group in match.groups() if group)
    if re.search(r"\bno me digas (?:querida|querido)\b", text):
        return None
    saved = clean(saved_preference)
    return saved if saved in {"querida", "querido"} else None


def address_text(text, address):
    if not isinstance(text, str) or not text:
        return text
    if address:
        return re.sub(r"\bquerid[oa]\b", address, text, flags=re.IGNORECASE)
    return re.sub(r"\s+querid[oa](?=[,.!?])", "", text, flags=re.IGNORECASE)


def addressed_handoff(message=None, saved_preference=None):
    address = preferred_address(message, saved_preference)
    return f"Perfecto, {address}. Enseguida te contacta alguien del equipo." if address else HANDOFF_REPLY
LOCATION_REPLY = "Somos tienda online de Santa Cruz. Enviamos a domicilio y a todo Bolivia."


def selected_colors(value, product):
    if not value or product not in PRODUCTS:
        return []
    raw = clean(value)
    aliases = color_aliases(product)
    parts = [raw] if raw in aliases else re.split(r"\s*(?:[,;/+&]|\by\b)\s*", raw)
    result = []
    for part in parts:
        color = aliases.get(part.strip())
        if color not in PRODUCTS[product]['colors']:
            return []
        if color not in result:
            result.append(color)
    return result


def shipping_question(missing):
    return "¿Me pasás tu nombre completo?"


def has_full_name(value):
    """Catch a missing/first-name-only field, without claiming identity verification."""
    if not isinstance(value, str):
        return False
    if re.search(r'\d', value):
        return False
    words = re.findall(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*", value, re.UNICODE)
    meaningful = [w for w in words if clean(w) not in {'de', 'del', 'la', 'las', 'los', 'y', 'ci', 'dni', 'cedula', 'carnet'}]
    return len(meaningful) >= 2 and all(len(w) > 1 for w in meaningful)


def has_customer_supplied_full_name(value, confirmed=False):
    """Delivery name has to come from an actual customer message, never display metadata."""
    if not confirmed or not has_full_name(value):
        return False
    text = clean(value)
    return not re.search(
        r"^(?:soy\s+de|vivo\s+en|estoy\s+en|mi\s+(?:ciudad|barrio|direccion|ubicacion)\b|"
        r"(?:departamento|ciudad|barrio|direccion|ubicacion)(?:\s*[:=]|\s+de\b))", text,
    )


def explicit_discount_request(value):
    text = clean(value)
    if (re.search(r'\bsin\s+(descuento|rebaja|oferta|promo)', text)
            or re.search(r'\bno\s+(quiero|necesito|pedi|pido|ofrezcas|apliques|me\s+ofrezcas|me\s+hagas)\b.{0,20}\b(descuento|rebaja|oferta|promo)', text)
            or re.search(r'\b(solo\s+(el\s+)?precio\s+normal|precio\s+de\s+lista)\b', text)):
        return False
    return bool(re.search(r'\b(descuentos?|rebajas?|promocion(?:es)?|promos?|ofertas?|combo|por\s+mayor)\b', text)
                or re.search(r'\b(precio\s+(especial|mejor)|mejor\s+precio|haces\s+(un\s+)?precio|precio\s+por\s+(cantidad|mayor|\d+|dos|tres|cuatro|cinco))\b', text)
                or re.search(r'\b(me\s+(bajas|rebajas)|a\s+cuanto\s+me\s+(dejas|dejarias))\b', text))


def next_sales_question(context):
    key = product_key(context.get('message')) or product_key(context.get('product'))
    if key is None:
        return 'ask_product', '¿Buscás Henley, Polo, shorts o pantalón?'
    colors = selected_colors(context.get('color'), key)
    size = str(context.get('size') or '').strip().upper()
    if not colors and size not in PRODUCTS[key]['sizes']:
        return 'ask_variant', '¿Qué talle y color buscás?'
    if not colors:
        return 'ask_color', '¿Qué color buscás?'
    if size not in PRODUCTS[key]['sizes']:
        return 'ask_size', '¿Qué talle buscás?'
    destination = f"{context.get('city') or ''} {context.get('department') or ''}".strip().lower()
    if not destination:
        return 'ask_destination', '¿De qué ciudad sos?'
    if 'santa cruz' in destination or destination == 'scz':
        if not context.get('location_shared'):
            return 'ask_location', '¿Me pasás tu ubicación para coordinar el envío?'
    else:
        if not has_customer_supplied_full_name(context.get('full_name'), context.get('full_name_confirmed')):
            return 'ask_name_ci', shipping_question(['full_name'])
    return 'handoff', None


def known_product_answer(context):
    """Only answer facts available in the supplied context, never guess image color."""
    key = product_key(context.get('message')) or product_key(context.get('product'))
    if key is None:
        return ''
    text = clean(context.get('message'))
    colors = selected_colors(context.get('color'), key)
    names_color = any(re.search(r'\b' + re.escape(alias) + r'\b', text) for alias in color_aliases(key))
    color_question = (re.search(r'\b(que color|cual es el color|que tono)\b', text)
                      or re.search(r'\bes\b', text) and '?' in text and names_color)
    if len(colors) == 1 and color_question:
        return 'Es ' + colors[0].lower() + '.'
    if re.search(r'\b(precio|precios|valor)\b', text) or re.search(r'\bcuanto\b.*\b(cuesta|cuestan|sale|vale)\b', text):
        if key == 'shorts':
            return 'Cada short está a 250 Bs.'
        if key == 'pantalon':
            return 'Cada pantalón está a 300 Bs.'
        label = 'La Henley' if key == 'henley' else 'La Polo'
        return f"{label} está a {PRODUCTS[key]['price_bs']} Bs."
    if re.search(r'\b(material|composicion|tela)\b', text):
        return {'henley': 'Es 55% lino y 45% algodón.', 'polo': 'Es de algodón texturizado.',
                'shorts': 'Son de lino y algodón.', 'pantalon': 'Son de lino y algodón.'}[key]
    if re.search(r'\bcolores\b', text):
        names = [c.lower() for c in PRODUCTS[key]['colors']]
        return 'Viene en ' + ', '.join(names[:-1]) + ' y ' + names[-1] + '.'
    return ''


def sales_policy(result, context=None):
    context = context.model_dump() if hasattr(context, 'model_dump') else dict(context or {})
    address = preferred_address(context.get('message'), context.get('address_preference'))
    result = {**result, 'address_preference': address}
    def render_text(item):
        return {**item, **{field: address_text(item[field], address)
                           for field in ('message', 'suggested_reply', 'opening_intro') if field in item}}
    result = render_text(result)
    if result.get('delivery_steps'):
        result['delivery_steps'] = [render_text(step) if isinstance(step, dict) else step
                                    for step in result['delivery_steps']]
        for step in result['delivery_steps']:
            if isinstance(step, dict) and 'text' in step:
                step['text'] = address_text(step['text'], address)
    if result.get('suppress_ai_response'):
        return {**result, 'must_end_with_question': False, 'next_question': None,
                'follow_up_action': 'stop_ai'}
    terminal = result.get('should_handoff') or result.get('handoff_required') or result.get('next_action') == 'handoff'
    if terminal:
        return {**result, 'stock_check_required': False, 'fulfillment_model': 'dropshipping',
                'response_style': 'one_short_paragraph', 'max_response_words': 25,
                'must_end_with_question': False, 'next_question': None, 'follow_up_action': 'handoff'}
    if result.get('opening_required'):
        return {**result, 'stock_check_required': False, 'fulfillment_model': 'dropshipping',
                'response_style': 'complete_product_opening', 'max_response_words': None,
                'must_end_with_question': True, 'next_question': result['opening_question'],
                'follow_up_action': 'ask_variant'}
    action = result.get('next_action')
    fixed = {'ask_product': '¿Buscás Henley, Polo, shorts o pantalón?', 'ask_color': '¿Qué color buscás?',
             'ask_size': '¿Qué talle buscás?', 'ask_destination': '¿De qué ciudad sos?',
             'ask_location': '¿Me pasás tu ubicación para coordinar el envío?',
             'ask_name_ci': shipping_question(result.get('missing_fields', [])),
             'ask_quantity_for_discount': '¿Cuántas prendas querés llevar?',
             'recommend_size': '¿Cuánto medís y cuánto pesás?',
             'ask_usual_short_size': '¿Qué talle usás normalmente en shorts?',
             'ask_usual_pants_size': '¿Qué talle usás normalmente en pantalón?'}
    follow_action, question = ((action, fixed[action]) if action in fixed else next_sales_question(context))
    policy = {**result, 'stock_check_required': False, 'fulfillment_model': 'dropshipping',
              'response_style': 'one_short_paragraph', 'max_response_words': 25,
              'must_end_with_question': question is not None, 'next_question': question,
              'follow_up_action': follow_action}
    if question is None:
        # Never transfer via a fallback hint. Only the orchestrator's explicit
        # should_handoff branch is authoritative.
        policy.update(handoff_after_response=False,
                      message_hint='Resolver lo solicitado sin reiniciar la venta ni derivar en este turno.')
        return policy
    answer_actions = {'continue_sales', 'ask_color', 'ask_size', 'ask_destination', 'ask_location', 'ask_name_ci'}
    answer = known_product_answer(context) if action in answer_actions else ''
    text = result.get('message') or result.get('suggested_reply') or ''
    if action in fixed and action != 'ask_product':
        text = answer or ''
    elif answer:
        text = answer
    if text:
        ending = re.search(r'¿[^¿?]+\?\s*$', text)
        if ending:
            policy['next_question'] = ending.group(0).strip()
        else:
            text = text.strip() + ' ' + question
        policy.update(message=text, message_hint=text)
        if 'suggested_reply' in result:
            policy['suggested_reply'] = text
    elif action in fixed or action == 'send_catalog':
        policy.update(message=question, message_hint=question)
    else:
        prefix = 'Consultar get_fosters_discount y responder el total solicitado.' if action == 'get_discount' else 'Responder lo consultado en una frase.'
        policy['message_hint'] = prefix + ' Terminar con: ' + question + ' No repetir datos conocidos.'
    if action == 'answer_store_location':
        policy['stop_after_reply'] = True  # End this turn after the answer AND its follow-up.
    return policy


def is_entry_message(value):
    """Recover ordinary ad greetings when the caller forgets is_opening.

    The caller must still pass the real per-product opening_sent state. We never
    interpret a shipping/payment/support request as a new commercial opening.
    """
    value = clean(value)
    if re.search(r'\b(qr|pago|pagar|pagado|comprobante|reclamo|devolucion|envio|envios|entrega|'
                 r'ubicacion|direccion|local|descuento|promocion|humano|asesor|administrador|'
                 r'cancelar|cambiar|cambio|pedido|problema|estafa)\b', value):
        return False
    return bool(re.search(r'\b(hola|buenas|buenos|precio|precios|valor|info|informacion|detalles|interesado|interesada|interesa)\b', value)
                or re.search(r'\bcuanto\b.*\b(cuesta|cuestan|sale|salen|vale|valen)\b', value)
                or (re.search(r'\bquiero\b', value) and re.search(r'\b(henleys?|polos?|shorts?|bermudas?|pantalon(?:es)?)\b', value)))
