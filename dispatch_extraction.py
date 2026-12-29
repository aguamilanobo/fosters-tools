"""Bounded dispatch suggestions from checkout blocks and verified chat turns."""
import re
from dispatch_summary import CITIES, CITY_RE, fold, pick_name

COLORS = (
    "azul marino", "verde claro", "verde oliva", "verde agua", "azul noche", "blanco perla",
    "celeste", "negro", "negra", "blanco", "blanca", "marfil", "arena", "crema", "beige", "gris",
    "marron", "verde", "azul", "perla", "ocre", "bordo", "rojo", "roja", "navy"
)
ITEM = re.compile(r"\b(henleys?|camisas?(?:\s+(?:henley|manga\s+larga|con\s+cuello|fosters|de\s+vestir))?|polos?|shorts?\s+de\s+bano|mallas?(?:\s+de\s+bano)?|trajes?\s+de\s+bano|banador(?:es)?|shorts?|bermudas?|pantalones?|pantalon)\b")
COLOR_RX = re.compile(r"\b(" + "|".join(COLORS) + r")\b")
SIZ = re.compile(r"\b(?:(?:talle|talla)\s*[:=-]?\s*|en\s+)(xxl|xl|xs|s|m|l)\b"
                 r"|(?:[,/\-]\s*|\s+)(xxl|xl|xs|s|m|l)\s*[\s.!]*$")
CANCEL = re.compile(r"\b(?:cancela(?:me|r|do)?(?: el pedido)?|no (?:me )?(?:lo )?(?:mandes|envies)|no quiero (?:comprar|el pedido)|ya no (?:lo )?quiero)\b")
CHANGE = re.compile(r"\b(?:mejor|cambia(?:me|lo)?|corrijo|al final|prefiero|en vez de)\b")
LINES = re.compile(r"[\r\n]+")
PROMPT_NAME = re.compile(r"\b(?:nombre completo|nombre y apellido|datos del destinatario)\b")
PROMPT_SHIP = re.compile(r"\b(?:sucursal|agencia|terminal|transporte|direccion|ubicacion)\b")
BAD_SHIP = re.compile(r"\b(?:cuando|cuanto|cuesta|precio|podes|podria|cual|cuales|o bien|por confirmar|avisa)\b")
MAX_LABEL = 125

def _trim(value, limit):
    value = " ".join(value.strip(" :;*•\t").split())
    return value if 0 < len(value) <= limit else ""

def _city(value):
    s = fold(value).strip(" ,.!:;")
    d = {
        "el alto": "La Paz", "trinidad": "Beni", "riberalta": "Beni",
        "sucre": "Chuquisaca", "cobija": "Pando", "sacaba": "Cochabamba",
        "quillacollo": "Cochabamba", "chimore": "Cochabamba", "uyuni": "Potosí",
        "yacuiba": "Tarija", "montero": "Santa Cruz de la Sierra", "warnes": "Santa Cruz de la Sierra",
    }
    m = CITY_RE.fullmatch(s)
    if m:
        s = m[1]
    else:
        # Match an explicitly stated place, not a passing mention.
        starts = re.match(r"^(?:soy de|estoy en|vivo en|para|envio a|envio para)\s+(.+)", s)
        if not starts: return ""
        matches = [place for place in CITIES if re.match(re.escape(place) + r"\b", starts[1])]
        if not matches: return ""
        s = max(matches,key=len)
    return d.get(s, CITIES.get(s, ""))

def _phone(s):
    s = re.sub(r"[\s()-]+", "", s)
    return s if re.fullmatch(r"(?:(?:\+?591))?[67]\d{7}", s) else ""

def _ci(s):
    s = s.strip()
    return s if re.fullmatch(r"\d{5,12}(?:[- ](?:\d[A-Z]|[A-Z]{1,3}))?", s, re.I) else ""

def _name(s):
    if not s or not all(c not in s for c in ("?", "!", "@", ":")):
        return ""
    n = pick_name(s)
    if re.search(r"\b(?:buenas|tardes|buenos|dias|muchas|por|todo|correcto|perfecto|si|genial|porfa|ok|podria|seria|que|mucho|gracias)\b",fold(n)):
        return ""
    return n

