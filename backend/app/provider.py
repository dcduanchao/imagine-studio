import os, httpx
BASE = os.getenv("GATEWAY_URL", "https://duan0320-hf-spaces-openai-gateway.hf.space/v1").rstrip("/")
def client():
    token = os.getenv("HF_TOKEN", "")
    return httpx.Client(base_url=BASE+"/", headers={"X-HF-Token":token} if token else {}, timeout=360, follow_redirects=False, trust_env=False)
def models():
    with client() as c:
        r=c.get("models/detail"); r.raise_for_status()
        return r.json()["data"]
def generate(payload):
    with client() as c:
        r=c.post("images/generations",json={**payload,"response_format":"b64_json"})
        r.raise_for_status()
        return r.json()["data"]
