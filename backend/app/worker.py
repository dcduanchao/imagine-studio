import os, base64, io, shutil
from pathlib import Path
from celery import Celery
from PIL import Image
from sqlalchemy import update
from .db import Session, Task, TaskInfo, TaskDiagnostic
from .diagnostics import diagnostic
from .provider import generate
celery = Celery("imagine",broker=os.environ["REDIS_URL"])
celery.conf.update(task_ignore_result=True,worker_prefetch_multiplier=1,task_time_limit=480)
ROOT=Path(os.getenv("STORAGE_DIR","/data/images"))
@celery.task
def execute(task_id):
    with Session.begin() as db:
        changed=db.execute(update(Task).where(Task.id==task_id,Task.status=="queued").values(status="running")).rowcount
        if not changed: return
        payload=db.get(Task,task_id).payload
    phase="read_references"
    try:
        folder=ROOT/"references"/task_id
        refs=[(folder/f"{i}.png").read_bytes() for i in range(payload.get("reference_count",0))]
        phase='upstream_edit' if refs else 'upstream_generate'
        items=generate(payload,refs,task_id=task_id)
        phase='save_images'
        if not 1<=len(items)<=4: raise ValueError("invalid result count")
        ROOT.mkdir(parents=True,exist_ok=True)
        names=[]
        for i,item in enumerate(items):
            raw=base64.b64decode(item["b64_json"],validate=True)
            if len(raw)>25*1024*1024: raise ValueError("image too large")
            name=f"{task_id}-{i}.png"
            with Image.open(io.BytesIO(raw)) as image:
                if image.width*image.height>32_000_000: raise ValueError("image too large")
                image.convert("RGB").save(ROOT/name)
            names.append(name)
        with Session.begin() as db:
            t=db.get(Task,task_id);t.status="completed";t.result=names
    except Exception as exc:
        detail=diagnostic(exc,phase,task_id)
        with Session.begin() as db:
            db.get(Task,task_id).status="failed"
            info=db.get(TaskInfo,task_id) or TaskInfo(task_id=task_id,favorites=[])
            info.error=detail['code']
            db.merge(TaskDiagnostic(task_id=task_id,detail=detail))
            db.add(info)
    finally:
        if payload.get("reference_count"):
            shutil.rmtree(ROOT/"references"/task_id,ignore_errors=True)
