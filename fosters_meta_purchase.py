"""One-order Meta canary for consented Shopify -> WhatsApp sales.

No live sends by default. Never treat a Shopify draft, WhatsApp tag, or
the receipt of a Meta event as ad attribution. An uncertain transport
response is frozen for review, not automatically replayed.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.request
from typing import Literal
from urllib.error import HTTPError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from fosters_web_whatsapp_attribution import NO_STORE, path, store, secrets

router = APIRouter(prefix="/fosters/attribution")
REF = r"^FST-[0-9A-F]{32}$"
SALE = r"^V-STUDIO-[0-9a-f]{32}$"
MAX_AGE = 7 * 86400
SHORT_LANDING = "/products/short-fosters"

class Purchase(BaseModel):
    sale_id: str = Field(pattern=SALE)
    ref: str = Field(pattern=REF)
    amount_centavos: int = Field(gt=0, le=100_000_000, strict=True)
    paid_at: int = Field(gt=0, strict=True)
    paid_source: Literal["studio_verified_payment"]
    prior_event_review: Literal["no_other_emitter"]
    product_scope: Literal["shorts_only"]
    delivery_mode: Literal["test","live"]

class Eligibility(BaseModel):
    ref: str = Field(pattern=REF)

def authorized(request):
    key = os.getenv("FOSTERS_META_STUDIO_KEY", "")
    if len(key) < 32 or not secrets.compare_digest(
        request.headers.get("authorization", "").encode(), ("Bearer " + key).encode()
    ):
        raise HTTPException(401)

def config(env, sale_id):
    mode = env.get("FOSTERS_META_PURCHASE_MODE", "")
    if mode not in ("test", "live") or sale_id != env.get("FOSTERS_META_CANARY_SALE_ID"):
        return None
    live_dataset = env.get("FOSTERS_META_DATASET_ID", "")
    dataset = env.get("FOSTERS_META_TEST_DATASET_ID", "") if mode == "test" else live_dataset
    if mode == "test" and (not live_dataset or dataset == live_dataset):
        return None
    version = env.get("FOSTERS_META_GRAPH_VERSION") or env.get("META_GRAPH_API_VERSION", "")
    token = env.get("FOSTERS_META_CAPI_TOKEN") or env.get("FOSTERS_ATTRIBUTION_META_TOKEN", "")
    test_code = env.get("FOSTERS_META_TEST_EVENT_CODE", "")
    if (not re.fullmatch(r"[0-9]{5,30}", dataset) or not re.fullmatch(r"v[0-9]{2}\.0", version)
            or not token or not test_code and mode == "test"):
        return None
    return mode, dataset, version, token, test_code

def create_journal(db):
    db.execute("""CREATE TABLE IF NOT EXISTS attribution_purchase_journal (
       mode TEXT NOT NULL, sale_id TEXT NOT NULL, ref TEXT NOT NULL,
       event_id TEXT NOT NULL, dataset TEXT NOT NULL, amount INTEGER NOT NULL,
       paid_at INTEGER NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL,
       PRIMARY KEY(mode, sale_id), UNIQUE(mode, ref), UNIQUE(mode, event_id)
    )""")
    db.commit()

def candidate(db, ref, paid_at=None, now=None):
    row = db.execute("SELECT fbc,landing,clicked,captured FROM attribution_ref WHERE ref=?", (ref,)).fetchone()
    if row is None:
        return "missing_click", None
    fbc, landing, clicked, captured = row
    if landing.rstrip("/") != SHORT_LANDING:
        return "outside_shorts_pilot", None
    if not re.fullmatch(r"fb\.1\.[0-9]{13}\.[A-Za-z0-9_-]{8,512}", fbc) or ".fixture_" in fbc.lower():
        return "invalid_click", None
    if now is not None and (clicked < now - MAX_AGE or clicked > now or captured > now):
        return "outside_window", None
    if paid_at is not None and (paid_at < max(clicked, captured) or paid_at > now or paid_at < now - MAX_AGE):
        return "invalid_payment_time", None
    if db.execute("SELECT 1 FROM attribution_order WHERE ref=? AND meta_event IS NOT NULL", (ref,)).fetchone():
        return "already_reported", None
    return "click_verified", fbc

class BlockRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None

def call_meta(url, token, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(BlockRedirect()).open(req, timeout=8) as response:
            data = json.loads(response.read(16384))
            return response.status == 200 and type(data.get("events_received")) is int and data["events_received"] == 1
    except (HTTPError, OSError, ValueError, TypeError, AttributeError):
        return False

def run_purchase(db, sale, sales_config, now, send=call_meta):
    if not sales_config:
        return {"status": "disabled_or_not_canary", "meta_sent": False}
    mode, dataset, version, token, test_code = sales_config
    if sale.delivery_mode != mode:
        return {"status": "mode_mismatch", "meta_sent": False}
    create_journal(db)
    try:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("""SELECT sale_id,ref,dataset,amount,paid_at,status
            FROM attribution_purchase_journal WHERE mode=? AND (sale_id=? OR ref=?)""", (mode, sale.sale_id,sale.ref)).fetchall()
        if prior:
            same = len(prior) == 1 and prior[0][:5] == (sale.sale_id,sale.ref,dataset,sale.amount_centavos,sale.paid_at)
            status = prior[0][5] if same else "conflict"
            return {"status": status if status != "claimed" else "needs_review", "meta_sent": status=="accepted", "mode":mode}
        status, fbc = candidate(db, sale.ref, sale.paid_at, now)
        if not fbc:
            return {"status": status, "meta_sent": False}
        journal_match = db.execute("SELECT order_id,amount,paid_at,source FROM attribution_order WHERE ref=?", (sale.ref,)).fetchone()
        if journal_match and journal_match != ("control:"+sale.sale_id,sale.amount_centavos,sale.paid_at,"verified_payment_ledger"):
            return {"status":"conflict","meta_sent":False}
        event_id = "fst_purchase_" + hashlib.sha256(sale.sale_id.encode()).hexdigest()
        db.execute("INSERT INTO attribution_purchase_journal VALUES (?,?,?,?,?,?,?,?,?)",
                   (mode,sale.sale_id,sale.ref,event_id,dataset,sale.amount_centavos,sale.paid_at,"claimed",now))
        db.commit()
    finally:
        if db.in_transaction:
            db.rollback()
    payload = {"data":[{"event_name":"Purchase","event_id":event_id,"event_time":sale.paid_at,
               "action_source":"chat","user_data":{"fbc":fbc},
               "custom_data":{"currency":"BOB","value":sale.amount_centavos / 100}}]}
    if mode == "test":
        payload["test_event_code"] = test_code
    try:
        ok = send(f"https://graph.facebook.com/{version}/{dataset}/events",token,payload) is True
    except Exception:
        ok = False
    result = "accepted" if ok else "needs_review"
    db.execute("UPDATE attribution_purchase_journal SET status=? WHERE mode=? AND sale_id=?",(result,mode,sale.sale_id))
    db.commit()
    return {"status": result, "meta_sent": ok, "mode":mode, "ad_attribution_confirmed":False}

@router.post("/eligibility", include_in_schema=False)
def eligibility(payload: Eligibility, request: Request, response: Response):
    authorized(request)
    response.headers.update(NO_STORE)
    try:
        with store(path()) as db:
            status, _ = candidate(db, payload.ref, now=int(time.time()))
            ad = db.execute("SELECT ad FROM attribution_ref WHERE ref=?", (payload.ref,)).fetchone() if status == "click_verified" else None
    except sqlite3.Error:
        raise HTTPException(503,"attribution_unavailable") from None
    return {"status":status,"meta_sent":False,**({"ad_candidate":ad[0]} if ad and ad[0] and re.fullmatch(r"[0-9]{5,30}", ad[0]) else {})}

@router.post("/purchase", include_in_schema=False)
def purchase(payload: Purchase, request: Request, response: Response):
    authorized(request)
    response.headers.update(NO_STORE)
    options = config(os.environ,payload.sale_id)
    if not options:
        return {"status":"disabled_or_not_canary","meta_sent":False}
    try:
        with store(path()) as db:
            return run_purchase(db,payload,options,int(time.time()))
    except sqlite3.Error:
        raise HTTPException(503,"attribution_unavailable") from None
