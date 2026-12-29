"""Conservative projection for a manual Fosters dispatch tag.
Only use a bounded, verified current-order window, never an entire history.
No external requests or raw chat persistence; provider integration stays separate.
"""
from __future__ import annotations
import re
import unicodedata
from typing import Any

def fold(s: str) -> str:
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',s.lower()) if not unicodedata.combining(c)).split())

PRODUCT = re.compile(r'\b(henleys?|camisas?(?:\s+(?:manga\s+larga|con\s+cuello|fosters))?|polos?|shorts?\s+de\s+bano|mallas?(?:\s+de\s+bano)?|trajes?\s+de\s+bano|banador(?:es)?|shorts?|bermudas?|pantalon(?:es)?(?: largos?)?)\b')
SIZE = re.compile(r'\b(XXL|XL|XS|S|M|L)\b',re.I)
COLOR = re.compile(r'\b(azul marino|verde claro|verde oliva|verde agua|azul|negro|negra|blanco|blanca|celeste|beige|crema|arena|marfil|ocre|bordo|marron|perla|verde|gris|rojo|roja)\b')
CHOICE = re.compile(r'\b(quiero|dame|mandame|llevo|mejor|cambia|cambiame|elegi|elijo|confirmo|en talle|en talla|talle|talla|color|al final|prefiero)\b')
HEDGE = re.compile(r'\b(o|todavia no|estoy viendo|no se|capaz|puede ser cualquiera)\b')
CITIES={fold(s):s for s in ('Santa Cruz de la Sierra','Santa Cruz','Cochabamba','La Paz','El Alto','Sucre','Potosí','Tarija','Oruro','Trinidad','Cobija','Montero','Chimoré','Warnes','Yacuiba','Sacaba','Quillacollo','Riberalta','Uyuni','Beni','Pando','Chuquisaca')}
CITIES['santa cruz']='Santa Cruz de la Sierra'
CITY_RE = re.compile(r'^(?:(?:soy|somos) de |(?:envio|despacho) (?:a|para) |destino\s*:\s*)?('+'|'.join(sorted(map(re.escape,CITIES),key=len,reverse=True))+r')[.! ]*$')
NAME_RE=re.compile(r"^[^\W\d_][^\W\d_.'’\-]*(?: +[^\W\d_][^\W\d_.'’\-]*){1,7}$",re.UNICODE)
NAME_PREFIX=re.compile(r'^(?:mi nombre(?: completo)? es|me llamo|a nombre de|nombre(?: completo)?\s*:)\s*',re.I)
DEST_PREFIX=re.compile(r'^(?:sucursal|agencia|zona|transporte|direcci[oó]n)\s*(?::|es\b)\s*',re.I)
STOP_NAME=set('quiero llevar mandame dame pago entrega confirmar gracias negro negra blanca blanco azul celeste beige arena por favor ahora mañana sucursal zona telefono whatsapp mejor listo henley polo short shorts pantalon pago pagar domicilio centro retiro'.split())
MAX_TEXT=1500

def product(s):
    out=[]
    for x in PRODUCT.findall(s):
        if x.startswith('henley'): out.append('henley')
        elif x.startswith('camisa'): out.append('camisa')
        elif 'de bano' in x or x.startswith(('malla','traje','banador')): out.append('shorts_bano')
        elif x.startswith(('short','bermuda')): out.append('shorts')
        elif x.startswith('polo'): out.append('polo')
        elif x.startswith('pantalon'): out.append('pantalon')
        else: out.append(x)
    return out

def pick_name(text):
    t=text.strip(' .,!¡¿?')
    w=fold(t)
    if len(t)<=90 and NAME_RE.fullmatch(t) and not CITY_RE.fullmatch(w) and not STOP_NAME.intersection(w.split()):
        return t
    return ''

