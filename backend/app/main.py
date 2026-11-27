import os, secrets, re
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from .db import Session, Task, Provider, init
from .provider import models, discovered, get_provider, cipher, public_url
from .worker import execute, ROOT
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
def serialize(t):
    return dict(id=t.id,status=t.status,payload=t.payload,images=["/api/images/"+x for x in t.result],created_at=t.created_at)
@app.get("/api/health")
def health(): return {"status":"ok"}
class ProviderRequest(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    base_url:str=Field(min_length=1,max_length=1000)
    kind:str="openai"
    token:str|None=Field(default=None,max_length=8000)
    model_ids:list[str]=Field(default_factory=list,max_length=100)
def provider_public(p):
    return dict(id=p.id,name=p.name,base_url=p.base_url,kind=p.kind,model_ids=p.model_ids,has_token=bool(cipher().decrypt(p.secret.encode())))
@app.get("/api/providers",dependencies=[Depends(authorize)])
def providers():
    with Session() as db:return [provider_public(p) for p in db.scalars(select(Provider))]
def save_provider(body,pid=None):
    try: url=public_url(body.base_url)
    except Exception:raise HTTPException(400,"Invalid public HTTPS Base URL") from None
    if body.kind not in ("openai","hf"):raise HTTPException(400,"Invalid provider type")
    with Session.begin() as db:
        p=db.get(Provider,pid) if pid else Provider(id=secrets.token_hex(16))
        if p is None:raise HTTPException(404)
        if pid and body.token is None and p.base_url!=url:raise HTTPException(400,"Enter token again when changing URL")
        p.name=body.name;p.base_url=url;p.kind=body.kind;p.model_ids=body.model_ids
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
    except Exception:raise HTTPException(502,"Provider connection failed") from None
@app.get("/api/models",dependencies=[Depends(authorize)])
def catalog(provider_id:str):
    try:return models(get_provider(provider_id))
    except Exception:raise HTTPException(502,"Model service unavailable") from None
@app.post("/api/tasks",dependencies=[Depends(authorize)],status_code=202)
def create(body:Request):
    try: m=next((m for m in models(get_provider(body.provider_id)) if m["id"]==body.model and "generations" in m.get("modes",[])),None)
    except Exception:raise HTTPException(502,"Model service unavailable") from None
    if not m:raise HTTPException(400,"Unknown model")
    if body.size and body.size not in [*m.get("sizes",[]),m.get("default_size")]:raise HTTPException(400,"Invalid size")
    if set(body.extra_body)-set(m.get("extra_parameters",{})):raise HTTPException(400,"Invalid parameters")
    task=Task(id=secrets.token_hex(16),status="queued",payload=body.model_dump(exclude_none=True),result=[],created_at=datetime.now(timezone.utc).isoformat())
    with Session.begin() as db:db.add(task)
    try:execute.delay(task.id)
    except Exception:
        with Session.begin() as db:db.get(Task,task.id).status="failed"
        raise HTTPException(503,"Queue unavailable") from None
    return serialize(task)
@app.get("/api/tasks",dependencies=[Depends(authorize)])
def tasks():
    with Session() as db:return [serialize(t) for t in db.scalars(select(Task).order_by(Task.created_at.desc()).limit(100))]
@app.get("/api/images/{name}",dependencies=[Depends(authorize)])
def image(name:str):
    if not re.fullmatch(r"[a-f0-9]{32}-[0-3]\.png",name) or not (ROOT/name).is_file():raise HTTPException(404)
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
