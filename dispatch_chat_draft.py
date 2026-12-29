"""Propose (never approve) a shipment from one tagged WhatsApp conversation."""
import hashlib
import re
from datetime import timedelta
from dispatch_pancake_source import CONVERSATION, _date, _object
from dispatch_summary import COLOR, fold, summarize_window
from dispatch_extraction import CANCEL, extract_dispatch, latest_customer_delivery, latest_staff_summary, whatsapp_profile_phone

OPEN = re.compile(
    r"^\s*(?:hola[,! ]+)?(?:quiero|dame|mandame|mandáme|llevo|quisiera|me llevo)"
    r"\s+(?:\d{1,2}|un|una|dos|tres|cuatro)\s+(?:henleys?|polos?|shorts?|bermudas?)\b",
    re.IGNORECASE,
)
EXPLICIT_VARIANT = re.compile(
    r"^(?:1\s+)?(?:henley|polo|short|bermuda)\s+("
    + COLOR.pattern + r")\s+(?:(?:en\s+)?(?:talle|talla)\s+|en\s+)(?:xxl|xl|xs|s|m|l)[.!]?$"
)
CONTEXT_START = re.compile(r"(?:talle|talla).{0,25}color|color.{0,25}(?:talle|talla)", re.IGNORECASE)
CHOOSE = re.compile(r"^\s*(?:quiero|llevo|dame|mandame)\s+(?:la |el )?\w+\s+en\s+[smlx]{1,3}\b", re.IGNORECASE)
EMPTY = {k: "" for k in ("nombre", "ci", "departamento", "sucursal", "telefono", "pedido")}


