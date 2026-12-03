"""FOSTERS WhatsApp catalog and product-specific Botcake media plans."""
from fastapi import APIRouter
from typing import Optional
import re
import unicodedata

router = APIRouter()
SIZES = ["M", "L", "XL"]
SHORT_SIZES = ["S", "M", "L", "XL"]
SHORT_MEASUREMENTS = {
    "M": {"numeric_equivalent": "36 / 38", "length": 47, "width": 33},
    "L": {"numeric_equivalent": "40 / 42", "length": 48, "width": 35},
    "XL": {"numeric_equivalent": "44 / 46", "length": 49, "width": 38},
}
PANTS_MEASUREMENTS = {
    "M": {"length": 100, "hem": 21, "waist": 52},
    "L": {"length": 102.5, "hem": 22, "waist": 54},
    "XL": {"length": 104, "hem": 23, "waist": 56},
}
PRODUCT_PATTERNS = {
    "henley": r"\bhenleys?\b", "polo": r"\bpolos?\b",
    "shorts": r"\b(shorts?|bermudas?|pantalon(?:es)? cortos?)\b",
    "pantalon": r"\bpantalon(?:es)?\b(?!\s+cortos?\b)",
}
PRODUCTS = {
    "henley": {
        "id": "henley", "name": "Henley Fosters", "price_bs": 300,
        "material_label": "55% lino / 45% algodón", "closure": "Botones en el pecho",
        "fit": "Classic fit amplio", "status": "active",
        "colors": ["Negro", "Blanco", "Azul", "Celeste", "Beige"],
        "sizes": SIZES, "inventory_status": "unverified", "image_urls": {},
        "campaign_key": "henley",
        "availability_note": "Venta por dropshipping: continuar al envío sin consulta previa de inventario.",
        "stock_check_required": False, "fulfillment_model": "dropshipping",
    },
    "polo": {
        "id": "polo", "name": "Polo Fosters", "price_bs": 280,
        "material_label": "Algodón texturizado", "status": "active",
        "colors": ["Negro", "Beige", "Blanco", "Azul marino"],
        "sizes": SIZES, "inventory_status": "unverified", "image_urls": {},
        "campaign_key": "polo",
        "availability_note": "Venta por dropshipping: continuar al envío sin consulta previa de inventario.",
        "stock_check_required": False, "fulfillment_model": "dropshipping",
    },
    "shorts": {
        "id": "shorts", "name": "Shorts Fosters", "price_bs": 250,
        "material_label": "Lino y algodón", "status": "active",
        "colors": ["Crema", "Ocre", "Beige", "Verde claro", "Blanco", "Negro", "Celeste"],
        "sizes": SHORT_SIZES, "inventory_status": "unverified", "image_urls": {},
        "campaign_key": "shorts", "measurements_cm": SHORT_MEASUREMENTS,
        "measurement_note": "Referencias recuperadas de los shorts anteriores por indicación del negocio. Sin medidas confirmadas de S ni regla validada por altura/peso. Ancho plano: punto de medición no especificado; no llamarlo cintura o cadera.",
        "stock_check_required": False, "fulfillment_model": "dropshipping",
        "availability_note": "Venta por dropshipping: continuar al envío sin consulta previa de inventario.",
    },
    "pantalon": {
        "id": "pantalon", "name": "Pantalón largo Fosters", "price_bs": 300,
        "material_label": "Lino y algodón", "status": "active",
        "colors": ["Beige", "Blanco", "Azul marino", "Bordó", "Celeste", "Verde claro"],
        "sizes": SIZES, "inventory_status": "unverified", "image_urls": {},
        "campaign_key": "pantalon", "measurements_cm": PANTS_MEASUREMENTS,
        "measurement_note": "Guía original en cm: length=alto, hem=bota, waist=cintura. La imagen no especifica contorno/ancho plano ni estado del elástico: no duplicar ni convertir a medidas corporales. No hay fórmula validada por altura/peso.",
        "stock_check_required": False, "fulfillment_model": "dropshipping",
        "availability_note": "Venta por dropshipping: continuar al envío sin consulta previa de inventario.",
    },
}
COLOR_ALIASES = {
    "negra": "Negro", "negro": "Negro", "blanca": "Blanco", "blanco": "Blanco",
    "azul": "Azul", "navy": "Azul", "azul marino": "Azul", "celeste": "Celeste",
    "beige": "Beige", "beige claro": "Beige", "crema": "Beige", "arena": "Beige",
    "gris": "Gris", "gris claro": "Gris", "plomo": "Gris", "plomo claro": "Gris",
}
PHOTO_ATTACHMENTS = {
    "Negro": "negra.png", "Blanco": "blanca.png", "Azul": "navy.png",
    "Celeste": "celeste.png", "Beige": "crema.png",
}


