"""Fail-closed pilot: capture one consented reference and reconcile a verified payment.
No Meta calls, no orders or stock writes. The integration must supply an authoritative,
per-order payment ID; a WhatsApp label or summary alone never calls reconcile.
"""
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/fosters/attribution")
REFERENCE = re.compile(r"\bFST-[A-F0-9]{32}\b", re.I | re.ASCII)
CLICK = re.compile(r"[A-Za-z0-9_-]{8,512}")
AD = re.compile(r"[0-9]{5,30}")
WINDOW = 7 * 86400
MAX_CAPTURES_PER_MINUTE = 120
MAX_CAPTURES_PER_DAY = 3000
FIELDS = {"ref", "fbclid", "ad_id", "clicked_at_ms", "landing_path"}
NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


class ConfirmedOrder(BaseModel):
    order_id: str = Field(min_length=6, max_length=100, pattern=r"^[A-Za-z0-9:_-]+$")
    message: str = Field(max_length=3000)
    amount_centavos: int = Field(gt=0, le=100000000)
    paid_at: int = Field(gt=0)
    source: str = Field(pattern=r"^(verified_payment_ledger|shopify_orders_paid)$")
    # Unknown overlap is not proof that this can be sent. Neither branch sends to Meta.
    existing_meta_event_id: str | None = Field(default=None, min_length=1, max_length=150)


@contextmanager
def store(path):
    db = sqlite3.connect(path, timeout=5)
    try:
        with db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS attribution_ref(
              ref TEXT PRIMARY KEY, fbc TEXT NOT NULL, ad TEXT, landing TEXT NOT NULL,
              clicked INTEGER NOT NULL, captured INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS attribution_ref_captured ON attribution_ref(captured);
            CREATE INDEX IF NOT EXISTS attribution_ref_clicked ON attribution_ref(clicked);
            CREATE TABLE IF NOT EXISTS attribution_order(
              order_id TEXT PRIMARY KEY, ref TEXT NOT NULL UNIQUE, amount INTEGER NOT NULL,
              paid_at INTEGER NOT NULL, source TEXT NOT NULL, meta_event TEXT
            );
            """)
            yield db
    finally:
        db.close()


def path():
    value = os.getenv("FOSTERS_ATTRIBUTION_DB", "")
    if os.getenv("FOSTERS_ATTRIBUTION_PILOT") != "1" or not os.path.isabs(value):
        raise HTTPException(404)
    return value


def parse_click(body, now):
    try:
        form = parse_qs(body.decode("ascii"), keep_blank_values=True, strict_parsing=True, max_num_fields=5)
        if set(form) != FIELDS or any(len(v) != 1 for v in form.values()):
            raise ValueError
        ref, raw, ad, ms, landing = (form[k][0] for k in ("ref", "fbclid", "ad_id", "clicked_at_ms", "landing_path"))
        if not REFERENCE.fullmatch(ref) or not CLICK.fullmatch(raw) or (ad and not AD.fullmatch(ad)):
            raise ValueError
        if not re.fullmatch("[0-9]{13}", ms) or not re.fullmatch(r"/[a-zA-Z0-9_/%.-]{0,255}", landing) or "//" in landing:
            raise ValueError
        clicked = int(ms) // 1000
        if not now - WINDOW <= clicked <= now + 60:
            raise ValueError
    except (ValueError, UnicodeError, KeyError):
        raise HTTPException(422, "invalid_reference") from None
    return ref.upper(), f"fb.1.{ms}.{raw}", ad or None, landing, clicked, now


@router.post("/capture", include_in_schema=False, status_code=204)
async def capture(request: Request):
    target = path()
    allowed = os.getenv("FOSTERS_ATTRIBUTION_ORIGIN", "")
    if not allowed.startswith("https://") or request.headers.get("origin") != allowed:
        raise HTTPException(403)
    if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 2048:
            raise HTTPException(413)
        raw.extend(chunk)
    now = int(time.time())
    click = parse_click(raw, now)
    try:
        with store(target) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT fbc, ad, landing, clicked FROM attribution_ref WHERE ref=?", (click[0],)
            ).fetchone()
            if existing is not None and existing != click[1:5]:
                raise HTTPException(409, "reference_conflict")
            if existing is None:
                for seconds, limit in ((60, MAX_CAPTURES_PER_MINUTE), (86400, MAX_CAPTURES_PER_DAY)):
                    if db.execute("SELECT count(*) FROM attribution_ref WHERE captured >= ?",
                                  (now - seconds,)).fetchone()[0] >= limit:
                        raise HTTPException(429, "capture_limit")
                db.execute("DELETE FROM attribution_ref WHERE clicked < ?", (now - WINDOW,))
                db.execute("INSERT INTO attribution_ref VALUES (?, ?, ?, ?, ?, ?)", click)
    except sqlite3.Error:
        raise HTTPException(503, "capture_unavailable") from None
    # A browser can read the acknowledgement only for the configured storefront.
    # This runs after SQLite commits; failures never return an acknowledgement.
    return Response(status_code=204, headers={**NO_STORE, "Access-Control-Allow-Origin": allowed,
                                               "Vary": "Origin"})


def reconcile(db, order, now):
    refs = {candidate.upper() for candidate in REFERENCE.findall(order.message)}
    if len(refs) != 1:
        return {"status": "ambiguous_reference" if refs else "missing_reference", "meta_sent": False}
    ref = refs.pop()
    db.execute("BEGIN IMMEDIATE")
    existing = db.execute("SELECT ref, amount, paid_at, source, meta_event FROM attribution_order WHERE order_id=?",
                          (order.order_id,)).fetchone()
    data = (ref, order.amount_centavos, order.paid_at, order.source, order.existing_meta_event_id)
    if existing:
        return {"status": "already_reconciled" if existing == data else "order_conflict", "meta_sent": False}
    click = db.execute("SELECT clicked, captured, ad FROM attribution_ref WHERE ref=?", (ref,)).fetchone()
    if not click:
        return {"status": "unknown_reference", "meta_sent": False}
    clicked, captured, ad = click
    if order.paid_at < max(captured - 60, clicked) or not now - WINDOW <= clicked <= now + 60 or order.paid_at > now + 60:
        return {"status": "outside_window", "meta_sent": False}
    if db.execute("SELECT 1 FROM attribution_order WHERE ref=?", (ref,)).fetchone():
        return {"status": "reference_already_used", "meta_sent": False}
    db.execute("INSERT INTO attribution_order VALUES (?, ?, ?, ?, ?, ?)", (order.order_id, *data))
    return {"status": "linked", "meta_sent": False, "ad_candidate": ad,
            "already_reported": bool(order.existing_meta_event_id), "currency": "BOB"}


@router.post("/reconcile", include_in_schema=False)
def confirm(order: ConfirmedOrder, request: Request, response: Response):
    target = path()
    key = os.getenv("FOSTERS_ATTRIBUTION_INTERNAL_TOKEN", "")
    header = request.headers.get("authorization", "")
    if len(key) < 32 or not secrets.compare_digest(header.encode(), ("Bearer " + key).encode()):
        raise HTTPException(401)
    response.headers.update(NO_STORE)
    with store(target) as db:
        return reconcile(db, order, int(time.time()))
