"""Explicit, default-off Pancake integration for one owned pilot thread."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import re
import sqlite3
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError

from dispatch_chat_draft import prepare_draft
from dispatch_pancake_source import CONVERSATION, PancakeInbox, SourceUnavailable, _date
from dispatch_tag_queue import Details, _db, _response, _settings, router

_lock = Lock()
_last_call = -10.0
DRAFT_ID = re.compile(r"chat-[0-9a-f]{32}\Z")


def _now():
    return datetime.now(timezone.utc)


def _pilot_config(request, read_only=False):
    enabled = os.getenv("FOSTERS_DISPATCH_PILOT_ENABLED") == "1"
    if not enabled:
        raise HTTPException(503, "Dispatch pilot disabled")
    path, account, page, ingest, read = _settings()
    secret = os.getenv("FOSTERS_DISPATCH_PILOT_SECRET", "")
    token = os.getenv("FOSTERS_DISPATCH_PANCAKE_PAGE_TOKEN", "")
    if not token and os.getenv("FOSTERS_DISPATCH_REUSE_PANCAKE_API_TOKEN") == "1":
        token = os.getenv("PANCAKE_API_TOKEN", "")
    if not token or token in (ingest, read) or len(secret) < 32 or not secret.isascii() or secret in (ingest, read, token):
        raise HTTPException(503, "Dispatch pilot disabled")
    headers = request.headers.getlist("Authorization")
    if len(headers) != 1 or not hmac.compare_digest(headers[0].encode(), ("Bearer " + (read if read_only else secret)).encode()):
        raise HTTPException(401, "Unauthorized")
    cid = os.getenv("FOSTERS_DISPATCH_PILOT_CONVERSATION", "")
    marker = os.getenv("FOSTERS_DISPATCH_PILOT_START", "")
    raw_tag = os.getenv("FOSTERS_DISPATCH_PILOT_TAG_ID", "")
    try:
        if (not CONVERSATION.fullmatch(cid) or not re.fullmatch(r"[0-9]{1,12}", raw_tag)
                or not marker.endswith("Z")):
            raise ValueError()
        baseline = _date(marker)
        source = PancakeInbox(page, token)
    except (ValueError, SourceUnavailable):
        raise HTTPException(503, "Dispatch pilot disabled") from None
    return path, account, page, cid, int(raw_tag), baseline, source


def _latest(source, cid, tag, baseline):
    now = _now()
    if not timedelta(0) < now - baseline <= timedelta(hours=24):
        raise HTTPException(409, "Dispatch pilot window inactive")
    candidates = source.find_active_additions(tag_id=tag, since=baseline, until=now,
        only_cid=cid, max_pages=1)
    if not candidates:
        return None
    if len(candidates) != 1 or candidates[0][0] != cid:
        raise SourceUnavailable("Unexpected pilot tag evidence")
    return candidates[0][1]


def _pilot_key(account, page, cid, baseline):
    scope = json.dumps([account, page, cid, baseline.isoformat()], separators=(",", ":"))
    return hashlib.sha256(scope.encode()).hexdigest()


def _existing(path, account, page, scope):
    with _db(path) as db:
        return _find_saved(db, account, page, scope)


def _find_saved(db, account, page, scope):
    row = db.execute(
        "SELECT id FROM pilot_drafts WHERE scope=? AND account=? AND page=?", (scope, account, page)).fetchone()
    return row[0] if row else None


def _save(path, account, page, scope, draft):
    item = draft["id"]
    prefix = f"pancake:{page}:"
    if not item.startswith(prefix) or not DRAFT_ID.fullmatch(item[len(prefix):]):
        raise SourceUnavailable("Unexpected pilot draft identifier")
    fields = Details.model_validate(draft["fields"]).model_dump()
    # Pilot does not need national ID or phone. Never store these fields here.
    fields["ci"] = fields["telefono"] = ""
    fields = {k: "".join(c for c in v if ord(c) >= 32 and ord(c) != 127).strip() for k, v in fields.items()}
    projection = {"id": item, "aliases": [], "status": "review", "fields": fields}
    with _db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        existing = _find_saved(db, account, page, scope)
        if existing:
            return {"result": "duplicate", "id": existing}
        earlier = db.execute(
            "SELECT projection FROM pilot_drafts WHERE id=? AND account=? AND page=? LIMIT 1",
            (item, account, page)).fetchone()
        projection_json = earlier[0] if earlier else json.dumps(projection, ensure_ascii=False)
        db.execute("INSERT INTO pilot_drafts VALUES(?,?,?,?,?)", (scope,item,account,page,projection_json))
        db.commit()
    return {"result": "duplicate" if earlier else "queued", "id": item}


def _run(path, account, page, cid, tag, baseline, source):
    global _last_call
    if not _lock.acquire(blocking=False):
        raise HTTPException(429, "Dispatch pilot already syncing")
    try:
        current = monotonic()
        if current - _last_call < 1:
            raise HTTPException(429, "Retry dispatch pilot shortly")
        _last_call = current
        if not timedelta(0) < _now() - baseline <= timedelta(hours=24):
            raise HTTPException(409, "Dispatch pilot window inactive")
        if source.resolve_tag() != tag:
            raise SourceUnavailable("Configured tag mismatch")
        added = _latest(source, cid, tag, baseline)
        if added is None:
            return {"result": "no_verified_tag"}
        scope = _pilot_key(account, page, cid, baseline)
        existing = _existing(path, account, page, scope)
        if existing:
            return {"result": "duplicate", "id": existing}
        response = source.read_recent_messages(cid)
        if response.get("success") is not True or response.get("conversation_id") != cid:
            raise SourceUnavailable("Pancake messages did not match owned conversation")
        draft = prepare_draft(page, cid, added, response, previous_dispatch=baseline)
        if _latest(source, cid, tag, baseline) != added:
            return {"result": "no_verified_tag"}
        return _save(path, account, page, scope, draft)
    finally:
        _lock.release()


@router.post("/pilot/sync")
async def pilot_sync(request: Request):
    config = _pilot_config(request)
    async for chunk in request.stream():
        if chunk:
            raise HTTPException(400, "Dispatch pilot requires empty body")
    try:
        payload = await run_in_threadpool(_run, *config)
    except (SourceUnavailable, ValidationError, ValueError):
        raise HTTPException(502, "Could not verify Pancake pilot evidence") from None
    except sqlite3.Error:
        raise HTTPException(503, "Dispatch store unavailable") from None
    return _response(payload)


def _pilot_pending(path, account, page, cid, baseline):
    if not timedelta(0) < _now() - baseline <= timedelta(hours=24):
        raise HTTPException(409, "Dispatch pilot window inactive")
    scope = _pilot_key(account, page, cid, baseline)
    if not os.path.exists(path):
        return {"items": [], "next_after": None}
    with _db(path, writable=False) as db:
        table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pilot_drafts'").fetchone()
        if not table:
            return {"items": [], "next_after": None}
        projection = db.execute(
            "SELECT projection FROM pilot_drafts WHERE scope=? AND account=? AND page=?", (scope, account, page)).fetchone()
    return {"items": [json.loads(projection[0])] if projection else [], "next_after": None}


@router.get("/pilot/pending")
async def pilot_pending(request: Request):
    path, account, page, cid, _, baseline, _ = _pilot_config(request, read_only=True)
    if request.query_params:
        raise HTTPException(400, "Dispatch pilot does not take filters")
    try:
        payload = await run_in_threadpool(_pilot_pending, path, account, page, cid, baseline)
    except sqlite3.Error:
        raise HTTPException(503, "Dispatch store unavailable") from None
    return _response(payload)


# Register independent, default-off operations on the shared router.
import dispatch_prime
