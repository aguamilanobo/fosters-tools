"""Opt-in authenticated dispatch queue; never a raw provider webhook."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

router = APIRouter(prefix="/dispatch/pancake", include_in_schema=False)
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", re.ASCII)
CONV = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,191}", re.ASCII)
ALIAS = re.compile(r"shopify:[A-Za-z0-9][A-Za-z0-9_.-]{0,95}:[0-9]{1,24}", re.ASCII)
MAX_BODY = 8192
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
 account TEXT NOT NULL, page TEXT NOT NULL, event TEXT NOT NULL, digest TEXT NOT NULL,
 PRIMARY KEY(account,page,event)
);
CREATE TABLE IF NOT EXISTS snapshots (
 account TEXT NOT NULL, page TEXT NOT NULL, conversation TEXT NOT NULL,
 version INTEGER NOT NULL, tagged INTEGER NOT NULL, PRIMARY KEY(account,page,conversation)
);
CREATE TABLE IF NOT EXISTS queue (
 id TEXT PRIMARY KEY, account TEXT NOT NULL, page TEXT NOT NULL, projection TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pilot_drafts (
 scope TEXT PRIMARY KEY, id TEXT NOT NULL, account TEXT NOT NULL, page TEXT NOT NULL,
 projection TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS aliases (
 alias TEXT PRIMARY KEY, id TEXT NOT NULL REFERENCES queue(id)
);
"""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Details(Strict):
    nombre: str = Field(default="", max_length=100)
    ci: str = Field(default="", max_length=25)
    departamento: str = Field(default="", max_length=35)
    sucursal: str = Field(default="", max_length=125)
    telefono: str = Field(default="", max_length=25)
    pedido: str = Field(default="", max_length=250)


class Order(Strict):
    order_id: str = Field(min_length=1, max_length=96)
    aliases: list[str] = Field(default_factory=list, max_length=3)
    status: Literal["ready", "review"]
    fields: Details


class Event(Strict):
    account: str = Field(min_length=1, max_length=96)
    page: str = Field(min_length=1, max_length=96)
    request_id: str = Field(min_length=1, max_length=96)
    conversation_id: str = Field(min_length=1, max_length=192)
    version: int = Field(ge=0, le=2**63-1)
    tag_present: bool
    order: Order | None = None


def _settings():
    account = os.getenv("FOSTERS_DISPATCH_ACCOUNT", "")
    page = os.getenv("FOSTERS_DISPATCH_PAGE", "")
    ingest = os.getenv("FOSTERS_DISPATCH_INGEST_SECRET", "")
    read = os.getenv("FOSTERS_DISPATCH_READ_SECRET", "")
    path = Path(os.getenv("FOSTERS_DISPATCH_DB", ""))
    if (not KEY.fullmatch(account) or not KEY.fullmatch(page) or len(ingest) < 32
            or len(read) < 32 or ingest == read or not path.is_absolute()
            or not path.parent.is_dir()):
        raise HTTPException(503, "Dispatch queue disabled")
    return str(path), account, page, ingest, read


def _config(request, write=False):
    path, account, page, ingest, read = _settings()
    headers = request.headers.getlist("Authorization")
    expected = ("Bearer " + (ingest if write else read)).encode("utf-8")
    if len(headers) != 1 or not hmac.compare_digest(headers[0].encode("utf-8"), expected):
        raise HTTPException(401, "Unauthorized")
    return path, account, page


@contextmanager
def _db(path, writable=True):
    target = path if writable else Path(path).as_uri() + '?mode=ro'
    db = sqlite3.connect(target, timeout=5, uri=not writable)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        if writable:
            db.executescript(SCHEMA)
        yield db
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _validate(event):
    if not all(KEY.fullmatch(value) for value in (event.account, event.page, event.request_id)):
        raise HTTPException(422, "Invalid dispatch identifiers")
    if not CONV.fullmatch(event.conversation_id) or (event.order and not event.tag_present):
        raise HTTPException(422, "Invalid dispatch event")
    if event.order:
        order = event.order
        if (not KEY.fullmatch(order.order_id) or len(set(order.aliases)) != len(order.aliases)
                or not all(ALIAS.fullmatch(x) for x in order.aliases)):
            raise HTTPException(422, "Invalid dispatch order identifiers")
        fields = order.fields.model_dump()
        if any(any(ord(c) < 32 or ord(c) == 127 for c in value) for value in fields.values()):
            raise HTTPException(422, "Invalid dispatch fields")
        required = ("nombre", "departamento", "sucursal", "pedido")
        if order.status == "ready" and not all(fields[k].strip() for k in required):
            raise HTTPException(422, "Incomplete dispatch order; use review")


