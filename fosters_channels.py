"""Fosters channel policy. Legacy web tooling is retained, but inactive."""
import re


def is_web_order(message=None, web_order=False):
    if web_order:
        return True
    text = message or ""
    # A domain/platform mention can be a question, not an existing order.
    return bool(re.search(r"hola\s+fosters[,!\s]*quiero\s+hacer\s+este\s+pedido", text, re.IGNORECASE)
                or re.search(r"\bpedido\s*(?:web\s*)?(?:n[°º]\.?\s*|#)\s*\d+\b", text, re.IGNORECASE))


def disabled_web_order():
    return {
        "next_action": "handoff", "reason": "web_orders_disabled",
        "sales_channel": "whatsapp", "web_orders_enabled": False,
        "should_handoff": True, "priority": "critical", "missing_fields": [],
        "send_product_photos": False, "order_created": False,
        "message_hint": "Los pedidos web están desactivados. Derivar para revisión humana sin crear, modificar, cobrar ni cancelar pedidos web.",
    }