def clean(value):
    value = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    return "".join(ch for ch in value if not unicodedata.combining(ch))


def contains_retired_product(value):
    value = clean(value).replace("_", " ").replace("-", " ")
    return bool(re.search(r"\bjeans?\b|\bcamisa\s+(?:de\s+)?lino\s+brasil(?:ero|era)\b", value))


def named_products(text):
    value = clean(text).replace("_", " ").replace("-", " ")
    return {key for key, pattern in PRODUCT_PATTERNS.items() if re.search(pattern, value)}


def color_aliases(product):
    aliases = dict(COLOR_ALIASES)
    if product == "polo":
        aliases = {alias: color for alias, color in aliases.items() if color not in {"Gris", "Celeste"}}
        aliases.update({alias: "Azul marino" for alias in ("azul", "azul marino", "navy", "marino")})
    if product == "shorts":
        aliases.update({"crema": "Crema", "ocre": "Ocre", "verde": "Verde claro",
                        "verde claro": "Verde claro", "verde clara": "Verde claro"})
    if product == "pantalon":
        aliases.update({alias: "Azul marino" for alias in ("azul", "azul marino", "navy", "marino")})
        aliases.update({"bordo": "Bordó", "bordeaux": "Bordó", "borgona": "Bordó",
                        "verde": "Verde claro", "verde claro": "Verde claro"})
    return aliases


def normalize_color(value, product):
    return color_aliases(product).get(clean(value))


def color_identifier(color, product):
    # Preserve the existing photo binding and variant IDs for the same navy Polo.
    return "Azul" if product == "polo" and color == "Azul marino" else color


def product_key(text):
    value = clean(text).replace("_", " ").replace("-", " ")
    if contains_retired_product(value):
        return None
    matches = named_products(value)
    return next(iter(matches)) if len(matches) == 1 else None


def needs_product_choice(text):
    value = clean(text)
    return (not value or value in {"general", "fosters", "camisa", "camisas"}
            or len(named_products(value)) > 1)


def general_reply():
    return {
        "next_action": "ask_product", "campaign_key": "general", "product_id": None,
        "status": "active", "available_products": list(PRODUCTS),
        "missing_fields": ["product"], "should_handoff": False,
        "send_product_photos": False, "photo_attachments": [], "photo_count": 0,
        "suggested_reply": "Hola querido, tenemos Henley de lino, Polo de algodón texturizado, shorts y pantalones largos. ¿Cuál buscás?",
    }


def unavailable_product():
    return {
        "found": False, "reason": "product_not_offered", "available_products": list(PRODUCTS),
        "next_action": "answer_product_unavailable", "should_handoff": False,
        "send_product_photos": False, "should_offer": False,
        "message": "Tenemos Henley, Polo, shorts y pantalones largos. ¿Cuál buscás?",
        "message_hint": "Tenemos Henley, Polo, shorts y pantalones largos. ¿Cuál buscás?",
    }


def media_plan(color=None, product="henley"):
    key = product_key(product)
    if key is None:
        return general_reply() if needs_product_choice(product) else unavailable_product()
    selected = normalize_color(color, key) if color else None
    if color and selected not in PRODUCTS[key]["colors"]:
        return {"send_product_photos": False, "photo_attachments": [], "photo_count": 0}
    colors = [selected] if selected else PRODUCTS[key]["colors"]
    return {
        "send_product_photos": True, "product": key, "color": selected,
        "photo_attachments": [{"color": c, "filename": PHOTO_ATTACHMENTS[c],
                               "attachment_key": "henley_" + clean(c)} if key == "henley" else
                              {"color": c, "filename": None,
                               "attachment_key": key + "_" + clean(color_identifier(c, key)).replace(" ", "_"),
                               "binding_required": True} for c in colors],
        "media_bindings_required": key != "henley",
        "photo_count": len(colors), "media_delivery": "botcake_flow_required", "media_sent": False,
        "message_hint": "Ejecutar el envío de los adjuntos originales indicados en Botcake; no limitarse a nombrar los colores. No afirmar envío hasta que la acción finalice.",
    }