def prepare_draft(page, cid, added_at, response, *, previous_dispatch=None, allow_older_recap=False):
    """Provider message order is checked; timestamps bound the candidate.

    If no usable start can be found, retain only a blank review card anchored
    to this confirmed tag change. Staff must inspect the chat before printing.
    """
    if not CONVERSATION.fullmatch(cid) or added_at.tzinfo is None:
        raise ValueError("Invalid shipment candidate")
    if previous_dispatch is not None and (previous_dispatch.tzinfo is None or previous_dispatch >= added_at):
        raise ValueError("Invalid previous dispatch")
    since = max(added_at - timedelta(hours=24), previous_dispatch or added_at - timedelta(hours=24))
    digest = lambda x: hashlib.sha256(x.encode()).hexdigest()[:32]
    def result(anchor, fields):
        identity = digest(f"{page}|{cid}|{anchor}")
        return dict(id=f"pancake:{page}:chat-{identity}", aliases=[], status="review", fields=fields)
    fallback = lambda: result(added_at.isoformat(), dict(EMPTY))
    payload = _object(response)
    if payload.get("success") is not True or payload.get("conversation_id") != cid:
        return fallback()
    customer = _object(payload.get("conv_from")).get("id")
    if not isinstance(customer, str) or not customer:
        return fallback()
    messages = payload.get("messages")
    if not isinstance(messages, list) or len(messages) > 200:
        return fallback()
    rows = []
    archived = []
    archived_since = added_at - timedelta(days=7) if allow_older_recap and previous_dispatch is None else since
    for item in messages:
        row = _object(item)
        if row.get("conversation_id") != cid or row.get("page_id") != page or row.get("type") != "INBOX":
            return fallback()
        when = _date(row.get("inserted_at"))
        if not archived_since < when <= added_at or row.get("is_removed") or row.get("is_hidden"):
            continue
        sender = _object(row.get("from"))
        sender_id = sender.get("id")
        # Some WhatsApp outbounds identify only the connected business page.
        from_page = isinstance(sender_id,str) and sender_id in (page,page.removeprefix("waba_"))
        staff = bool(from_page or sender.get("uid") or sender.get("admin_id"))
        bot = sender.get("ai_generated") is True or sender.get("is_automated") is True
        role = "customer" if sender_id == customer else "bot" if bot else "staff" if staff else None
        value = row.get("original_message")
        msgid = row.get("id")
        if not role or not isinstance(value, str) or not isinstance(msgid, str) or not msgid:
            continue
        (rows if when > since else archived).append((when, msgid, role, value.strip()))
    if not rows and archived:
        # Newly tagged old chats get a draft even when the recap is stale.
        # Prefill only a verified staff recap or the customer's explicit shipping block.
        directions = {1 if b[0] > a[0] else -1 for a,b in zip(archived, archived[1:]) if a[0] != b[0]}
        if len(directions) > 1 or (not directions and len(archived) > 1):
            return fallback()
        if directions == {-1}:
            archived.reverse()
        # Bound the old recap and any corrections to the final conversation day.
        horizon = archived[-1][0] - timedelta(hours=24)
        scoped = [r for r in archived if horizon < r[0]]
        if any(role == 'customer' and (CANCEL.search(fold(value)) or re.search(r'\bcancelo\b', fold(value)))
               for _,_,role,value in scoped):
            return fallback()
        recap = latest_staff_summary(scoped)
        delivery = latest_customer_delivery(scoped)
        earlier_delivery = False
        if not recap and not delivery:
            # Logistics or price questions on a later day aren't a new order.
            # Recover only a strong customer shipping block from the retained
            # page. A later change, cancellation or new order still blocks it.
            delivery = latest_customer_delivery(archived, reject_new_order=True)
            earlier_delivery = bool(delivery)
        if not (recap or delivery):
            return fallback()
        if any(recap.get(k) and delivery.get(k) and fold(recap[k]) != fold(delivery[k])
               for k in ('nombre','departamento')):
            return fallback()
        fields = dict(EMPTY, **delivery)
        fields.update(recap)
        # A shipping block does not imply which clothes were selected.
        # Reuse the normal, bounded evidence check for any separate item.
        if delivery and not earlier_delivery and not fields["pedido"]:
            fields["pedido"] = extract_dispatch(scoped).get("pedido", "")
        if not fields["telefono"]:
            fields["telefono"] = whatsapp_profile_phone(page,payload) or ""
        return result(added_at.isoformat(),fields)
    if not rows:
        return fallback()
    directions = {1 if b[0] > a[0] else -1 for a,b in zip(rows, rows[1:]) if a[0] != b[0]}
    if len(directions) > 1 or (not directions and len(rows) > 1):
        return fallback()
    if directions == {-1}:
        rows.reverse()
    recap = latest_staff_summary(rows)
    profile_phone = whatsapp_profile_phone(page,payload)
    if recap:
        # Conversation data fills gaps; the last verified staff recap wins.
        fields = dict(EMPTY, **extract_dispatch(rows))
        fields.update(recap)
        if not fields["telefono"] and profile_phone: fields["telefono"]=profile_phone
        return result(added_at.isoformat(),fields)
    def with_phone(fields):
        if profile_phone and any(fields.values()) and not fields["telefono"]:
            fields["telefono"]=profile_phone
        return fields
    starts = []
    for i, (_, _, role, value) in enumerate(rows):
        if role != "customer" or "?" in value:
            continue
        if OPEN.match(value) and not (i and rows[i-1][2] == "customer" and OPEN.match(rows[i-1][3])):
            starts.append((i,i))
        elif EXPLICIT_VARIANT.fullmatch(fold(value)):
            starts.append((i,i))
        elif CHOOSE.match(value) and i and rows[i-1][2] != "customer" and CONTEXT_START.search(rows[i-1][3]):
            starts.append((i-1,i))
    if any(CANCEL.search(fold(value)) for _,_,role,value in rows if role=="customer"):
        return fallback()
    if len(starts) > 1:
        # Explicit checkout blocks can independently establish a single order.
        suggested=extract_dispatch(rows)
        if not (suggested.get("pedido") and suggested.get("nombre") and suggested.get("departamento")):
            return fallback()
        return result(added_at.isoformat(), with_phone(dict(EMPTY, **suggested)))
    if len(starts) == 1:
        first,anchor=starts[0]
        scoped=rows[first:]
        window=[dict(role=role,text=value) for _,_,role,value in scoped]
        projection=summarize_window(window,verified_window=True)
        suggested=extract_dispatch(scoped)
        # An explicit checkout or confirmed multi-line order is preferred.
        return result(rows[anchor][1],with_phone(dict(projection["fields"], **suggested)))
    suggested = extract_dispatch(rows)
    return result(added_at.isoformat(), with_phone(dict(EMPTY, **suggested)))
