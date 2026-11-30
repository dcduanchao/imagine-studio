import os, secrets, re, logging
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, File, Form, UploadFile
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from .db import Session, Task, Provider, TaskInfo, TaskDiagnostic, init
from .provider import models, discovered, get_provider, cipher, public_url
from .worker import execute, ROOT
from .references import normalize, MAX_BYTES
from .diagnostics import diagnostic
import shutil
auth=HTTPBasic()
def authorize(c:HTTPBasicCredentials=Depends(auth)):
    password=os.environ.get("STUDIO_PASSWORD","")
    if len(password)<8 or not secrets.compare_digest(c.username.encode(),b"admin") or not secrets.compare_digest(c.password.encode(),password.encode()):
        raise HTTPException(401,"Unauthorized",headers={"WWW-Authenticate":"Basic"})
@asynccontextmanager
async def lifespan(app):
    if len(os.getenv("STUDIO_PASSWORD",""))<8: raise RuntimeError("Set STUDIO_PASSWORD (8+ characters)")
    init()
    yield
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None)
class Request(BaseModel):
    provider_id:str
    model:str
    prompt:str=Field(min_length=1,max_length=4000)
    size:str|None=None
    n:int=Field(default=1,ge=1,le=4)
    seed:int=Field(default=-1,ge=-1,le=2147483647)
    extra_body:dict=Field(default_factory=dict)
    sfw:bool|None=None
def serialize(t,info=None,diag=None):
    return dict(id=t.id,status=t.status,payload=t.payload,images=["/api/images/"+x for x in t.result],created_at=t.created_at,error=info.error if info else "",favorites=info.favorites if info else [],diagnostic=diag.detail if diag else None)