def _ingest(path, event):
    event_key = (event.account, event.page, event.request_id)
    conv_key = (event.account, event.page, event.conversation_id)
    fingerprint = hashlib.sha256(event.model_dump_json().encode()).hexdigest()
    with _db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT digest FROM events WHERE account=? AND page=? AND event=?", event_key
        ).fetchone()
        if previous:
            if not hmac.compare_digest(previous[0], fingerprint):
                raise HTTPException(409, "Event marker conflict")
            return "duplicate"
        old = db.execute(
            "SELECT version,tagged FROM snapshots WHERE account=? AND page=? AND conversation=?", conv_key
        ).fetchone()
        result = "baseline"
        if old and event.version <= old[0]:
            result = "stale"
        elif old:
            result = "no_transition"
            if event.tag_present and not old[1]:
                if not event.order:
                    # Keep snapshot at the last known version so a resolved retry can proceed.
                    raise HTTPException(409, "Tag added with no verified order")
                order = event.order
                item_id = f"pancake:{event.page}:{order.order_id}"
                projection = dict(
                    id=item_id, aliases=order.aliases, status=order.status,
                    fields={k: v.strip() for k,v in order.fields.model_dump().items()},
                )
                existing = db.execute("SELECT projection FROM queue WHERE id=?", (item_id,)).fetchone()
                if existing:
                    if json.loads(existing[0]) != projection:
                        raise HTTPException(409, "Order projection conflict")
                    result = "already_queued"
                else:
                    for alias in order.aliases:
                        if db.execute("SELECT id FROM aliases WHERE alias=?", (alias,)).fetchone():
                            raise HTTPException(409, "Order alias conflict")
                    db.execute("INSERT INTO queue VALUES(?,?,?,?)",
                               (item_id, event.account, event.page, json.dumps(projection, ensure_ascii=False)))
                    db.executemany("INSERT INTO aliases VALUES(?,?)", [(alias,item_id) for alias in order.aliases])
                    result = "queued"
        if result != "stale":
            db.execute(
                "INSERT INTO snapshots VALUES(?,?,?,?,?) ON CONFLICT(account,page,conversation) "
                "DO UPDATE SET version=excluded.version,tagged=excluded.tagged",
                (*conv_key, event.version, int(event.tag_present)),
            )
        db.execute("INSERT INTO events VALUES(?,?,?,?)", (*event_key, fingerprint))
        db.commit()
        return result


def _pending(path, account, page, after):
    if not Path(path).exists():
        return {'items': [], 'next_after': None}
    with _db(path, writable=False) as db:
        rows = db.execute("SELECT id,projection FROM queue WHERE account=? AND page=? AND id>? ORDER BY id LIMIT 101",
                          (account, page, after)).fetchall()
    return {"items": [json.loads(row[1]) for row in rows[:100]],
            "next_after": rows[99][0] if len(rows) > 100 else None}


def _response(body):
    return JSONResponse(body, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/events")
async def ingest(request: Request):
    path, account, page = _config(request, write=True)
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Dispatch event too large")
        raw.extend(chunk)
    try:
        event = Event.model_validate_json(bytes(raw))
    except ValidationError:
        raise HTTPException(422, "Invalid normalized dispatch event") from None
    if (event.account, event.page) != (account, page):
        raise HTTPException(403, "Wrong dispatch source")
    _validate(event)
    try:
        state = await run_in_threadpool(_ingest, path, event)
    except sqlite3.Error:
        raise HTTPException(503, "Dispatch store unavailable") from None
    return _response({"result": state})


@router.get("/pending")
async def pending(request: Request):
    path, account, page = _config(request)
    after = request.query_params.get("after", "")
    if after and (not after.startswith(f"pancake:{page}:") or not KEY.fullmatch(after.rsplit(":",1)[-1])
                  or after.count(":") != 2):
        raise HTTPException(422, "Invalid dispatch cursor")
    try:
        result = await run_in_threadpool(_pending, path, account, page, after)
    except sqlite3.Error:
        raise HTTPException(503, "Dispatch store unavailable") from None
    return _response(result)