def card(key):
    p = PRODUCTS[key].copy()
    p["colors"] = list(p["colors"])
    p["sizes"] = list(p["sizes"])
    p["image_urls"] = dict(p["image_urls"])
    if "measurements_cm" in p:
        p["measurements_cm"] = {s: dict(v) for s, v in p["measurements_cm"].items()}
    p["photo_attachments"] = media_plan(product=key)["photo_attachments"]
    return p


def reply(key="henley"):
    opening = opening_copy(key)
    return opening["intro"] + " " + opening["question"]


def opening_copy(key, color_known=False, size_known=False):
    price = PRODUCTS[key]["price_bs"]
    label = "Henley de lino" if key == "henley" else "Polo de algodón texturizado"
    count = "cinco" if key == "henley" else "cuatro"
    intro = (f"Hola querido, ¿cómo estás? Estas son las {label} de Fosters, a {price} Bs. "
             f"Tenemos M, L y XL, en {count} colores.")
    if key == "shorts":
        intro = ("Hola querido, estos son los Shorts de lino y algodón. "
                 "Tenemos en 7 colores en S M L XL, y cuestan 250bs cada uno.")
    if key == "pantalon":
        intro = ("Hola querido, estos son los pantalones largos de lino y algodón. "
                 "Tenemos en seis colores, M, L y XL, a 300 Bs cada uno.")
    question = ("¿Qué talle buscás?" if color_known else "¿Qué color buscás?" if size_known
                else "¿Qué talle y color buscás?")
    if key == "shorts" and not color_known and not size_known:
        question = "Que talla y colores buscas?"
    return {"intro": intro, "question": question}


@router.get("/fosters/products")
def products():
    return {"primary_product": None, "products": [card(key) for key in PRODUCTS],
            "stock_is_verified": False, "stock_check_required": False,
            "fulfillment_model": "dropshipping", "sales_channel": "whatsapp", "web_orders_enabled": False}


@router.get("/fosters/product")
def product(product: Optional[str] = None, color: Optional[str] = None):
    key = product_key(product)
    if key is None:
        if needs_product_choice(product):
            return {"found": False, "reason": "product_required", **general_reply()}
        return unavailable_product()
    p = card(key)
    if color:
        selected = normalize_color(color, key)
        if selected not in p["colors"]:
            return {"found": False, "reason": "color_not_offered", "product_id": key,
                    "available_colors": p["colors"], "send_product_photos": False,
                    "message": "Ese color no viene en este modelo. ¿Qué color buscás?",
                    "must_end_with_question": True, "next_question": "¿Qué color buscás?"}
        p["selected_color"] = selected
    return {"found": True, "product": p, "suggested_reply": reply(key),
            "must_end_with_question": True,
            "next_question": "¿Qué talle buscás?" if color else "¿Qué talle y color buscás?",
            "follow_up_rule": "Terminar con la pregunta del próximo dato faltante del historial; si ya conoce talle y color, avanzar a envío, sin repetirlos. Si entrega completa, derivar sin pregunta."}


@router.get("/fosters/campaign-reply")
def campaign_reply(product: Optional[str] = None):
    key = product_key(product)
    if key is None:
        if needs_product_choice(product):
            return general_reply()
        return {**unavailable_product(), "status": "inactive"}
    return product_opening(key)


def product_opening(key, color_known=False, size_known=False):
    plan = media_plan(product=key)
    copy = opening_copy(key, color_known, size_known)
    # Pants use their supplied chart; shorts have no verified chart image yet.
    chart_key = "pantalon_size_chart" if key == "pantalon" else "fosters_size_chart"
    chart = {"attachment_key": chart_key, "binding_required": True} if key != "shorts" else None
    steps = [{"type": "text", "text": copy["intro"]},
             {"type": "product_photos", "attachments": plan["photo_attachments"]}]
    if chart:
        steps.append({"type": "size_chart", **chart})
    steps.append({"type": "text", "text": copy["question"]})
    return {
        **plan, "campaign_key": key, "product_id": key, "status": "active",
        "suggested_reply": copy["intro"] + " " + copy["question"],
        "opening_intro": copy["intro"], "opening_question": copy["question"],
        "opening_required": True, "text_only_allowed": False,
        "opening_complete_requires_media": True,
        "response_style": "complete_product_opening", "max_response_words": None,
        "required_media_count": plan["photo_count"] + int(chart is not None),
        "delivery_steps": steps,
        "media_configuration_status": "not_observed_by_backend",
        "send_size_chart": chart is not None,
        "size_chart": chart,
        "note": "Ejecutar delivery_steps completos. Texto solo no completa la apertura. Vincular fotos reales en Botcake; no usar tabla de camisas para shorts.",
    }
