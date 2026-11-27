"""Bounded, single-line provider HTTP previews. Never log headers or binary images."""
import json
import logging
import os
import re
import secrets
import time
from urllib.parse import urlsplit

log = logging.getLogger("imagine.provider")
LIMIT = 2000
FIELD_LIMIT = 400
SENSITIVE = re.compile(r"token|api.?key|authorization|password|secret|credential|cookie|signature|b64|base64|image.?data", re.I)
URL = re.compile(r"https?://[^\s<>\"']+", re.I)
KEY_VALUE = re.compile(r'(?i)(["\x27]?(?:api[_ -]?key|access[_ -]?token|hf[_ -]?token|token|authorization|password|secret|cookie|signature)["\x27]?\s*[:=]\s*)(?:"[^"]*"|\x27[^\x27]*\x27|(?:Bearer\s+)?[^\s,;<>]+)')
TOKEN = re.compile(r"(?i)\b(?:hf_[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._~+/-]+=*)")
LONG_DATA = re.compile(r"[A-Za-z0-9+/=_-]{120,}")
def clip(value, limit):
    if len(value) <= limit:
        return value
    return value[:max(0, limit-30)] + f"...[truncated {len(value)} chars]"

def clean_text(value, token=""):
    if token:
        value = value.replace(token, "[REDACTED]")
    value = KEY_VALUE.sub(r"\1[REDACTED]", value)
    value = TOKEN.sub("[REDACTED]", value)
    value = URL.sub("[URL omitted]", value)
    value = LONG_DATA.sub("[long data omitted]", value)
    return clip(value, FIELD_LIMIT)

def scrub(value, token="", depth=0):
    if depth > 5:
        return "[nested omitted]"
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:20]:
            key = clean_text(str(k), token)
            if SENSITIVE.search(str(k)):
                out[key] = "[REDACTED]"
            elif str(k).lower() in ("url", "image", "images", "image_url", "mask"):
                out[key] = "[image/URL omitted]"
            else:
                out[key] = scrub(v, token, depth+1)
        if len(value) > 20:
            out["_omitted_fields"] = len(value)-20
        return out
    if isinstance(value, (list, tuple)):
        out = [scrub(v, token, depth+1) for v in value[:5]]
        if len(value)>5:
            out.append(f"[{len(value)-5} more items]")
        return out
    if isinstance(value, str):
        return clean_text(value, token)
    return value

def preview(value, token=""):
    return clip(json.dumps(scrub(value, token), ensure_ascii=False, default=lambda _: "[unsupported]"), LIMIT)

def endpoint(url, token=""):
    u = urlsplit(str(url))
    # Keep the host/path for diagnosis, but never query strings, credentials or fragments.
    value = f"{u.scheme}://{u.hostname or ''}{u.path}"
    if token:
        value = value.replace(token, "[REDACTED]")
    return clip(TOKEN.sub("[REDACTED]",value),400)

def response_preview(response, token=""):
    ctype = response.headers.get("content-type","").lower()
    # Avoid parsing huge base64 response bodies solely for logs.
    if len(response.content)>262144:
        return f"[body omitted: {len(response.content)} bytes]"
    if "json" in ctype or response.content.lstrip().startswith((b"{",b"[")):
        try:
            return preview(response.json(),token)
        except ValueError:
            pass
    if "text/" in ctype or "html" in ctype or "json" in ctype:
        return preview(response.text,token)
    return f"[binary/unknown body omitted: {len(response.content)} bytes]"

def request(client, method, path, *, params_preview=None, task_id=None, **kwargs):
    token = client.headers.get("Authorization","").removeprefix("Bearer ")
    call_id = secrets.token_hex(6)
    target = endpoint(client.base_url.join(path),token)
    enabled = os.getenv("PROVIDER_HTTP_LOG","1") != "0"
    start = time.monotonic()
    if enabled:
        log.warning("provider_request call=%s task=%s method=%s url=%s params=%s",call_id,task_id or "-",method,target,preview(params_preview,token))
    try:
        response=client.request(method,path,**kwargs)
    except Exception as exc:
        log.warning("provider_transport_error call=%s task=%s method=%s url=%s elapsed_ms=%d exception=%s",call_id,task_id or "-",method,target,int((time.monotonic()-start)*1000),type(exc).__name__)
        raise
    if enabled:
        log.warning("provider_response call=%s task=%s method=%s url=%s status=%s elapsed_ms=%d content_type=%s bytes=%d body=%s",call_id,task_id or "-",method,target,response.status_code,int((time.monotonic()-start)*1000),preview(response.headers.get("content-type",""),token),len(response.content),response_preview(response,token))
    return response
