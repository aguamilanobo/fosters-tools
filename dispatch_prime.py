"""Staff-reviewed WhatsApp dispatch drafts. No remote send or print route."""
from contextlib import contextmanager
from contextlib import suppress
from datetime import datetime, timedelta, timezone
import asyncio
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock
from time import monotonic, sleep

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError

from dispatch_chat_draft import prepare_draft
from dispatch_pancake_source import PancakeInbox, SourceUnavailable, _date
from dispatch_tag_queue import Details, _response, router

LOCK = Lock()
KEY = re.compile(r"[A-Za-z0-9_-]{43,86}\Z")
DIGEST = re.compile(r"[0-9a-f]{32}\Z")
PAGE = re.compile(r"waba_[0-9]{5,30}\Z")
CHUNK = 12
TTL = timedelta(days=7)
WINDOW = timedelta(hours=23, minutes=55)
RETRY_AFTER = timedelta(minutes=2)
MAX_PROJECTIONS = 4
REVIEW_FIELDS = ("nombre", "departamento", "sucursal", "telefono", "pedido")
_last = None

def _utc():
    return datetime.now(timezone.utc)

def _cfg(request):
    if os.getenv("FOSTERS_DISPATCH_PRIME_ENABLED") != "1":
        raise HTTPException(503, "Despachos de Pancake no habilitados")
    key = os.getenv("FOSTERS_DISPATCH_PRIME_KEY", "")
    headers = request.headers.getlist("Authorization")
    if not KEY.fullmatch(key) or len(headers) != 1 or not hmac.compare_digest(headers[0].encode(), ("Bearer "+key).encode()):
        raise HTTPException(401, "No autorizado")
    return _config()

def _config():
    try:
        key = os.environ["FOSTERS_DISPATCH_PRIME_KEY"]
        if not KEY.fullmatch(key):
            raise ValueError()
        page = os.environ["FOSTERS_DISPATCH_PRIME_PAGE"]
        if not PAGE.fullmatch(page):
            raise ValueError()
        token = os.environ["PANCAKE_API_TOKEN"]
        if hmac.compare_digest(token.encode(), key.encode()):
            raise ValueError()
        cutoff = _date(os.environ["FOSTERS_DISPATCH_PRIME_START"])
        path = Path(os.environ["FOSTERS_DISPATCH_PRIME_DB"])
        mount = Path("/var/data")
        if not path.is_absolute() or path.parent.resolve() != mount.resolve() or not mount.is_mount() or path.is_symlink():
            raise ValueError()
        return str(path), page, cutoff, PancakeInbox(page, token)
    except (KeyError, ValueError, SourceUnavailable):
        raise HTTPException(503, "Configuración de despacho incompleta") from None

