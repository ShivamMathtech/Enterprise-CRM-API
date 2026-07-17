from datetime import datetime, timezone
from celery import Celery
from sqlalchemy import select
from app.core.config import get_settings
from app.database import SessionLocal
from app.models.entities import Task, TaskStatus, AuditLog

settings = get_settings()
celery_app = Celery("crm_worker", broker=settings.redis_url or "memory://", backend=settings.redis_url or "cache+memory://")
celery_app.conf.beat_schedule = {
    "scan-overdue-tasks-hourly": {
        "task": "scan_overdue_tasks",
        "schedule": 3600.0,
    }
}


@celery_app.task(name="scan_overdue_tasks")
def scan_overdue_tasks():
    db = SessionLocal()
    try:
        overdue = db.scalars(
            select(Task).where(
                Task.due_at < datetime.now(timezone.utc),
                Task.status.notin_([TaskStatus.done, TaskStatus.cancelled]),
            )
        ).all()
        for task in overdue:
            db.add(
                AuditLog(
                    organization_id=task.organization_id,
                    actor_id=None,
                    action="task_overdue_detected",
                    entity_type="task",
                    entity_id=task.id,
                    details={"assigned_to": task.assigned_to},
                )
            )
        db.commit()
        return {"overdue_tasks": len(overdue)}
    finally:
        db.close()