@app.get("/api/health")
def health(): return {"status":"ok"}
class ProviderRequest(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    base_url:str=Field(min_length=1,max_length=1000)
    kind:str="openai"
    token:str|None=Field(default=None,max_length=8000)
    model_ids:list[str]=Field(default_factory=list,max_length=100)
    supports_sfw:bool|None=None
def provider_public(p):
    return dict(id=p.id,name=p.name,base_url=p.base_url,kind=p.kind,model_ids=p.model_ids,supports_sfw=p.supports_sfw,has_token=bool(cipher().decrypt(p.secret.encode())))
@app.get("/api/providers",dependencies=[Depends(authorize)])
def providers():
    with Session() as db:return [provider_public(p) for p in db.scalars(select(Provider))]
def save_provider(body,pid=None):
    try: url=public_url(body.base_url)
    except Exception as exc:raise HTTPException(400,diagnostic(exc,"validate_url")) from None
    if body.kind not in ("openai","hf"):raise HTTPException(400,"Invalid provider type")
    with Session.begin() as db:
        p=db.get(Provider,pid) if pid else Provider(id=secrets.token_hex(16))
        if p is None:raise HTTPException(404)
        p.name=body.name;p.base_url=url;p.kind=body.kind;p.model_ids=body.model_ids
        if body.supports_sfw is not None:p.supports_sfw=body.supports_sfw
        elif not pid:p.supports_sfw=False
        if not pid or body.token is not None:p.secret=cipher().encrypt((body.token or "").encode()).decode()
        db.add(p)
        return provider_public(p)
@app.post("/api/providers",dependencies=[Depends(authorize)])
def add_provider(body:ProviderRequest):return save_provider(body)
@app.put("/api/providers/{pid}",dependencies=[Depends(authorize)])
def edit_provider(pid:str,body:ProviderRequest):return save_provider(body,pid)
@app.get("/api/providers/{pid}/discover",dependencies=[Depends(authorize)])
def discover(pid:str):
    try:return discovered(get_provider(pid))
    except Exception as exc:raise HTTPException(502,diagnostic(exc,"discover")) from None
@app.get("/api/models",dependencies=[Depends(authorize)])
def catalog(provider_id:str):
    try:return models(get_provider(provider_id))
    except Exception as exc:raise HTTPException(502,diagnostic(exc,"model_catalog")) from None
@app.post("/api/tasks",dependencies=[Depends(authorize)],status_code=202)
def create(body:Request):
    return create_task(body, [])
def create_task(body:Request, refs):
    mode='edits' if refs else 'generations'
    try:
        provider=get_provider(body.provider_id)
        m=next((m for m in models(provider) if m["id"]==body.model and mode in m.get("modes",[])),None)
    except Exception as exc:raise HTTPException(502,diagnostic(exc,"model_catalog")) from None
    if not m:raise HTTPException(400,"Unknown model")
    if body.size and body.size not in [*m.get("sizes",[]),m.get("default_size")]:raise HTTPException(400,"Invalid size")
    if set(body.extra_body)-set(m.get("extra_parameters",{})):raise HTTPException(400,"Invalid parameters")
    if refs and len(refs)>m.get("max_images",4):raise HTTPException(400,"Too many reference images")
    task_id=secrets.token_hex(16)
    folder=ROOT/"references"/task_id
    payload=body.model_dump(exclude_none=True)
    if provider.supports_sfw:
        payload["sfw"]=True if body.sfw is None else body.sfw
    else:
        payload.pop("sfw",None)
    if refs:
        payload["reference_count"]=len(refs)
        try:
            folder.mkdir(parents=True,exist_ok=False)
            for i,raw in enumerate(refs): (folder/f"{i}.png").write_bytes(raw)
        except Exception:
            shutil.rmtree(folder,ignore_errors=True)
            raise HTTPException(500,"Reference storage failed") from None
    task=Task(id=task_id,status="queued",payload=payload,result=[],created_at=datetime.now(timezone.utc).isoformat())
    try:
        with Session.begin() as db:db.add(task)
    except Exception:
        if refs:shutil.rmtree(folder,ignore_errors=True)
        raise
    try:execute.delay(task.id)
    except Exception:
        with Session.begin() as db:
            db.get(Task,task.id).status="failed"
            db.add(TaskInfo(task_id=task.id,error="queue_unavailable",favorites=[]))
        if refs:shutil.rmtree(folder,ignore_errors=True)
        raise HTTPException(503,"Queue unavailable") from None
    return serialize(task)
@app.post("/api/tasks/edit",dependencies=[Depends(authorize)],status_code=202)
def create_edit(payload:str=Form(...), images:list[UploadFile]=File(...)):
    if not 1<=len(images)<=8 or len(payload)>32000:raise HTTPException(400,"Invalid edit request")
    try:
        body=Request.model_validate_json(payload)
        refs=[normalize(file.file.read(MAX_BYTES+1)) for file in images]
    except (ValueError, OSError):
        raise HTTPException(400,"Use valid PNG/JPEG/WebP images, up to 10 MB each") from None
    finally:
        for file in images:file.file.close()
    return create_task(body,refs)
@app.get("/api/tasks",dependencies=[Depends(authorize)])
def tasks():
    with Session() as db:
        return [serialize(t,info,diag) for t,info,diag in db.execute(select(Task,TaskInfo,TaskDiagnostic).outerjoin(TaskInfo,Task.id==TaskInfo.task_id).outerjoin(TaskDiagnostic,Task.id==TaskDiagnostic.task_id).order_by(Task.created_at.desc()).limit(100))]
@app.get("/api/tasks/{task_id}",dependencies=[Depends(authorize)])
def task_detail(task_id:str):
    with Session() as db:
        t=db.get(Task,task_id)
        if t is None:raise HTTPException(404,"Task not found")
        return serialize(t,db.get(TaskInfo,task_id),db.get(TaskDiagnostic,task_id))
class FavoriteRequest(BaseModel):
    image:str
    favorite:bool
@app.put("/api/tasks/{task_id}/favorite",dependencies=[Depends(authorize)])
def favorite(task_id:str,body:FavoriteRequest):
    with Session.begin() as db:
        t=db.get(Task,task_id,with_for_update=True)
        if t is None or t.status!="completed" or body.image not in t.result:raise HTTPException(404,"Image not found")
        info=db.get(TaskInfo,task_id) or TaskInfo(task_id=task_id,error="",favorites=[])
        names=set(info.favorites or [])
        if body.favorite:names.add(body.image)
        else:names.discard(body.image)
        info.favorites=sorted(names)
        db.add(info)
        return serialize(t,info,db.get(TaskDiagnostic,task_id))
def remove_stored_files(task_id, names, remove_refs=False):
    failed=False
    for name in names:
        if not re.fullmatch(re.escape(task_id)+r"-[0-3]\.png",name):
            continue
        try:(ROOT/name).unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).exception("image cleanup failed: %s",name)
            failed=True
    if remove_refs:
        try:shutil.rmtree(ROOT/"references"/task_id)
        except FileNotFoundError:pass
        except OSError:
            logging.getLogger(__name__).exception("reference cleanup failed: %s",task_id)
            failed=True
    return not failed

class BulkDeleteRequest(BaseModel):
    kind: str
    ids: list[str] = Field(default_factory=list, max_length=1000)
    all: bool = False

