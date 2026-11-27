import os, secrets, re
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from .db import Session, Task, init
from .provider import models
from .worker import execute, ROOT
auth=HTTPBasic()
def authorize(c:HTTPBasicCredentials=Depends(auth)):
    password=os.environ.get("STUDIO_PASSWORD","")
    if len(password)<16 or not secrets.compare_digest(c.username.encode(),b"admin") or not secrets.compare_digest(c.password.encode(),password.encode()):
        raise HTTPException(401,"Unauthorized",headers={"WWW-Authenticate":"Basic"})
@asynccontextmanager
async def lifespan(app):
    if len(os.getenv("STUDIO_PASSWORD",""))<16: raise RuntimeError("Set STUDIO_PASSWORD (16+ characters)")
    init()
    yield
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None)
class Request(BaseModel):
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
@app.get("/api/models",dependencies=[Depends(authorize)])
def catalog():
    try:return [m for m in models() if "generations" in m.get("modes",[])]
    except Exception:raise HTTPException(502,"Model service unavailable") from None
@app.post("/api/tasks",dependencies=[Depends(authorize)],status_code=202)
def create(body:Request):
    try: m=next((m for m in models() if m["id"]==body.model and "generations" in m.get("modes",[])),None)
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