def _item(value):
    cleaned = re.sub(r"\s*(?:[—–-]|\|)\s*(?:bs\.?\s*\d[\d.,]*|\d[\d.,]*\s*bs\.?)\s*$", "", fold(value), flags=re.I)
    cleaned = re.sub(r"\s*\(\s*(?:bs\.?\s*\d[\d.,]*|\d[\d.,]*\s*bs\.?)\s*\)\s*$", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*\|\s*", " ", cleaned)
    cleaned = re.sub(r"\b(henleys?|camisas?(?:\s+(?:de\s+lino\s+)?manga\s+larga|\s+con\s+cuello|\s+fosters|\s+de\s+vestir)?|polos?|shorts?\s+de\s+bano|mallas?(?:\s+de\s+bano)?|trajes?\s+de\s+bano|banador(?:es)?|shorts?|bermudas?|pantalones?|pantalon)\s+fosters\b", r"\1", cleaned)
    s = re.sub(r"\s+", " ", cleaned).strip(" *•-")
    products = list(ITEM.finditer(s))
    colors = list(COLOR_RX.finditer(s))
    if len(products) != 1 or len(colors) != 1:
        return ""
    size = SIZ.search(s)
    adjacent = re.match(r"^[\s,/:=-]+(xxl|xl|xs|s|m|l)\b", s[colors[0].end():])
    if not size and not adjacent: return ""
    if size and adjacent and (size[1] or size[2]) != adjacent[1]: return ""
    p = products[0][0]
    if p.startswith("henley") or ("camisa" in p and "henley" in p): label = "Henley"
    elif p.startswith("camisa"): label = "Camisa manga larga"
    elif "de bano" in p or p.startswith(("malla", "traje", "banador")): label = "Shorts de baño"
    elif p.startswith(("short","bermuda")): label = "Short"
    elif p.startswith("polo"): label = "Polo"
    else: label = "Pantalón"
    if not label:
        return ""
    q = re.search(r"\b(\d{1,2}|un|una|dos|tres|cuatro)\s*[x×]?\s*$", s[:products[0].start()])
    quantity = 1 if not q else int(q[1]) if q[1].isdigit() else {"un":1,"una":1,"dos":2,"tres":3,"cuatro":4}[q[1]]
    if not 1 <= quantity <= 50:
        return ""
    color = {"negra":"negro","blanca":"blanco","roja":"rojo","navy":"azul marino"}.get(colors[0][0], colors[0][0])
    sz = ((size[1] or size[2]) if size else adjacent[1]).upper()
    return f"{quantity} × {label} {color} {sz}"

def _items(text, checkout=False):
    parts = re.split(r"[\r\n;]+|\s+(?:y|más|\+)\s+(?=(?:\d{1,2}\s*[x×]?\s*|un(?:a)?\s+|otro\s+)?(?:henley|polo|short|bermuda|malla|traje|ba[ñn]ador|camisa|pantal))", text, flags=re.I)
    out = []
    for part in parts:
        s = re.sub(r"^[^\w]+","",fold(part))
        if not ITEM.search(s):
            continue
        if checkout and not re.match(r"^[\s>*•-]*(?:\d{1,2}\s*[x×]?\s*|un(?:a)?\s+)?(?:henley|polo|short|bermuda|malla|traje|banador|camisa|pantal)", s):
            continue
        x = _item(part)
        if not x:
            # Never silently drop part of an explicitly enumerated order.
            return ""
        out.append(x)
    value = " / ".join(out)
    return value if 0 < len(value) <= 250 and len(set(out)) == len(out) else ""

def _shipping(value):
    s=fold(value)
    if "?" in value or BAD_SHIP.search(s):
        return ""
    candidate=re.search(r"\b(?:sucursal|agencia|terminal|copacabana|el dorado|zona|barrio|avenida|calle)\b",s)
    if not candidate:
        return ""
    # Staff often append payment or timing to the carrier confirmation.
    found=re.search(r"\b(?:copacabana|el dorado)\b",s)
    if found:
        return "Copacabana" if found[0]=="copacabana" else "El Dorado"
    if re.match(r"^(?:sucursal|agencia|terminal|zona|barrio|calle|avenida)",s):
        return _trim(value,MAX_LABEL)
    return ""

def _labeled(text):
    out = {}
    pending = ""
    for line in LINES.split(text):
        line = line.strip(" \t*•_")
        if not line: continue
        if ":" in line:
            key, data = line.split(":",1)
            key = fold(key)
        else:
            key, data = fold(line), ""
        normal = ""
        if key in {"nombre","nombre completo","nombre y apellido","destinatario","a nombre de"}: normal="nombre"
        if key in {"ci","c i","c.i.","cedula","carnet","documento"}: normal="ci"
        if key in {"telefono","celular","whatsapp","numero de contacto","numero de celular"}: normal="telefono"
        if key in {"departamento","ciudad","destino","departamento/ciudad","departamento / ciudad"}: normal="departamento"
        if key in {"transporte","transportista","empresa de transporte"}: normal="_transporte"
        elif key in {"direccion","direccion de envio","ubicacion","zona","direccion de entrega","sucursal","agencia","barrio","recoger en","retiro en","entrega en","recojo en","recibir en","envio a","punto de entrega","retirar en","recoger por","recojer en","recoger en sucursal","entregar en","agencia de retiro","envio en"}: normal="sucursal"
        if not normal:
            if not pending: continue
            normal,data=pending,line
        if not data.strip():
            pending=normal
            continue
        pending=""
        v=data.strip()
        if normal=="nombre": v=_name(v)
        elif normal=="departamento": v=_city(v)
        elif normal=="telefono": v=_phone(v)
        elif normal=="ci": v=_ci(v)
        else:
            # Bare location URLs are tied to an explicit delivery field.
            v=_trim(v,MAX_LABEL)
            if fold(v) in {"n/a","na","sin indicar","ninguna","no","-","no aplica","por definir","pendiente"}: v=""
        if v: out[normal]=v
    transporte = out.pop("_transporte", "")
    if transporte:
        transporte_norm = CARRIER_NAMES.get(fold(transporte), transporte)
        branch = out.get("sucursal", "")
        if branch and fold(branch) != fold(transporte_norm):
            out["sucursal"] = f"{branch[:70]} · Transporte: {transporte_norm[:34]}"
        else:
            out["sucursal"] = transporte_norm[:MAX_LABEL]
    return out


def customer_shipping_block(value):
    """A recipient-shipping block is not an order or a payment confirmation."""
    if not isinstance(value,str) or len(value)>1800 or "?" in value:
        return {}
    lines=[line.strip(" \t*•") for line in LINES.split(value) if line.strip(" \t*•")]
    if not 3<=len(lines)<=12:
        return {}
    name=_name(lines[0])
    # A bare line is only treated as a name in this well-anchored layout.
    if not name or len(lines[0].split())>5 or not lines[0].istitle() or _city(lines[0]):
        return {}
    if any(ch.isdigit() for ch in lines[0]):
        return {}
    phone, ci, city, carrier="", "", "", ""
    city_line=""
    landmark=""
    preferred=""
    for line in lines[1:]:
        s=fold(line)
        m=re.fullmatch(r"(?:ci|c[.]i[.]?|cedula|carnet)\s*[:#-]?\s+(.+)",s)
        if m and _ci(m[1]):
            if ci and ci!=_ci(m[1]): return {}
            ci=_ci(m[1])
            continue
        m=re.fullmatch(r"(?:(?:telefono|celular|whatsapp)\s*[:#-]?\s+)?([+\d() -]{8,20})",s)
        if m and _phone(m[1]):
            if phone and phone!=_phone(m[1]): return {}
            phone=_phone(m[1])
            continue
        recognized=_city(line)
        if not recognized and re.fullmatch(r"trinidad[ ,/-]+beni",s):
            recognized="Beni"
        if recognized:
            if city and city!=recognized: return {}
            city=recognized
            city_line=_trim(line,35)
            continue
        m=re.match(r"^(?:envieme|enviame|mandeme|mandame|enviar|envio|mande)\s+por\s*[:\-]?\s*",s)
        if m:
            # fold() is accent-insensitive; split by the number of prefix words.
            # Preserve the original spelling of the carrier.
            cm=re.match(r"^\S+\s+por\s*[:\-]?\s*(.+)$",line,re.I)
            if not cm: continue
            candidate=_trim(cm[1],70)
            if candidate and not BAD_SHIP.search(fold(candidate)) and re.fullmatch(r"[\wÁÉÍÓÚÜÑáéíóúüñ .&\-]+",candidate):
                if carrier and carrier!=candidate:return {}
                carrier=candidate
            continue
        if re.search(r"\bterminal\b",s) and len(line)<180 and not BAD_SHIP.search(s):
            # A long note may describe alternatives. Keep a landmark without
            # silently choosing one of the buildings from that description.
            if "terminal bimodal" in s:
                landmark="frente a la Terminal Bimodal" if re.search(r"\b(?:frente|diagonal)\b",s) else "Terminal Bimodal"
        if re.search(r"\b(?:envia|enviar|manda|mandar)\s+por (?:la )?bodega mas grande\b",s):
            preferred="bodega más grande"
    if not (phone and city):
        return {}
    pieces=[carrier] if carrier else []
    if carrier and city_line and fold(city_line)!=fold(city):
        pieces.insert(0,city_line)
    if landmark:
        pieces.append(landmark)
    if preferred:
        pieces.append(preferred)
    shipment=" · ".join(pieces)
    if len(shipment)>MAX_LABEL:
        shipment=" · ".join([p for p in pieces if p!=landmark])
    if len(shipment)>MAX_LABEL:
        shipment=carrier
    return dict(nombre=name,departamento=city,sucursal=shipment,telefono=phone,**({"ci":ci} if ci else {}))


def latest_customer_delivery(rows, *, reject_new_order=False):
    """Do not recover an old recipient over a later conflicting request."""
    deliveries=[(i,fields) for i,(_,_,role,text) in enumerate(rows)
                if role=="customer" and (fields:=customer_shipping_block(text))]
    if not deliveries:
        return {}
    i, chosen=deliveries[-1]
    for *_,role,text in rows[i+1:]:
        if role!="customer": continue
        s=fold(text)
        labels=_labeled(text)
        city=_city(text)
        if reject_new_order and (
            (("\n" in text and "pedido" in s and ITEM.search(s)) or
             (not "?" in text and _items(text) and re.match(r"^(?:quiero|llevo|elijo|confirmo|dame|manda|me quedo|prefiero)\b",s)))):
            return {}
        if city and city != chosen.get("departamento"):
            return {}
        if re.match(r"^(?:envieme|enviame|mande|mandame|enviar)\s+por\b",s) and not customer_shipping_block(text):
            return {}
        if (CANCEL.search(s) or re.search(r"\bcancelo\b",s) or CHANGE.search(s) or
            any(labels.get(k) and chosen.get(k) and fold(labels[k])!=fold(chosen[k])
                for k in ("nombre","departamento","sucursal","telefono"))):
            return {}
    return chosen


def extract_dispatch(rows):
    """Extract only explicit evidence; absent/conflicting fields remain for review."""
    checkout = []
    for i,(_,_,role,value) in enumerate(rows):
        s=fold(value)
        if role=="customer" and "\n" in value and "pedido" in s and ("nombre:" in s or "subtotal" in s or "talle" in s):
            items = _items(value,checkout=True)
            if items: checkout.append((i,items))
    if len(checkout)>1:
        if len({x[1] for x in checkout})>1: return {}
    begin=checkout[-1][0] if checkout else 0
    scoped=rows[begin:]
    if any(CANCEL.search(fold(v)) for *_,role,v in scoped if role=="customer"):
        return {}
    output = {}
    staff_recap=""
    want_name=None
    asked_ship=None
    asked_ci=None
    variant_options=[]
    buyer_selected=""
    changed_checkout=False
    corrected_pack=""
    for j,(_,_,role,text) in enumerate(scoped):
        if not text or len(text)>5000: continue
        s=fold(text)
        if checkout and j and role=="customer":
            newer=_split_correction(s,checkout[-1][1])
            if newer:
                changed_checkout=True
                corrected_pack=newer
                buyer_selected=""
                variant_options=[]
            elif (CHANGE.search(s) and (ITEM.search(s) or COLOR_RX.search(s) or SIZ.search(s))) or CORRECT_SIZE.search(s):
                changed_checkout=True
                corrected_pack=""
                buyer_selected=""
                variant_options=[]
        if role!="customer":
            if PROMPT_NAME.search(s) and not ":" in s and len(s)<=160: want_name=j
            if len(s)<=150 and re.search(r"\b(?:ci|carnet|cedula|documento)\b",s) and re.search(r"\b(?:nombre|pasame|decime|envia|envie|necesito|requiero|me manda|podria)\b",s): asked_ci=j
            if PROMPT_SHIP.search(s) and ("?" in text or re.search(r"\b(?:decime|indicame|envia|enviame|pasame|dime|mandame)\b",s)):
                asked_ship=j
            if "?" not in text and re.search(r"\b(?:por transporte|envio por|despacho por|mandamos por|va por|en el dorado|por copacabana|en copacabana|por el dorado|por la agencia)\b",s):
                ship = _shipping(text)
                if ship and not output.get("sucursal"): output["sucursal"]=ship
            if re.match(r"^(?:perfecto|correcto|listo|confirmado|entonces|te confirmo|quedamos)\b",s):
                # Strip a trailing price/logistics question, but not order lines.
                rec=re.split(r"\b(?:de que ciudad|a que ciudad|precio|total|bs)\b",fold(text),1)[0]
                found=_items(rec)
                if found: staff_recap=found
            continue
        fields=customer_shipping_block(text)
        labeled=_labeled(text)
        compact=re.sub(r"\s+(?=(?:nombre(?: completo)?|telefono|teléfono|celular|departamento|ciudad|destino|sucursal|transporte)\s*:)", "\n", text, flags=re.I)
        fields.update(_labeled("\n".join(_summary_parts(compact))))
        fields.update(labeled)
        if plain_phone:=_phone(text): fields["telefono"]=plain_phone
        output.update(fields)
        if asked_ci is not None and 0<j-asked_ci<=3 and output.get("nombre") and not output.get("ci") and _ci(text) and not _phone(text):
            output["ci"]=_ci(text)
        city=_city(text.split("\n",1)[0])
        if city: output["departamento"]=city
        explicit_name = re.match(r"^(?:mi nombre(?: completo)? es|me llamo|a nombre de)\s+(.+)$",text.strip(),re.I)
        if explicit_name and _name(explicit_name[1]): output["nombre"]=_name(explicit_name[1])
        if want_name is not None and 0<j-want_name<=3 and not fields.get("nombre") and not output.get("nombre"):
            candidate=_name(text) if "\n" not in text else ""
            if candidate and sum(w[:1].isupper() for w in candidate.split())>=2:
                output["nombre"]=candidate
        if asked_ship is not None and 0<j-asked_ship<=3 and not fields.get("sucursal"):
            shipped=_shipping(text)
            if shipped: output["sucursal"]=shipped
            if re.fullmatch(r"https://(?:maps\.app\.goo\.gl/[\w-]+|(?:www\.)?google\.com/maps/[^\s]+)",text):
                output["sucursal"]=_trim(text,MAX_LABEL)
        if "?" not in text and not re.search(r"\b(?:precio|cuanto|tienen|disponible|tambien|o|capaz|tal vez)\b",s):
            item=_items(text)
            if item and (re.search(r"\b(?:quiero|llevo|elijo|confirmo|dame|manda|me quedo|prefiero)\b",s)
                         or re.match(r"^(?:\d{1,2}\s*[x×]?\s*)?(?:polo|henley|camisa|short|malla|traje|banador|bermuda|pantal)",s)):
                if CHANGE.search(s): variant_options=[item]
                elif item not in variant_options: variant_options.append(item)
                buyer_selected=item
        if staff_recap and re.search(r"^(?:si\b|correcto\b|confirmo\b|perfecto\b|dale\b|(?:precio\s+)?por los dos\b|por las dos\b|los dos\b|ambos\b)",s) and "?" not in text:
            # A recognized acknowledgment ties the suggested recap to the buyer.
            if " / " not in staff_recap or re.search(r"\b(?:dos|ambos|ambas)\b",s):
                variant_options=[staff_recap]
                buyer_selected=staff_recap
    if checkout:
        if not changed_checkout: output["pedido"]=checkout[-1][1]
        elif corrected_pack: output["pedido"]=corrected_pack
        elif buyer_selected and len(variant_options)==1: output["pedido"]=buyer_selected
        else: output["pedido"]=""
    elif len(variant_options)==1: output["pedido"]=buyer_selected
    route=_route_context(scoped,output.get("sucursal",""),output.get("departamento",""))
    if route: output["sucursal"]=route
    elif _city(output.get("sucursal","")): output.pop("sucursal",None)
    return output


CARRIER_NAME = re.compile(r"\b(?:el dorado|trans(?:porte)? copacabana|copacabana|trans(?:porte)? tupiza|flota bolivar|6 de octubre|expreso tarija|todo turismo|trans(?:porte)? quirquincho|trans(?:porte)? azul|yango|recojo en oficina|delivery)\b")
CARRIER_NAMES = {
    "el dorado": "El Dorado",
    "trans copacabana": "Trans Copacabana",
    "transporte copacabana": "Copacabana",
    "copacabana": "Copacabana",
    "trans tupiza": "Trans Tupiza",
    "transporte tupiza": "Trans Tupiza",
    "flota bolivar": "Flota Bolívar",
    "6 de octubre": "6 de Octubre",
    "expreso tarija": "Expreso Tarija",
    "todo turismo": "Todo Turismo",
    "trans quirquincho": "Trans Quirquincho",
    "transporte quirquincho": "Trans Quirquincho",
    "trans azul": "Trans Azul",
    "transporte azul": "Trans Azul",
    "yango": "Yango",
    "recojo en oficina": "Recojo en oficina",
    "delivery": "Delivery",
}
BRANCH = re.compile(r"\b(?:zona (?:sur|norte|este|oeste|centro)|(?:sucursal|agencia) (?:[a-z]+ ?){1,5})\b")
YES = re.compile(r"^(?:si\b|dale\b|correcto\b|perfecto\b|de acuerdo\b|esta bien\b)")
EXPLICIT_T = re.compile(r"^(?:transporte|transportista|empresa de transporte|envio por|enviame por|envieme por|mandame por|mande por|por transporte)\s*[:\-]?\s+(.+)$")

def _carrier(text):
    found={CARRIER_NAMES[m[0]] for m in CARRIER_NAME.finditer(fold(text))}
    return next(iter(found)) if len(found)==1 else ""

def _route_context(rows, current="", department=""):
    """Preserve the wire format for old desktop clients, but distinguish the fields."""
    carrier=branch=""
    if current.startswith("Transporte: "):
        carrier=current.removeprefix("Transporte: ")
    elif current:
        left, delim, right=current.partition(" · Transporte: ")
        if delim:
            branch,carrier=left,right
        else:
            known=_carrier(current)
            if known and fold(current) in CARRIER_NAMES:
                carrier=known
            elif not _city(current):
                branch=current
    pending=""
    proposed_at=-1
    for j,(_,_,role,text) in enumerate(rows):
        if len(text)>5000:
            continue
        is_bot = role == "bot"
        s=fold(text)
        known=_carrier(text)
        if not is_bot and role=="staff" and "?" in text and known and re.search(r"\b(?:por|transporte)\b",s):
            pending,proposed_at=known,j
            continue
        if "?" in text:
            continue
        if role=="customer" and pending and j-proposed_at<=4 and YES.match(s):
            carrier,pending=pending,""
        for part in _summary_parts(text):
            p=fold(part)
            if is_bot and not re.match(r"^(?:transporte|sucursal|agencia|envio)\s*:", p):
                continue
            m=EXPLICIT_T.fullmatch(p)
            if m and not BAD_SHIP.search(p) and not re.search(r"\b(?:o|confirma|confirmar|si)\b",m[1]):
                value=(part.split(":",1)[1].strip() if ":" in part else m[1])
                if not re.search(r"\b(?:bodega|agencia|sucursal|favor)\b",fold(value)):
                    if known:
                        carrier=known
                    elif re.match(r"^trans(?:porte|portes)?\s+[a-z]",m[1]) or p.startswith(("transporte:", "transportista:", "empresa de transporte:")):
                        if re.fullmatch(r"[\w .&-]{2,34}",value) and not _city(value):
                            carrier=value
            if known and not BAD_SHIP.search(p) and not re.search(r"\b(?:o|capaz|quizas|podria|podemos)\b",p):
                if re.search(r"\b(?:va por|mandamos por|despacho por|envio por|enviar por|envio:|destino:)\b",p) or (p in CARRIER_NAMES and role=="customer"):
                    carrier=known
            b=BRANCH.search(p)
            if not BAD_SHIP.search(p) and not re.search(r"\b(?:o|capaz|quizas)\b",p):
                if b and b[0].startswith("zona "):
                    branch=b[0].title()
                elif p.startswith(("sucursal:", "agencia:")):
                    candidate=part.split(":",1)[1].strip()
                    if candidate and not _city(candidate) and not _carrier(candidate):
                        branch=candidate[:70]
    if carrier and branch:
        return f"{branch[:70]} · Transporte: {carrier[:34]}"
    return (carrier if _carrier(carrier) else ('Transporte: '+carrier)) if carrier else branch

CORRECT_SIZE = re.compile(r"\b(?:error.{0,45}(?:talla|talle)|(?:talla|talle) (?:correct[oa]|es)|cambi(?:a|ar|e|o) (?:el )?(?:talla|talle))\b")
COLOR_SPLIT = re.compile(r"\b(?:eran|son|quiero|serian)\s+(uno|una|dos|tres|cuatro|\d{1,2})\s+(xxl|xl|xs|s|m|l)\s+(.+)")
UNIT_COLOR = re.compile(r"\b(?:uno|una)\s+(" + "|".join(COLORS) + r")\b")

def _split_correction(s, old):
    summary=COLOR_SPLIT.search(s)
    variants=[re.fullmatch(r"(\d+) × (Henley|Camisa manga larga|Shorts de baño|Short|Polo|Pantalón) .+",x) for x in old.split(" / ")]
    if not summary or not all(variants) or len({m[2] for m in variants})!=1:
        return ""
    colors=[{"blanca":"blanco","negra":"negro","navy":"azul marino"}.get(x,x) for x in UNIT_COLOR.findall(summary[3])]
    num={"uno":1,"una":1,"dos":2,"tres":3,"cuatro":4}.get(summary[1],summary[1])
    rest=UNIT_COLOR.sub("",summary[3]).strip(" ,.!;")
    if re.sub(r"\by\b|[\s,.;]+","",rest):
        return ""
    if len(colors)!=int(num) or len(colors)!=len(set(colors)) or len(colors)!=sum(int(m[1]) for m in variants):
        return ""
    return " / ".join(f"1 × {variants[0][2]} {c} {summary[2].upper()}" for c in colors)

# Staff recaps have stronger evidence than incidental mentions in the chat.
# A name, concrete goods, and a route must all refer to the same message.
RECAP_LABEL = re.compile(
    r"(?i)(?:\s*[,;|]\s+|\s+[•●]\s*)"
    r"(?=(?:nombre(?: completo| y apellido)?|destinatario|cliente|pedido|prendas?|productos?|"
    r"tall[ae]s?|color(?:es)?|departamento|ciudad|destino|env[ií]o|sucursal|agencia|transporte|"
    r"zona|direcci[oó]n|ubicaci[oó]n|tel[eé]fono|celular|ci|carnet)\s*[:\-])"
)
RECAP_ITEM = re.compile(r"^(?:pedido|prendas?|productos?|art[ií]culos?)\s*[:\-]\s*",re.I)
RECAP_SIZE = re.compile(r"^(?:tall[ae]|tall[ae]s)\s*[:\-]\s*(xxl|xl|xs|s|m|l)\s*$",re.I)
RECAP_COLOR = re.compile(r"^colores?\s*[:\-]\s*(.+)",re.I)
RECAP_MARKER = re.compile(r"^(?:resumen(?: de (?:pedido|despacho|envio))?|pedido confirmado|despacho confirmado|datos de envio)\b")
ROUTE = re.compile(r"^(?:destino|departamento|ciudad|envio(?: a| por)?|enviar a|despacho a|entrega en)\s*[:\-]\s*(.+)")
CITY_WORDS = sorted(CITIES,key=len,reverse=True)

def _summary_parts(text):
    parts=[]
    for ln in RECAP_LABEL.sub("\n",text).splitlines():
        ln=re.sub(r"^[^\w*]+","",ln.strip(" \t*"))
        ln=re.sub(r"\*+", "",ln).strip()
        if not ln: continue
        # Accept the usual WhatsApp formatting without depending on emoji.
        ln=re.sub(r"^(cliente)(?=\s*[:\-])","Nombre",ln,flags=re.I)
        ln=re.sub(r"^((?:nombre(?: completo| y apellido)?|destinatario|departamento|ciudad|destino|"
                  r"direcci[oó]n|sucursal|zona|transporte|agencia|ubicaci[oó]n|celular|tel[eé]fono|ci|carnet))\s+-\s+",
                  r"\1: ",ln,flags=re.I)
        parts.append(ln)
    return parts

def _summary_items(value, size="", color=""):
    chunks = re.split(r"\s*[/;\n]+\s*|\s+(?:y|más|\+)\s+(?=(?:\d{1,2}\s*[x×]?\s*|un(?:a)?\s+)?(?:henley|polo|short|bermuda|malla|traje|ba[ñn]ador|camisa|pantal))",value,flags=re.I)
    items=[]
    for chunk in chunks:
        chunk=RECAP_ITEM.sub("",chunk).strip(" *•-")
        if not ITEM.search(fold(chunk)):
            if chunk: return ""
            continue
        normal=fold(chunk)
        if color and not COLOR_RX.search(normal): chunk+=" "+color
        if size and not SIZ.search(normal): chunk+=" talle "+size
        item=_item(chunk)
        if not item: return ""
        items.append(item)
    val=" / ".join(items)
    return val if 0<len(val)<=250 and len(set(items))==len(items) else ""

def _staff_summary(text):
    if not isinstance(text,str) or len(text)>3000 or "?" in text: return {}
    parts=_summary_parts(text)
    if len(parts)<3: return {}
    fields=_labeled("\n".join(parts))
    label_items=[]
    naked_items=[]
    sizes={m[1].upper() for ln in parts if (m:=RECAP_SIZE.fullmatch(ln))}
    colors={fold(m[1]) for ln in parts if (m:=RECAP_COLOR.match(ln)) and COLOR_RX.fullmatch(fold(m[1]))}
    if len(sizes)>1 or len(colors)>1: return {}
    full_names=[]
    in_items = False
    for ln in parts:
        s=fold(ln)
        if RECAP_ITEM.match(ln):
            rest = RECAP_ITEM.sub("",ln).strip()
            if rest:
                label_items.append(rest)
            in_items = True
            continue
        if in_items and re.match(r"^(?:total|pago|nota|observaci[oó]n|subtotal|env[ií]o|descuento|nombre|departamento|ciudad|transporte|sucursal|agencia|tel[eé]fono|ci|ref)\s*[:\-]", s):
            in_items = False
        if ITEM.search(s) and re.match(r"^(?:(?:\d{1,2}|un|una|dos|tres|cuatro)\s*[x×]?\s+)?(?:henley|polo|short|bermuda|malla|traje|banador|camisa|pantal)",s):
            naked_items.append(ln)
            continue
        in_items = False
        route=ROUTE.match(s)
        if route:
            value=ln.split(":",1)[1].strip() if ":" in ln else route[1]
            primary=re.split(r"\s+[-/–]\s+|[,;]",value,maxsplit=1)
            # A route often combines a department and carrier on one line.
            city=next((_city(x) for x in primary if _city(x)), "")
            if not city:
                suffix=fold(value)
                known=next((x for x in CITY_WORDS if re.match(re.escape(x)+r"\b",suffix)),"")
                city=_city(known)
            if city: fields["departamento"]=city
            if len(primary)==2 and city and not _city(primary[1]):
                route_detail=_trim(primary[1],MAX_LABEL)
                if route_detail: fields["sucursal"]=route_detail
            elif (carrier:=_shipping(value)):
                fields["sucursal"]=carrier
            elif not city and s.startswith(("envio:", "enviar a:", "entrega en:")) and (addr:=_trim(value,MAX_LABEL)):
                fields["sucursal"]=addr
            continue
        if city:=_city(ln): fields.setdefault("departamento",city); continue
        if ship:=_shipping(ln): fields.setdefault("sucursal",ship); continue
        if not RECAP_MARKER.match(s) and len(ln.split())<=5 and ln.istitle() and (name:=_name(ln)):
            full_names.append(name)
    explicit=bool(fields.get("nombre")) or bool(RECAP_MARKER.match(fold(parts[0])))
    if explicit and not fields.get("nombre") and len(set(full_names))==1:
        fields["nombre"]=full_names[0]
    items=_summary_items("\n".join(label_items+naked_items),next(iter(sizes),""),next(iter(colors),""))
    if not (explicit and fields.get("nombre") and items and (fields.get("sucursal") or fields.get("departamento"))):
        return {}
    fields["pedido"]=items
    route=_route_context([(None,None,"staff",text)], fields.get("sucursal",""), fields.get("departamento",""))
    if route: fields["sucursal"]=route
    return fields

def latest_staff_summary(rows):
    for i in range(len(rows)-1,-1,-1):
        role,value=rows[i][2:]
        if role not in ("staff","bot"): continue
        recap=_staff_summary(value)
        if not recap: continue
        # Do not apply a stale recap over a customer's later correction,
        # a different order, or a different labeled recipient or destination.
        for *_,source,later in rows[i+1:]:
            if source!="customer": continue
            s=fold(later)
            fields=_labeled(later)
            important=("nombre","departamento","sucursal")
            if (CANCEL.search(s) or CHANGE.search(s) or CORRECT_SIZE.search(s) or COLOR_SPLIT.search(s) or
                any(fields.get(k) and recap.get(k) and fold(fields[k])!=fold(recap[k]) for k in important) or
                ("\n" in later and "pedido" in s and ITEM.search(s)) or
                ("?" not in later and _items(later) and _items(later)!=recap["pedido"])):
                return {}
        return recap
    return {}

def whatsapp_profile_phone(page, payload):
    """Use the provider's linked WA participant, not phone-like chat content or LIDs."""
    if not re.fullmatch(r"waba_\d{5,30}",page) or not isinstance(payload,dict): return ""
    identity=payload.get("conv_from")
    profile=identity.get("id") if isinstance(identity,dict) else None
    m=re.fullmatch(r"wa_(591[67]\d{7})",profile) if isinstance(profile,str) else None
    if not m: return ""
    customers=payload.get("conv_customers")
    if not isinstance(customers,list): return ""
    if sum(isinstance(c,dict) and c.get("fb_id")==profile for c in customers)!=1: return ""
    return "+"+m[1]