@contextmanager
def _db(path):
    # Precreate with private file permissions; use a dedicated DB.
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.close(fd)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS prime (
            id TEXT PRIMARY KEY, thread TEXT NOT NULL, event TEXT UNIQUE NOT NULL,
            added TEXT NOT NULL, fields TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('review','reserved','printed','ignored')))""")
        db.execute("CREATE TABLE IF NOT EXISTS prime_projection_v6 (event TEXT PRIMARY KEY)")
        db.execute("""CREATE TABLE IF NOT EXISTS prime_projection_retry (
            event TEXT PRIMARY KEY, attempts INTEGER NOT NULL, checked_at TEXT NOT NULL)""")
        yield db
    finally:
        db.close()

def _hash(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()

def _active(page, cutoff, source):
    now = _utc()
    # Pancake bounds this query by the last conversation update, not the
    # tag event. Search the full window and apply the launch cutoff to tags.
    since = now-WINDOW
    if cutoff >= now:
        return [], now
    tag = source.resolve_tag()
    try:
        rows = source.find_active_additions(tag_id=tag, since=since, until=now, max_pages=4, by_label=True)
    except SourceUnavailable:
        # Keep the existing fast, recent view if the broader scan is unavailable.
        rows = source.find_active_additions(tag_id=tag, since=since, until=now, max_pages=4)
    return [(cid, added, _hash(page,cid), _hash(page,cid,added.isoformat())) for cid,added in rows if cutoff < added], now

def _feed(path, page, cutoff, source, *, include_tag_added_at=False):
    global _last
    with LOCK:
        now_m = monotonic()
        with _db(path) as db:
            if _last is None or _last[:2] != (path,page) or now_m-_last[2] >= 20:
                active, now = _active(page,cutoff,source)
                db.execute("DELETE FROM prime WHERE added<?", ((now-TTL).isoformat(),))
                db.commit()
                db.execute("DELETE FROM prime_projection_v6 WHERE event NOT IN (SELECT event FROM prime)")
                db.commit()
                db.execute("DELETE FROM prime_projection_retry WHERE event NOT IN (SELECT event FROM prime)")
                db.commit()
                n = 0
                has_more = False
                pending_projection = []
                for cid, added, thread, event in active:
                    existing = db.execute("SELECT state,fields FROM prime WHERE event=?", (event,)).fetchone()
                    if existing and existing["state"] != "review":
                        continue
                    marker = db.execute("SELECT 1 FROM prime_projection_v6 WHERE event=?", (event,)).fetchone()
                    retry = db.execute("SELECT attempts,checked_at FROM prime_projection_retry WHERE event=?", (event,)).fetchone()
                    if existing and marker:
                        previous_fields = json.loads(existing["fields"])
                        if all(previous_fields.get(k) for k in REVIEW_FIELDS):
                            continue
                        if retry and (retry["attempts"] >= MAX_PROJECTIONS or _date(retry["checked_at"]) > now-RETRY_AFTER):
                            continue
                    pending_projection.append((existing is not None, added, cid, thread, event, existing))
                # New tags take precedence over scheduled incomplete drafts.
                for _, added, cid, thread, event, existing in sorted(pending_projection, key=lambda r:(r[0],r[1])):
                    if n == CHUNK:
                        has_more = True
                        break
                    previous=db.execute("SELECT MAX(added) AS dt FROM prime WHERE thread=? AND added<?", (thread,added.isoformat())).fetchone()["dt"]
                    # A first dispatch can refer to chat messages predating launch.
                    baseline = _date(previous) if previous else None
                    floor = max(added - timedelta(hours=24), baseline or added - timedelta(hours=24))
                    data = source.read_recent_messages(cid, floor=floor)
                    if data.get("success") is not True or data.get("conversation_id") != cid:
                        raise SourceUnavailable("No se pudo verificar el chat etiquetado")
                    draft=prepare_draft(page,cid,added,data,previous_dispatch=baseline,allow_older_recap=True)
                    identity=draft["id"].rsplit("chat-",1)[-1]
                    if not DIGEST.fullmatch(identity):
                        raise SourceUnavailable("No se pudo verificar el borrador")
                    f=Details.model_validate(draft["fields"]).model_dump()
                    f={k:"".join(c for c in v if ord(c)>=32 and ord(c)!=127).strip() for k,v in f.items()}
                    state = "ignored" if previous and not any(f.values()) else "review"
                    fields=json.dumps(f,ensure_ascii=False)
                    if existing:
                        if any(f.values()):
                            previous_fields=json.loads(existing["fields"])
                            # If the suggestions disagree, keep the first draft for
                            # operator review rather than combining two recipients or orders.
                            if not any(previous_fields.get(k) and f.get(k)
                                       and " ".join(previous_fields[k].casefold().split()) != " ".join(f[k].casefold().split())
                                       for k in REVIEW_FIELDS):
                                fields=json.dumps({k:previous_fields.get(k) or v for k,v in f.items()},ensure_ascii=False)
                                # Preserve ID and never overwrite a reserved/printed row.
                                db.execute("UPDATE prime SET fields=? WHERE event=? AND state='review' AND fields=?",
                                           (fields,event,existing["fields"]))
                    else:
                        db.execute("INSERT OR IGNORE INTO prime VALUES(?,?,?,?,?,?)",
                                   (identity,thread,event,added.isoformat(),fields,state))
                    db.execute("INSERT OR IGNORE INTO prime_projection_v6 VALUES(?)",(event,))
                    db.execute("""INSERT INTO prime_projection_retry(event,attempts,checked_at) VALUES(?,1,?)
                                  ON CONFLICT(event) DO UPDATE SET attempts=attempts+1,checked_at=excluded.checked_at""",
                               (event,now.isoformat()))
                    db.commit()
                    n+=1
                    if n<CHUNK:
                        # Stay within Pancake's documented per-page API limit.
                        sleep(.25)
                ids={row[3] for row in active}
                _last=(path,page,now_m,ids,has_more)
            ids=_last[3]
            queue=db.execute("SELECT id,event,fields,state,added FROM prime WHERE state IN ('review','reserved') ORDER BY added DESC LIMIT 200").fetchall()
            return {"items":[{"id": r["id"],"status":r["state"],"fields":json.loads(r["fields"]),
                              **({"tagAddedAt":r["added"]} if include_tag_added_at else {})}
                             for r in queue if r["event"] in ids][:50], "more":_last[4]}

def _reserve(path,page,cutoff,source,values):
    with LOCK:
        active,_=_active(page,cutoff,source)
        allowed={r[3] for r in active}
        with _db(path) as db:
            db.execute("BEGIN IMMEDIATE")
            for k,f in values.items():
                row=db.execute("SELECT state,event FROM prime WHERE id=?",(k,)).fetchone()
                if not row or row["event"] not in allowed or row["state"]!="review":
                    raise HTTPException(409,"El pedido ya fue tomado o perdió la etiqueta. Actualizá la cola.")
                db.execute("UPDATE prime SET state='reserved', fields=? WHERE id=?",(json.dumps(f,ensure_ascii=False),k))
            db.commit()
        return {"ok":True}

def _done(path,key):
    with _db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT state FROM prime WHERE id=?",(key,)).fetchone()
        if not row or row["state"] not in ("reserved","printed"):
            raise HTTPException(409,"El borrador no está reservado")
        # Personal details are no longer needed once Windows accepted the print job.
        db.execute("UPDATE prime SET state='printed', fields='{}' WHERE id=?",(key,))
        db.commit()
    return {"ok":True}

async def _json(request):
    if request.headers.get("content-type","").split(";",1)[0] != "application/json":
        raise HTTPException(415,"Se requiere JSON")
    buf=bytearray()
    async for c in request.stream():
        if len(buf)+len(c)>12500:
            raise HTTPException(413,"Lote demasiado grande")
        buf.extend(c)
    try:
        return json.loads(buf)
    except (ValueError,UnicodeError):
        raise HTTPException(400,"Datos inválidos") from None

async def _run(fn,*a):
    try:
        return _response(await run_in_threadpool(fn,*a))
    except SourceUnavailable:
        raise HTTPException(502,"Pancake no confirmó la cola. No se imprimió nada.") from None
    except (sqlite3.Error, OSError, ValidationError, ValueError):
        raise HTTPException(503,"Cola temporalmente no disponible") from None

@router.get("/prime/pending")
async def prime_pending(request:Request):
    return await _run(_feed,*_cfg(request))

@router.post("/prime/reserve")
async def prime_reserve(request:Request):
    cfg=_cfg(request)
    obj=await _json(request)
    if not isinstance(obj,list) or not 1<=len(obj)<=CHUNK:
        raise HTTPException(422,"Elegí entre 1 y 12 pedidos revisados")
    rows={}
    for row in obj:
        if not isinstance(row,dict) or set(row)!={"id","fields"} or not isinstance(row["id"],str) or not DIGEST.fullmatch(row["id"]) or row["id"] in rows:
            raise HTTPException(422,"Pedido inválido")
        try:
            f={k:v.strip() for k,v in Details.model_validate(row["fields"]).model_dump().items()}
        except ValidationError:
            raise HTTPException(422,"Revisá los datos del pedido") from None
        if not all(f[k] for k in ("nombre","departamento","sucursal","pedido")) or any(ord(c)<32 or ord(c)==127 for v in f.values() for c in v):
            raise HTTPException(422,"Completá nombre, pedido, destino y sucursal o dirección")
        rows[row["id"]]=f
    return await _run(_reserve,*cfg,rows)

@router.post("/prime/done")
async def prime_done(request:Request):
    path,*_=_cfg(request)
    obj=await _json(request)
    if not isinstance(obj,dict) or set(obj)!={"id"} or not isinstance(obj["id"],str) or not DIGEST.fullmatch(obj["id"]):
        raise HTTPException(422,"Pedido inválido")
    return await _run(_done,path,obj["id"])


def _install_prime_poller():
    task=None
    # Disabled at deploy unless all required server settings were verified.
    async def polling():
        while True:
            try:
                cfg=_config()
                await run_in_threadpool(_feed,*cfg)
            except (HTTPException, SourceUnavailable, sqlite3.Error, OSError, ValidationError, ValueError):
                pass  # Staff can see and retry an upstream error from the local pane.
            await asyncio.sleep(60)

    @router.on_event("startup")
    async def start_prime():
        nonlocal task
        if os.getenv("FOSTERS_DISPATCH_PRIME_ENABLED")=="1":
            task=asyncio.create_task(polling())

    @router.on_event("shutdown")
    async def stop_prime():
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

_install_prime_poller()

