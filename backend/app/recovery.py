"""Single-app startup recovery. Never automatically repeat an interrupted upstream call."""
import shutil
from sqlalchemy import select
from .db import Session,Task,TaskInfo
from .worker import execute,ROOT
def recover():
    with Session.begin() as db:
        running=list(db.scalars(select(Task).where(Task.status=="running")))
        for task in running:
            task.status="failed"
            info=db.get(TaskInfo,task.id) or TaskInfo(task_id=task.id,favorites=[])
            info.error="interrupted"
            db.add(info)
        queued=[t.id for t in db.scalars(select(Task).where(Task.status=="queued"))]
    for task in running:
        if task.payload.get("reference_count"):
            shutil.rmtree(ROOT/"references"/task.id,ignore_errors=True)
    # Duplicate Redis messages cannot run twice: worker claims queued -> running atomically.
    for task_id in queued:execute.delay(task_id)
