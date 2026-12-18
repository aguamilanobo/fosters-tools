"""Disabled-by-default Fosters closure-note pilot. No payment, messages, or assignment."""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import sqlite3
import time
import unicodedata
from urllib import parse, request

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from fosters_products import PRODUCTS, normalize_color

MAX_BODY = 12000
ID = r"^[A-Za-z0-9_.:-]{1,180}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Item(Strict):
    product: str = Field(max_length=32)
    size: str = Field(max_length=4)
    color: str = Field(max_length=35)
    quantity: int = Field(ge=1, le=50)


class Change(Strict):
    line_id: str = Field(pattern=ID)
    revision: int = Field(ge=1, le=10000)
    item: Item | None  # explicit null removal, not a missing edit
    explicit_source_id: str = Field(pattern=ID)


class Delivery(Strict):
    city: str = Field(min_length=2, max_length=50)
    mode: str
    evidence_source_id: str = Field(pattern=ID)
    full_name_confirmed: bool = False  # trusted producer, never model/client-authored
    location_confirmed: bool = False


class Evidence(Strict):
    page_id: str = Field(pattern=ID)
    conversation_id: str = Field(pattern=ID)
    page_customer_id: str = Field(pattern=ID)
    order_id: str = Field(pattern=ID)
    changes: list[Change] = Field(min_length=1, max_length=40)
    delivery: Delivery
    total_bs: int | None = Field(default=None, ge=1, le=100000)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PancakeNote:
    def __init__(self, page, token, opener=None):
        if not re.fullmatch(ID, page) or len(token) < 20:
            raise ValueError("invalid Pancake configuration")
        self.page = page
        self._token = token
        self._opener = opener or request.build_opener(NoRedirect())

    def __call__(self, customer, note):
        if not re.fullmatch(ID, customer) or customer in {".", ".."}:
            return False
        escaped_page = parse.quote(self.page, safe="")
        escaped_customer = parse.quote(customer, safe="")
        qs = parse.urlencode({"page_access_token": self._token})
        url = f"https://pages.fm/api/public_api/v1/pages/{escaped_page}/page_customers/{escaped_customer}/notes?{qs}"
        req = request.Request(
            url,
            data=json.dumps({"message": note}, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(req, timeout=5) as res:
                raw = res.read(4097)
                return res.status == 200 and len(raw) <= 4096 and json.loads(raw).get("success") is True
        except (OSError, ValueError, TypeError, AttributeError):
            return False  # ambiguous delivery; no retry, never surface credential-bearing URL


@dataclass(frozen=True)
class PilotConfig:
    enabled: bool = False
    page_id: str = ""
    signing_key: bytes = b""
    ledger_key: bytes = b""
    ledger_path: str = ""

    def ready(self):
        return (
            self.enabled and re.fullmatch(ID, self.page_id) is not None
            and self.page_id not in {".", ".."} and len(self.signing_key) >= 32
            and len(self.ledger_key) >= 32 and not hmac.compare_digest(self.ledger_key, self.signing_key)
            and self.ledger_path.startswith("/")
        )


def signed_body(key, timestamp, body):
    return hmac.new(key, b"fosters-close-note:v1\n" + str(timestamp).encode() + b"\n" + body, hashlib.sha256).hexdigest()


def _business_check(order):
    if order.page_customer_id in {".", ".."}:
        return "customer_reference", None
    city = order.delivery.city.strip()
    if not any(ch.isalpha() for ch in city) or not all(ch.isalpha() or ch in " .'-" for ch in city):
        return "destination", None
    normalized = unicodedata.normalize("NFKD", city.casefold())
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    scz = normalized in {"santa cruz", "santa cruz de la sierra", "scz"}
    if order.delivery.mode != ("local" if scz else "interior"):
        return "destination", None
    if scz and not order.delivery.location_confirmed:
        return "location", None
    if not scz and not order.delivery.full_name_confirmed:
        return "full_name", None
    # Replay explicit, monotonic revisions per stable line. Repetition does not add units.
    current = {}
    all_revisions = {}
    for change in order.changes:
        revision_key = (change.line_id, change.revision)
        if revision_key in all_revisions and all_revisions[revision_key] != change.item:
            return "conflicting_correction", None
        all_revisions[revision_key] = change.item
        previous = current.get(change.line_id)
        if previous is None or change.revision > previous.revision:
            current[change.line_id] = change
    items = {}
    for change in current.values():
        item = change.item
        if item is None:
            continue
        product = PRODUCTS.get(item.product)
        if not product or item.size not in product["sizes"]:
            return "variant", None
        color = normalize_color(item.color, item.product)
        if color not in product["colors"]:
            return "variant", None
        key = (item.product, color, item.size)
        items[key] = items.get(key, 0) + item.quantity
    if not items or sum(items.values()) > 50:
        return "items", None
    list_total = sum(PRODUCTS[product]["price_bs"] * qty for (product, _, _), qty in items.items())
    if order.total_bs is not None and order.total_bs > list_total:
        return "merchandise_total", None
    variants = "\n".join(
        f"{qty} × {PRODUCTS[product]['name']} | {color} | {size}"
        for (product, color, size), qty in sorted(items.items())
    )
    total = f"Bs {order.total_bs}" if order.total_bs is not None else "por confirmar"
    # The private note links to a verified customer record; it does not copy name, pin, or payment proof.
    note = f"Fosters · Pedido listo para coordinar\n{variants}\nDestino: {city}\nTotal prendas: {total}\nPago: verificar con el equipo."
    return None, note


class Ledger:
    def __init__(self, path):
        self.path = path

    def _db(self):
        db = sqlite3.connect(self.path, timeout=2, isolation_level=None)
        db.execute("CREATE TABLE IF NOT EXISTS close_note (k TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL)")
        return db

    def reserve(self, key, digest):
        db = self._db()
        try:
            inserted = db.execute("INSERT OR IGNORE INTO close_note VALUES (?, ?, 'pending')", (key, digest)).rowcount
            if inserted:
                return "new"
            old_digest, state = db.execute("SELECT digest, state FROM close_note WHERE k=?", (key,)).fetchone()
            return state if hmac.compare_digest(old_digest, digest) else "conflict"
        finally:
            db.close()

    def finish(self, key, state):
        db = self._db()
        try:
            db.execute("UPDATE close_note SET state=? WHERE k=? AND state='pending'", (state, key))
        finally:
            db.close()


def router_for(config: PilotConfig, writer=None, clock=time.time):
    router = APIRouter()
    ledger = Ledger(config.ledger_path)

    @router.post("/fosters/close-note-pilot", include_in_schema=False)
    async def close_note(req: Request):
        if not config.ready() or writer is None:
            raise HTTPException(404, "Not available")
        stamp = req.headers.get("x-fosters-timestamp", "")
        proof = req.headers.get("x-fosters-signature", "")
        if not re.fullmatch(r"[0-9]{10}", stamp) or not re.fullmatch(r"[a-f0-9]{64}", proof):
            raise HTTPException(401, "Invalid evidence")
        if abs(clock() - int(stamp)) > 90:
            raise HTTPException(401, "Expired evidence")
        body = bytearray()
        async for chunk in req.stream():
            if len(body) + len(chunk) > MAX_BODY:
                raise HTTPException(413, "Evidence too large")
            body.extend(chunk)
        if not hmac.compare_digest(signed_body(config.signing_key, int(stamp), body), proof):
            raise HTTPException(401, "Invalid evidence")
        try:
            order = Evidence.model_validate_json(body)
        except ValidationError:
            raise HTTPException(422, "Invalid evidence") from None
        if not hmac.compare_digest(order.page_id, config.page_id):
            raise HTTPException(403, "Wrong page")
        missing, note = _business_check(order)
        if missing:
            return {"state": "needs_review", "reason": missing, "handoff_ready": False}
        hashed_key = hmac.new(config.ledger_key, json.dumps(
            [order.page_id, order.conversation_id, order.order_id], separators=(",", ":")
        ).encode(), hashlib.sha256).hexdigest()
        digest = hmac.new(config.ledger_key, json.dumps(
            [order.page_customer_id, note], ensure_ascii=False, separators=(",", ":")
        ).encode(), hashlib.sha256).hexdigest()
        from starlette.concurrency import run_in_threadpool
        try:
            state = await run_in_threadpool(ledger.reserve, hashed_key, digest)
        except sqlite3.Error:
            raise HTTPException(503, "Ledger unavailable") from None
        if state != "new":
            return {"state": {"stored": "already_stored", "conflict": "changed_after_claim"}.get(state, "manual_check"),
                    "handoff_ready": False}
        try:
            written = await run_in_threadpool(writer, order.page_customer_id, note)
        except Exception:
            written = False
        try:
            await run_in_threadpool(ledger.finish, hashed_key, "stored" if written is True else "uncertain")
        except sqlite3.Error:
            return {"state": "manual_check", "handoff_ready": False}
        return ({"state": "stored", "handoff_ready": True} if written is True else
                {"state": "manual_check", "handoff_ready": False})

    return router
