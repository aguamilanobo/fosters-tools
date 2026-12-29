"""Optional remote printing: control requests, one Windows agent claims, no blind retries."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hmac
import json
import os
import secrets

from fastapi import HTTPException, Request
from pydantic import ValidationError

from dispatch_prime import (
    CHUNK,DIGEST,KEY,LOCK,Details,_active,_cfg,_config,_db,_feed,_json,_run,_utc,router,
)

PILOT_FIELDS = {"nombre":"PRUEBA FOSTERS","pedido":"1 Polo negro talle L","departamento":"Santa Cruz",
                "sucursal":"Etiqueta ficticia - no despachar","telefono":"","ci":""}

class _PilotInbox:
    def __init__(self,page,tagged):
        self.page=page
        self.cid=page+"_synthetic_v13"
        self.tagged=tagged
    def resolve_tag(self):
        return 1
    def find_active_additions(self,**kwargs):
        return [(self.cid,self.tagged)]
    def read_recent_messages(self,cid,*,floor=None,max_pages=6):
        text="Nombre: PRUEBA FOSTERS\nPedido: 1 Polo negro talle L\nEnvío: Santa Cruz - Agencia de prueba"
        return {"success":True,"conversation_id":cid,
                "conv_from":{"id":"pilot-buyer"},"messages":[
                {"id":"pilot1","conversation_id":cid,"page_id":self.page,
                 "type":"INBOX","from":{"id":self.page},"original_message":text,
                 "inserted_at":(self.tagged-timedelta(seconds=3)).isoformat()}]}

def _pilot_config(cfg):
    _, page, _, _ = cfg
    try:
        tagged=datetime.fromisoformat(os.environ["FOSTERS_REMOTE_LABEL_PILOT_START"]).astimezone(timezone.utc)
        if not timedelta(seconds=0)<_utc()-tagged<timedelta(hours=2):
            raise ValueError()
        path=Path("/var/data/fosters-remote-label-pilot-v13.sqlite")
        if path.is_symlink():
            raise ValueError()
    except (ValueError,KeyError):
        raise HTTPException(503,"Piloto vencido o no configurado") from None
    return str(path), page, tagged-timedelta(minutes=1), _PilotInbox(page,tagged)

def _scope(req, agent=False):
    key=os.getenv("FOSTERS_REMOTE_LABEL_APP_KEY","")
    printer=os.getenv("FOSTERS_DISPATCH_PRIME_KEY","")
    mode=os.getenv("FOSTERS_REMOTE_LABEL_ENABLED")
    if (mode not in ("1","pilot") or not KEY.fullmatch(key)
            or hmac.compare_digest(key,printer) or hmac.compare_digest(key,os.getenv("PANCAKE_API_TOKEN",""))):
        raise HTTPException(503,"Impresión remota deshabilitada")
    if agent:
        cfg=_cfg(req)
        return _pilot_config(cfg) if mode=="pilot" else cfg
    auth=req.headers.getlist("Authorization")
    if len(auth)!=1 or not hmac.compare_digest(auth[0].encode(),("Bearer "+key).encode()):
        raise HTTPException(401,"No autorizado")
    cfg=_config()
    return _pilot_config(cfg) if mode=="pilot" else cfg

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS remote_label_v1 (
        id TEXT PRIMARY KEY, stamp TEXT NOT NULL, state TEXT NOT NULL,
        claim TEXT NOT NULL DEFAULT '', windows_job INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS remote_label_manual (
        id TEXT PRIMARY KEY, fields TEXT NOT NULL)""")

def _housekeeping(db,now):
    expired=(now-timedelta(hours=12)).isoformat()
    db.execute("""UPDATE prime SET state='review' WHERE state='reserved' AND id IN (
                    SELECT id FROM remote_label_v1 WHERE state='queued' AND stamp < ?)""",(expired,))
    db.execute("UPDATE remote_label_v1 SET state='expired' WHERE state='queued' AND stamp < ?",(expired,))
    db.execute("""DELETE FROM remote_label_v1 WHERE id NOT IN (SELECT id FROM prime)
                  AND stamp < ?""", ((now-timedelta(days=14)).isoformat(),))
    db.execute("""DELETE FROM remote_label_manual WHERE id NOT IN
                  (SELECT id FROM remote_label_v1 WHERE state IN ('queued','claimed')
                   AND stamp >= ?)""", (expired,))