def summarize_window(messages: list[dict[str, str]], *, verified_window: bool=False, verified_phone: str='') -> dict[str, Any]:
    fields={x:'' for x in ('nombre','ci','departamento','sucursal','telefono','pedido')}
    review=set()
    if not verified_window or not isinstance(messages,list) or not 1<=len(messages)<=32:
        return dict(status='review',fields=fields,review=['ventana del pedido no confirmada'])
    # Phone is separately verified operational metadata, never a number inferred from chat.
    if re.fullmatch(r'(?:\+591[ -]?)?[67]\d{7}',verified_phone): fields['telefono']=verified_phone
    else: review.add('teléfono no verificado')
    expected=None; staff_product=''; chosen_product=''; size=''; color=''; quantity=1
    selection_uncertain=False; multiple=False; cancelled=False; after_city=False
    for msg in messages:
        if not isinstance(msg,dict) or not isinstance(msg.get('text'),str) or msg.get('role') not in {'staff','customer','bot'}:
            review.add('mensaje sin origen verificable'); continue
        t=msg['text'].strip()
        if not t: continue
        if len(t)>MAX_TEXT:
            review.add('mensaje extenso para revisar'); continue
        s=fold(t)
        city_precedes, after_city = after_city, False
        if msg['role'] in {'staff','bot'}:
            expected=None
            if re.search(r'\b(?:nombre completo|nombre y apellido)\b',s) and '?' in t: expected='name'
            elif re.search(r'\b(?:sucursal|agencia|zona|transporte|direccion|ubicacion)\b',s) and '?' in t: expected='destination'
            elif re.search(r'\b(?:talle|talla|color|cual|cual de|cual te)\b',s) and '?' in t:
                expected='variant'
                mentioned=set(product(s))
                staff_product=next(iter(mentioned)) if len(mentioned)==1 else ''
            continue
        ask=expected; expected=None
        if re.search(r'\b(?:cancela(?:me)?(?: el pedido)?|no quiero (?:comprar|el pedido)|no mandes|ya no lo quiero)\b',s):
            cancelled=True; continue
        ct=CITY_RE.fullmatch(s)
        if ct:
            fields['departamento']=CITIES[ct.group(1)]; after_city=True; continue
        if NAME_PREFIX.match(t) or ask=='name':
            name=pick_name(NAME_PREFIX.sub('',t))
            if name:
                fields['nombre']=name; continue
        # An adjacent city followed by a short, capitalized name is only a
        # suggestion for review, not verified customer identity.
        if city_precedes and chosen_product and color and size and not fields['nombre'] and t[:1].isupper() and len(t.split()) in (2,3):
            suggested=pick_name(t)
            if suggested:
                fields['nombre']=suggested; review.add('revisar nombre sin confirmar'); continue
        if DEST_PREFIX.match(t):
            dest=DEST_PREFIX.sub('',t).strip()
            if 2<len(dest)<=120: fields['sucursal']=dest;continue
        if ask=='destination' and re.fullmatch(r'https://(?:maps\.app\.goo\.gl/[\w-]+|(?:www\.)?google\.com/maps/[^\s]+)',t):
            fields['sucursal']=t; continue
        if ask=='destination' and len(t)<=100 and re.search(r'\b(zona|sucursal|agencia|terminal|avenida|calle)\b',s):
            fields['sucursal']=t;continue
        ps=product(s)
        colors=[{'negra':'negro','blanca':'blanco','roja':'rojo'}.get(c,c) for c in COLOR.findall(s)]
        sizes=[m.group(1).upper() for m in SIZE.finditer(t) if m.group(1).upper() not in {'S','M','L'} or m.group(1).isupper() or re.search(r'\b(?:talle|talla)\b|\ben [sml]\b',s)]
        # Mere requests for availability, price or logistics do not update a confirmed order.
        if '?' in t and not re.search(r'\b(quiero|llevo|mejor|cambia|elijo|confirmo)\b',s): continue
        if not (ps or colors or sizes) or not (CHOICE.search(s) or ask=='variant' or len(s.split())<=4): continue
        if len(set(ps))>1 or len(ps)>1 or re.search(r'\b(?:y otra|y otro|ademas)\b',s): multiple=True; continue
        correction=bool(re.search(r'\b(mejor|cambiame|cambia|corrijo|al final|prefiero)\b',s))
        if HEDGE.search(s) and (len(set(colors))>1 or len(set(sizes))>1 or re.search('no se|capaz',s)):
            selection_uncertain=True;continue
        if len(set(colors))>1 or len(set(sizes))>1:
            if not correction: multiple=True;continue
        if correction: selection_uncertain=False
        if ps:
            if chosen_product and chosen_product!=ps[-1] and not correction:
                multiple=True; continue
            if chosen_product and chosen_product!=ps[-1] and correction: color='';size=''
            chosen_product=ps[-1]
        elif not chosen_product and ask=='variant' and staff_product and (colors or sizes):
            chosen_product=staff_product
        if sizes: size=sizes[-1]
        if colors: color=colors[-1]
        q=re.search(r'\b(\d{1,2})\s+(?:henleys?|polos?|shorts?|bermudas?|pantalones?|unidades)\b',s)
        if q and 1<=int(q.group(1))<=50: quantity=int(q.group(1))
    if cancelled: review.add('posible cancelación')
    if multiple: review.add('varias variantes o prendas por confirmar')
    if selection_uncertain: review.add('variante en duda')
    for key,val in [('producto',chosen_product),('talle',size),('color',color),('nombre completo',fields['nombre']),('destino',fields['departamento']),('entrega',fields['sucursal'])]:
        if not val: review.add('falta '+key)
    valid={'henley':({'M','L','XL'},{'negro','blanco','azul','azul marino','celeste','beige','arena','marron'}),
           'camisa':({'M','L','XL'},{'celeste','azul marino','azul','negro','blanco','crema','beige','gris'}),
           'polo':({'M','L','XL'},{'negro','blanco','azul','azul marino','beige'}),
           'shorts':({'S','M','L','XL'},{'crema','ocre','beige','verde claro','verde','perla','arena','blanco','negro','celeste'}),
           'shorts_bano':({'M','L','XL'},{'negro','blanco','marfil','arena','celeste','verde oliva','verde agua','rojo'}),
           'pantalon':({'M','L','XL'},{'beige','blanco','azul marino','bordo','celeste','verde claro'})}
    if chosen_product and size and color:
        vs,vc=valid[chosen_product]
        if size not in vs or color not in vc: review.add('variante fuera del catálogo confirmado')
        else:
            label={'henley':'Henley','camisa':'Camisa manga larga','polo':'Polo','shorts':'Short','shorts_bano':'Shorts de baño','pantalon':'Pantalón'}[chosen_product]
            fields['pedido']=f'{quantity} × {label} {color} {size}'
    return dict(status='review' if review else 'ready',fields=fields,review=sorted(review))