@app.post("/api/bulk-delete", dependencies=[Depends(authorize)])
def bulk_delete(body: BulkDeleteRequest):
    if body.kind not in ("works","tasks") or (body.all and body.ids) or (not body.all and not body.ids):
        raise HTTPException(400,"Invalid bulk delete request")
    pattern = r"[a-f0-9]{32}-[0-3]\.png" if body.kind=="works" else r"[a-f0-9]{32}"
    if any(not re.fullmatch(pattern,x) for x in body.ids):
        raise HTTPException(400,"Invalid deletion ID")
    requested=set(body.ids)
    cleanup=[]
    deleted=0
    skipped=0
    with Session.begin() as db:
        query=select(Task).order_by(Task.id)
        if not body.all:
            ids={x.split("-")[0] for x in requested}
            query=query.where(Task.id.in_(ids))
        query=query.with_for_update()
        for t in db.scalars(query):
            if body.kind=="works":
                if t.status!="completed":continue
                names=[x for x in t.result if body.all or x in requested]
                if not names:continue
                t.result=[x for x in t.result if x not in names]
                info=db.get(TaskInfo,t.id)
                if info:info.favorites=[x for x in (info.favorites or []) if x not in names]
                cleanup.append((t.id,names,False))
                deleted+=len(names)
            else:
                if t.status not in ("completed","failed"):
                    skipped+=1
                    continue
                for cls in (TaskInfo,TaskDiagnostic):
                    row=db.get(cls,t.id)
                    if row is not None:db.delete(row)
                cleanup.append((t.id,[f"{t.id}-{i}.png" for i in range(4)],True))
                db.delete(t)
                deleted+=1
    cleaned=True
    for task_id,names,remove_refs in cleanup:
        if not remove_stored_files(task_id,names,remove_refs):cleaned=False
    if not body.all:skipped=max(0,len(requested)-deleted)
    return {"deleted":deleted,"skipped":skipped,"storage_cleaned":cleaned}

@app.delete("/api/tasks/{task_id}/images/{name}",dependencies=[Depends(authorize)])
def delete_work(task_id:str,name:str):
    if not re.fullmatch(r"[a-f0-9]{32}",task_id) or not re.fullmatch(re.escape(task_id)+r"-[0-3]\.png",name):
        raise HTTPException(404,"Image not found")
    with Session.begin() as db:
        t=db.get(Task,task_id,with_for_update=True)
        if t is None or name not in t.result:raise HTTPException(404,"Image not found")
        if t.status!="completed":raise HTTPException(409,"Only completed works can be deleted")
        t.result=[x for x in t.result if x!=name]
        info=db.get(TaskInfo,task_id)
        if info:info.favorites=[x for x in (info.favorites or []) if x!=name]
    return {"deleted":True,"storage_cleaned":remove_stored_files(task_id,[name])}

@app.delete("/api/tasks/{task_id}",dependencies=[Depends(authorize)])
def delete_task(task_id:str):
    if not re.fullmatch(r"[a-f0-9]{32}",task_id):raise HTTPException(404,"Task not found")
    with Session.begin() as db:
        t=db.get(Task,task_id,with_for_update=True)
        if t is None:raise HTTPException(404,"Task not found")
        if t.status not in ("completed","failed"):raise HTTPException(409,"Active tasks cannot be deleted")
        for cls in (TaskInfo,TaskDiagnostic):
            row=db.get(cls,task_id)
            if row is not None:db.delete(row)
        db.delete(t)
    # Include partial files left by failed generation.
    return {"deleted":True,"storage_cleaned":remove_stored_files(task_id,[f"{task_id}-{i}.png" for i in range(4)],True)}

@app.get("/api/images/{name}",dependencies=[Depends(authorize)])
def image(name:str):
    if not re.fullmatch(r"[a-f0-9]{32}-[0-3]\.png",name) or not (ROOT/name).is_file():raise HTTPException(404)
    with Session() as db:
        t=db.get(Task,name.split("-")[0])
        if t is None or name not in t.result:raise HTTPException(404)
    return FileResponse(ROOT/name,media_type="image/png",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

# Register last: explicit API endpoints retain priority.
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi import Request as HTTPRequest
@app.middleware("http")
async def private_api(request: HTTPRequest, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response
@app.api_route("/api/{unknown:path}", methods=["GET","POST","PUT","DELETE","PATCH"])
def unknown_api(unknown: str):
    raise HTTPException(404, "Unknown API route")
static_root = Path(os.getenv("STATIC_DIR", "/app/static"))
if static_root.is_dir():
    app.mount("/", StaticFiles(directory=static_root, html=True), name="frontend")