def _view(path,page,cutoff,source):
    draft=_feed(path,page,cutoff,source,include_tag_added_at=not isinstance(source,_PilotInbox))
    with _db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        _table(db)
        _housekeeping(db,_utc())
        states=[dict(row) for row in db.execute("SELECT id,state,stamp FROM remote_label_v1 ORDER BY stamp DESC LIMIT 100")]
        db.commit()
    held={r["id"] for r in states if r["state"] not in ("expired","cancelled")}
    return {"items":[i for i in draft["items"] if i["id"] not in held],
            "jobs":states,"more":draft["more"]}

def _queue(path,page,cutoff,source,values,manual=()):
    manual=set(manual)
    with LOCK:
        # Manual labels do not need to read, find or wait for a Pancake chat.
        active,_=_active(page,cutoff,source) if any(k not in manual for k in values) else ([],False)
        allow={r[3] for r in active}
        stamp=_utc().isoformat()
        with _db(path) as db:
            db.execute("BEGIN IMMEDIATE")
            _table(db)
            _housekeeping(db,_utc())
            for key,f in values.items():
                r=db.execute("SELECT state,event FROM prime WHERE id=?",(key,)).fetchone()
                job=db.execute("SELECT state FROM remote_label_v1 WHERE id=?",(key,)).fetchone()
                if job and job["state"] not in ("expired","cancelled"):
                    raise HTTPException(409,"El pedido ya está en la cola de impresión")
                if key in manual:
                    if r or job:
                        raise HTTPException(409,"La etiqueta manual ya existe. Revisá la cola.")
                    db.execute("INSERT INTO remote_label_manual VALUES(?,?)",(key,json.dumps(f,ensure_ascii=False)))
                else:
                    if not r or r["state"]!="review" or r["event"] not in allow:
                        raise HTTPException(409,"El pedido cambió. Actualizá antes de imprimir.")
                    db.execute("UPDATE prime SET state='reserved',fields=? WHERE id=?",
                               (json.dumps(f,ensure_ascii=False),key))
                db.execute("""INSERT INTO remote_label_v1(id,stamp,state) VALUES(?,?,'queued')
                             ON CONFLICT(id) DO UPDATE SET stamp=excluded.stamp,state='queued',claim='',windows_job=NULL""",
                           (key,stamp))
            db.commit()
    return {"queued":list(values)}

def _claim(path,page,cutoff,source):
    with _db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        _table(db)
        _housekeeping(db,_utc())
        manual=db.execute("""SELECT r.id,m.fields FROM remote_label_v1 r JOIN remote_label_manual m
                            ON m.id=r.id WHERE r.state='queued' ORDER BY r.stamp,r.rowid LIMIT 1""").fetchone()
        if manual:
            lease=secrets.token_urlsafe(32)
            db.execute("UPDATE remote_label_v1 SET state='claimed',claim=? WHERE id=?",(lease,manual["id"]))
            db.commit()
            return {"job":{"id":manual["id"],"lease":lease,"fields":json.loads(manual["fields"])}}
        pending=db.execute("SELECT 1 FROM remote_label_v1 WHERE state='queued' LIMIT 1").fetchone()
        db.commit()
    if not pending:
        return {"job":None}
    with LOCK:
        active,_=_active(page,cutoff,source)
        allow={r[3] for r in active}
        with _db(path) as db:
            db.execute("BEGIN IMMEDIATE")
            while True:
                row=db.execute("""SELECT p.id,p.event,p.fields,p.state AS phase FROM remote_label_v1 r
                    LEFT JOIN prime p ON p.id=r.id WHERE r.state='queued'
                    AND NOT EXISTS (SELECT 1 FROM remote_label_manual m WHERE m.id=r.id)
                    ORDER BY r.stamp,p.id LIMIT 1""").fetchone()
                if row is None:
                    db.commit()
                    return {"job":None}
                if row["id"] is None:
                    db.execute("UPDATE remote_label_v1 SET state='cancelled' WHERE id NOT IN (SELECT id FROM prime) AND id NOT IN (SELECT id FROM remote_label_manual) AND state='queued'")
                    continue
                if row["event"] not in allow or row["phase"]!="reserved":
                    db.execute("UPDATE remote_label_v1 SET state='cancelled' WHERE id=?",(row["id"],))
                    db.execute("UPDATE prime SET state='review' WHERE id=? AND state='reserved'",(row["id"],))
                    continue
                ticket=secrets.token_urlsafe(32)
                db.execute("UPDATE remote_label_v1 SET state='claimed',claim=? WHERE id=?",(ticket,row["id"]))
                db.commit()
                return {"job":{"id":row["id"],"lease":ticket,"fields":json.loads(row["fields"])}}

