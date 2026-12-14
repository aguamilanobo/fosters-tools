"""Read one nominated test conversation. Never scans an inbox or writes an order."""
from datetime import datetime, timedelta, timezone
import hmac
import os
import re
from threading import Lock
from time import monotonic, sleep

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from dispatch_pancake_source import CONVERSATION, PAGE, PancakeInbox, SourceUnavailable, _date

router = APIRouter(prefix="/fosters/sales-review")
ORDER = re.compile(r"^Pedido ID:\s*VR-[A-F0-9]{12}$", re.I)
PAID = re.compile(r"^Pago:\s*confirmado$", re.I)
SAFE = re.compile(r"^(?:VENTA FOSTERS$|Pedido ID:|Departamento:|Ciudad:|Pedido:$|Total:|Pago:|Ref:|[-•]\s+)", re.I)
KEY = re.compile(r"[A-Za-z0-9_-]{32,128}\Z")
_WINDOW = timedelta(minutes=25)
_MX = Lock()
_CACHE = {}


def obj(x):
    return x if isinstance(x, dict) else {}


def parse_message(row, customer, page, cid, cutoff, now):
    if (row.get("page_id") != page or row.get("conversation_id") != cid
            or row.get("type") != "INBOX" or row.get("is_removed") or row.get("is_hidden")):
        return None
    sender = obj(row.get("from"))
    identity = sender.get("id")
    if (not identity or identity == customer or sender.get("page_customer_id")
            or sender.get("ai_generated") or sender.get("is_automated")
            or not (identity in (page, page.removeprefix("waba_")) or sender.get("uid") or sender.get("admin_id"))):
        return None
    text = row.get("original_message")
    if not isinstance(text, str) or len(text) > 4500:
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or lines[0].upper() != "VENTA FOSTERS":
        return None
    if sum(line.lower().startswith("pedido id:") for line in lines) != 1:
        return None
    ids = [line.split(":", 1)[1].strip().upper() for line in lines if ORDER.fullmatch(line)]
    pay = [line for line in lines if line.lower().startswith("pago:")]
    if len(ids) != 1 or len(pay) != 1 or not PAID.fullmatch(pay[0]):
        return None
    when = _date(row.get("inserted_at"))
    if not cutoff <= when <= now + timedelta(seconds=30):
        return None
    cleaned = [line for line in lines if SAFE.match(line)]
    # Drop identifying shipping/contact lines. Never return a transcript or profile.
    if any(re.search(r"(?i)https?://|@.{2,}|\b(?:\+591|[67]\d{7})\b", line) for line in cleaned):
        return None
    return ids[0], when, "\n".join(cleaned)


def candidates(response, page, cid, cutoff, now):
    rows = response.get("messages")
    customer = obj(response.get("conv_from")).get("id")
    if (response.get("success") is not True or response.get("conversation_id") != cid
            or not isinstance(customer, str) or not customer or not isinstance(rows, list) or len(rows) > 32):
        raise SourceUnavailable("Unexpected sales message response")
    return [v for row in map(obj, rows) if (v := parse_message(row, customer, page, cid, cutoff, now))]


def scan(inbox, page, cutoff, now, pilot_cid=None, throttle=sleep):
    floor = max(cutoff, now - _WINDOW)
    if floor >= now:
        return {"items": [], "more": False, "conflicts": 0}
    if not pilot_cid or not CONVERSATION.fullmatch(pilot_cid):
        raise SourceUnavailable("An explicit pilot conversation is required")
    ids = [pilot_cid]
    found, conflicts = {}, set()
    for cid in ids[:8]:
        throttle(.24)  # Preserve margin below Pancake's per-page limit for dispatch.
        for order, when, recap in candidates(inbox.read_recent_messages(cid), page, cid, floor, now):
            old = found.setdefault(order, (when, recap))
            if old[1] != recap:
                conflicts.add(order)
    items = [dict(summary=found[o][1]) for o in sorted(found, key=lambda x: found[x][0]) if o not in conflicts]
    return {"items": items[:24], "more": len(items) > 24,
            "conflicts": len(conflicts)}


def _read(page, cutoff, token, pilot_cid):
    point = monotonic()
    with _MX:
        if _CACHE.get("scope") == (page, cutoff, pilot_cid) and point - _CACHE.get("at", 0) < 30:
            return _CACHE["body"]
        result = scan(PancakeInbox(page, token), page, cutoff, datetime.now(timezone.utc), pilot_cid)
        _CACHE.update(scope=(page, cutoff, pilot_cid), at=monotonic(), body=result)
        return result


@router.get("/recent")
async def recent(request: Request):
    mode = os.getenv("FOSTERS_SALES_REVIEW_SOURCE", "")
    key = os.getenv("FOSTERS_SALES_REVIEW_APP_KEY", "")
    token = os.getenv("PANCAKE_API_TOKEN", "")
    page = os.getenv("FOSTERS_DISPATCH_PRIME_PAGE", "")
    auth = request.headers.getlist("Authorization")
    if mode != "pilot" or not KEY.fullmatch(key) or not PAGE.fullmatch(page) or key == token:
        raise HTTPException(503, "Entrada automática deshabilitada")
    if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), ("Bearer " + key).encode()):
        raise HTTPException(401, "No autorizado")
    pilot_cid = os.getenv("FOSTERS_SALES_REVIEW_TEST_CHAT", "")
    if not CONVERSATION.fullmatch(pilot_cid):
        raise HTTPException(503, "Chat propio no configurado")
    try:
        start = _date(os.getenv("FOSTERS_SALES_REVIEW_START"))
        return await run_in_threadpool(_read, page, start, token, pilot_cid)
    except (ValueError, SourceUnavailable):
        raise HTTPException(503, "No se pudo verificar la entrada de Pancake") from None
