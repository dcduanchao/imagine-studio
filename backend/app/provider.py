"""OpenAI Images protocol and HF metadata extension. No credentials in task records."""
import os, re, ipaddress, socket, base64, json
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from cryptography.fernet import Fernet
from .db import Provider, Session
from .diagnostics import ProviderError
from .provider_logging import request

def cipher():
    return Fernet(Path(os.getenv("PROVIDER_KEY_FILE","/run/imagine/provider.key")).read_bytes().strip())

def public_url(value):
    u=urlsplit(value)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.port not in (None,443):
        raise ProviderError("provider_url")
    if any(not ipaddress.ip_address(x[4][0]).is_global for x in socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)):
        raise ProviderError("provider_private_address")
    return value.rstrip("/")

def get_provider(pid):
    with Session() as db:
        p=db.get(Provider,pid)
        if p is None: raise ProviderError("provider_not_found")
        return p

def client(p):
    try:token=cipher().decrypt(p.secret.encode()).decode()
    except Exception:raise ProviderError("provider_secret") from None
    return httpx.Client(base_url=public_url(p.base_url)+"/",headers={"Authorization":"Bearer "+token} if token else {},timeout=360,follow_redirects=False,trust_env=False)

def response_json(r):
    try:return r.json()
    except ValueError:raise ProviderError("provider_invalid_json") from None
def model_rows(r):
    data=response_json(r)
    if not isinstance(data,dict) or not isinstance(data.get("data"),list) or any(not isinstance(x,dict) or not isinstance(x.get("id"),str) for x in data["data"]):
        raise ProviderError("provider_model_schema")
    return data["data"]
def models(p):
    with client(p) as c:
        if p.kind=="hf":
            r=request(c,"GET","models/detail");r.raise_for_status()
            return [{**m,"max_images":8 if m["id"]=="h3-my-v5" else 4} for m in model_rows(r) if "generations" in m.get("modes",[]) or ("edits" in m.get("modes",[]) and not m["id"].startswith("bfs-face-swap"))]
        r=request(c,"GET","models");r.raise_for_status()
        ids={m["id"] for m in model_rows(r)}
        # OpenAI /models does not advertise image capabilities. Explicit selection required.
        return [{"id":m,"modes":["generations","edits"],"max_images":4,"default_size":"1024x1024","sizes":["1024x1024","1024x1536","1536x1024","auto"],"extra_parameters":{}} for m in p.model_ids if m in ids]

def discovered(p):
    with client(p) as c:
        r=request(c,"GET","models");r.raise_for_status()
        return [m["id"] for m in model_rows(r)]

def generate(payload, references=(), task_id=None):
    p=get_provider(payload["provider_id"])
    body={k:v for k,v in payload.items() if k not in ("provider_id","reference_count")}
    if "sfw" in body:
        body["nsfw"] = body.pop("sfw")
    if p.kind!="hf":
        body.pop("seed",None);body.pop("extra_body",None)
    else:
        body["response_format"]="b64_json"
    with client(p) as c:
        if references:
            fields={k:json.dumps(v,ensure_ascii=False) if isinstance(v,dict) else str(v) for k,v in body.items()}
            key="image" if p.kind=="hf" or len(references)==1 else "image[]"
            files=[(key,(f"reference-{i}.png",raw,"image/png")) for i,raw in enumerate(references)]
            r=request(c,"POST","images/edits",data=fields,files=files,params_preview={**body,"reference_count":len(references),"reference_bytes":[len(raw) for raw in references]},task_id=task_id)
        else:
            r=request(c,"POST","images/generations",json=body,params_preview=body,task_id=task_id)
        r.raise_for_status()
        items=response_json(r)["data"]
    result=[]
    for item in items:
        if item.get("b64_json"):
            result.append({"b64_json":item["b64_json"]})
        elif item.get("url"):
            url=public_url(item["url"].split("?",1)[0])
            # Signed image URLs may contain query strings; never send provider authorization.
            with httpx.Client(timeout=90,follow_redirects=False,trust_env=False) as c:
                with c.stream("GET",item["url"]) as response:
                    response.raise_for_status()
                    raw=bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw)>25*1024*1024:raise ValueError("Image too large")
            result.append({"b64_json":base64.b64encode(raw).decode()})
        else: raise ValueError("Invalid image result")
    return result
