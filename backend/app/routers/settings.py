"""Global settings, worker status and maintenance endpoints."""
from __future__ import annotations

import os
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import DB_PATH
from ..database import utcnow
from ..deps import get_current_admin, get_db
from ..models import (
    AIJob,
    Admin,
    Bot,
    BotRuntime,
    Conversation,
    EventLog,
    Message,
    ProcessedUpdate,
    Subscriber,
)
from ..schemas import AIPricingIn, MaintenanceIn, SettingsIn
from ..serializers import iso
from ..services.logs import log_event
from ..services.system import (
    get_setting,
    public_base_url,
    queue_stats,
    set_setting,
    worker_payload,
)
from ..services.usage import pricing_items, save_pricing

router = APIRouter(prefix="/api/settings", tags=["settings"])

APP_VERSION = "1.0.0"


def _settings_payload(db: Session, admin: Admin) -> dict:
    db_size = os.path.getsize(DB_PATH) if DB_PATH.exists() else 0
    counts = {
        "bots": int(db.scalar(select(func.count(Bot.id))) or 0),
        "subscribers": int(db.scalar(select(func.count(Subscriber.id))) or 0),
        "conversations": int(db.scalar(select(func.count(Conversation.id))) or 0),
        "messages": int(db.scalar(select(func.count(Message.id))) or 0),
        "events": int(db.scalar(select(func.count(EventLog.id))) or 0),
        "ai_jobs": int(db.scalar(select(func.count(AIJob.id))) or 0),
    }
    base = public_base_url(db)
    return {
        "public_base_url": base,
        "default_ai_base_url": get_setting(db, "default_ai_base_url", "https://api.openai.com/v1"),
        "ai_pricing": pricing_items(db),
        "webhook_path_template": "/api/webhooks/telegram/{bot_id}/{secret}",
        "worker": worker_payload(db),
        "queue": queue_stats(db),
        "system": {
            "version": APP_VERSION,
            "database": "SQLite (WAL)",
            "db_size_bytes": db_size,
            "server_time": iso(utcnow()),
        },
        "counts": counts,
        "admin": {
            "id": admin.id,
            "username": admin.username,
            "display_name": admin.display_name,
            "last_login_at": iso(admin.last_login_at),
        },
    }


@router.get("")
def get_settings(
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    return _settings_payload(db, admin)


@router.put("")
def update_settings(
    payload: SettingsIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    base = payload.public_base_url.strip().rstrip("/")
    if base and not (base.startswith("http://") or base.startswith("https://")):
        raise HTTPException(
            status_code=400, detail="Public base URL must start with http:// or https://"
        )
    previous = public_base_url(db)
    set_setting(db, "public_base_url", base)
    set_setting(
        db,
        "default_ai_base_url",
        payload.default_ai_base_url.strip() or "https://api.openai.com/v1",
    )

    if base != previous:
        # Running webhook bots must be re-registered with the new host.
        for bot in db.scalars(select(Bot).where(Bot.launch_mode == "webhook")):
            runtime = db.get(BotRuntime, bot.id)
            if runtime is not None:
                runtime.webhook_registered = False
            if bot.desired_state == "running":
                bot.status = "starting"
                bot.status_message = "Public base URL changed; re-registering webhook..."

    log_event(
        db,
        "settings.updated",
        actor_type="admin",
        actor_id=admin.id,
        message="Global settings updated",
        details={"public_base_url": base},
    )
    db.commit()
    return _settings_payload(db, admin)


@router.put("/ai-pricing")
def update_ai_pricing(
    payload: AIPricingIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    items = save_pricing(db, payload.items)
    log_event(
        db,
        "settings.ai_pricing_updated",
        actor_type="admin",
        actor_id=admin.id,
        message=f"AI model pricing updated ({len(items)} models)",
        details={"models": [item["model"] for item in items]},
    )
    db.commit()
    return {"items": items}


@router.post("/maintenance")
def maintenance(
    payload: MaintenanceIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    affected = 0
    now = utcnow()

    if payload.action == "cleanup_updates":
        cutoff = now - timedelta(days=payload.older_than_days)
        result = db.execute(delete(ProcessedUpdate).where(ProcessedUpdate.created_at < cutoff))
        affected = int(result.rowcount or 0)
        message = f"Removed {affected} processed Telegram update records older than {payload.older_than_days} days"
    elif payload.action == "cleanup_logs":
        days = max(7, payload.older_than_days)
        cutoff = now - timedelta(days=days)
        result = db.execute(delete(EventLog).where(EventLog.created_at < cutoff))
        affected = int(result.rowcount or 0)
        message = f"Removed {affected} audit events older than {days} days"
    elif payload.action == "requeue_failed_jobs":
        jobs = list(
            db.scalars(
                select(AIJob).where(AIJob.status == "failed").limit(100)
            )
        )
        for job in jobs:
            job.status = "queued"
            job.attempts = 0
            job.error = ""
            job.available_at = now
            job.completed_at = None
            job.locked_by = None
            job.locked_at = None
            message_row = db.get(Message, job.message_id)
            if message_row is not None:
                message_row.status = "received"
                message_row.error = ""
            conversation = db.get(Conversation, job.conversation_id)
            if conversation is not None:
                conversation.needs_reply = True
        affected = len(jobs)
        message = f"Re-queued {affected} failed AI jobs"
    else:
        raise HTTPException(status_code=400, detail="Unknown maintenance action")

    log_event(
        db,
        "settings.maintenance",
        actor_type="admin",
        actor_id=admin.id,
        message=message,
        details={"action": payload.action, "affected": affected},
    )
    db.commit()
    return {"ok": True, "affected": affected, "message": message}