def _finish(path,identity,lease,number):
    target="spooled" if number is not None else "check"
    with _db(path) as db:
        db.execute("BEGIN IMMEDIATE")
        _table(db)
        row=db.execute("SELECT state,claim,windows_job FROM remote_label_v1 WHERE id=?",(identity,)).fetchone()
        if not row or not hmac.compare_digest(row["claim"],lease):
            raise HTTPException(409,"Trabajo no reconocido")
        if row["state"]==target and row["windows_job"]==number:
            return {"state":target}
        if row["state"]!="claimed":
            raise HTTPException(409,"El trabajo ya tiene resultado")
        db.execute("UPDATE remote_label_v1 SET state=?,windows_job=? WHERE id=?",(target,number,identity))
        db.execute("DELETE FROM remote_label_manual WHERE id=?",(identity,))
        if number is not None:
            db.execute("UPDATE prime SET state='printed',fields='{}' WHERE id=? AND state='reserved'",(identity,))
        db.commit()
    return {"state":target}

@router.get("/remote-label/view")
async def remote_label_view(req:Request):
    return await _run(_view,*_scope(req))

@router.post("/remote-label/queue")
async def remote_label_queue(req:Request):
    cfg=_scope(req)
    data=await _json(req)
    if not isinstance(data,list) or not 1<=len(data)<=CHUNK:
        raise HTTPException(422,"Elegí de 1 a 12 pedidos")
    rows={}
    manual=set()
    for row in data:
        if (not isinstance(row,dict) or set(row) not in ({"id","fields"},{"id","fields","manual"})
            or ("manual" in row and row["manual"] is not True)
            or not isinstance(row["id"],str) or not DIGEST.fullmatch(row["id"]) or row["id"] in rows):
            raise HTTPException(422,"Pedido inválido")
        try:
            f={k:v.strip() for k,v in Details.model_validate(row["fields"]).model_dump().items()}
        except ValidationError:
            raise HTTPException(422,"Revisá los datos") from None
        if not all(f[k] for k in ("nombre","pedido","departamento","sucursal")) or any(ord(c)<32 or ord(c)==127 for v in f.values() for c in v):
            raise HTTPException(422,"Completá nombre, pedido, destino y dirección o sucursal")
        if os.getenv("FOSTERS_REMOTE_LABEL_ENABLED")=="pilot" and (len(data)!=1 or f!=PILOT_FIELDS or "manual" in row):
            raise HTTPException(422,"El piloto solo acepta la etiqueta ficticia")
        rows[row["id"]]=f
        if row.get("manual") is True:
            manual.add(row["id"])
    return await _run(_queue,*cfg,rows,manual)

@router.post("/remote-label/claim")
async def remote_label_claim(req:Request):
    cfg=_scope(req,agent=True)
    if await _json(req)!={}:
        raise HTTPException(422,"Solicitud inválida")
    return await _run(_claim,*cfg)

@router.post("/remote-label/finish")
async def remote_label_finish(req:Request):
    path,*_=_scope(req,agent=True)
    data=await _json(req)
    if (not isinstance(data,dict) or set(data)!={"id","lease","windows_job"} or
        not isinstance(data["id"],str) or not DIGEST.fullmatch(data["id"]) or
        not isinstance(data["lease"],str) or not KEY.fullmatch(data["lease"]) or
        (data["windows_job"] is not None and (type(data["windows_job"]) is not int or not 0<data["windows_job"]<=2147483647))):
        raise HTTPException(422,"Resultado inválido")
    return await _run(_finish,path,data["id"],data["lease"],data["windows_job"])
