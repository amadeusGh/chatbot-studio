"""System settings, worker heartbeat and aggregate counter helpers."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import (
    AIJob,
    AppSetting,
    Bot,
    BotRuntime,
    Conversation,
    EventLog,
    Message,
    OutboxMessage,
    Subscriber,
    WorkerState,
)
from ..serializers import iso

WORKER_STALE_SECONDS = 45


def get_setting(db: Session, key: str, default: str = "") -> str:
    setting = db.get(AppSetting, key)
    return setting.value if setting is not None else default


def set_setting(db: Session, key: str, value: str) -> None:
    setting = db.get(AppSetting, key)
    if setting is None:
        db.add(AppSetting(key=key, value=value))
    else:
        setting.value = value


def public_base_url(db: Session) -> str:
    return (get_setting(db, "public_base_url", "") or "").strip().rstrip("/")


def worker_state(db: Session) -> WorkerState | None:
    return db.get(WorkerState, 1)


def worker_is_online(db: Session) -> bool:
    state = worker_state(db)
    if state is None or state.status != "running":
        return False
    return (utcnow() - state.heartbeat_at).total_seconds() < WORKER_STALE_SECONDS


def worker_payload(db: Session) -> dict[str, Any]:
    state = worker_state(db)
    if state is None:
        return {
            "online": False,
            "status": "offline",
            "worker_id": None,
            "heartbeat_at": None,
            "started_at": None,
            "jobs_processed": 0,
            "messages_sent": 0,
            "last_error": "",
        }
    online = (
        state.status == "running"
        and (utcnow() - state.heartbeat_at).total_seconds() < WORKER_STALE_SECONDS
    )
    return {
        "online": online,
        "status": state.status if online else "offline",
        "worker_id": state.worker_id,
        "heartbeat_at": iso(state.heartbeat_at),
        "started_at": iso(state.started_at),
        "jobs_processed": state.jobs_processed,
        "messages_sent": state.messages_sent,
        "last_error": state.last_error,
    }


def start_of_day() -> datetime:
    now = utcnow()
    return datetime(now.year, now.month, now.day)


def bot_count_map(db: Session, bot_ids: Iterable[int] | None = None) -> dict[int, dict[str, int]]:
    ids = list(bot_ids) if bot_ids is not None else None
    today = start_of_day()
    result: dict[int, dict[str, int]] = {}

    def ensure(bot_id: int) -> dict[str, int]:
        return result.setdefault(
            bot_id,
            {
                "subscribers": 0,
                "conversations": 0,
                "unanswered": 0,
                "messages": 0,
                "messages_today": 0,
                "inbound_today": 0,
                "outbound_today": 0,
            },
        )

    sub_query = select(Subscriber.bot_id, func.count(Subscriber.id)).group_by(Subscriber.bot_id)
    conv_query = select(Conversation.bot_id, func.count(Conversation.id)).group_by(Conversation.bot_id)
    unread_query = (
        select(Conversation.bot_id, func.count(Conversation.id))
        .where(Conversation.needs_reply.is_(True))
        .group_by(Conversation.bot_id)
    )
    msg_query = select(Message.bot_id, func.count(Message.id)).group_by(Message.bot_id)
    today_query = (
        select(
            Message.bot_id,
            func.count(Message.id),
            func.sum(case((Message.direction == "inbound", 1), else_=0)),
            func.sum(case((Message.direction == "outbound", 1), else_=0)),
        )
        .where(Message.created_at >= today)
        .group_by(Message.bot_id)
    )

    for query, key in ((sub_query, "subscribers"), (conv_query, "conversations")):
        for bot_id, count in db.execute(query).all():
            if ids is None or bot_id in ids:
                ensure(bot_id)[key] = int(count)
    for bot_id, count in db.execute(unread_query).all():
        if ids is None or bot_id in ids:
            ensure(bot_id)["unanswered"] = int(count)
    for bot_id, count in db.execute(msg_query).all():
        if ids is None or bot_id in ids:
            ensure(bot_id)["messages"] = int(count)
    for bot_id, total, inbound, outbound in db.execute(today_query).all():
        if ids is None or bot_id in ids:
            row = ensure(bot_id)
            row["messages_today"] = int(total or 0)
            row["inbound_today"] = int(inbound or 0)
            row["outbound_today"] = int(outbound or 0)
    return result


def queue_stats(db: Session) -> dict[str, int]:
    def count_jobs(status: str) -> int:
        return int(
            db.scalar(select(func.count(AIJob.id)).where(AIJob.status == status)) or 0
        )

    def count_outbox(status: str) -> int:
        return int(
            db.scalar(
                select(func.count(OutboxMessage.id)).where(OutboxMessage.status == status)
            )
            or 0
        )

    since = utcnow() - timedelta(hours=24)
    failed_jobs = int(
        db.scalar(
            select(func.count(AIJob.id)).where(
                AIJob.status == "failed", AIJob.completed_at >= since
            )
        )
        or 0
    )
    return {
        "ai_queued": count_jobs("queued"),
        "ai_processing": count_jobs("processing"),
        "ai_failed_24h": failed_jobs,
        "outbox_queued": count_outbox("queued"),
        "outbox_failed": count_outbox("failed"),
    }


def runtime_map(db: Session, bot_ids: Iterable[int] | None = None) -> dict[int, BotRuntime]:
    query = select(BotRuntime)
    if bot_ids is not None:
        query = query.where(BotRuntime.bot_id.in_(list(bot_ids)))
    return {runtime.bot_id: runtime for runtime in db.scalars(query)}


def last_message_map(db: Session, conversation_ids: list[int]) -> dict[int, Message]:
    if not conversation_ids:
        return {}
    subquery = (
        select(
            Message.conversation_id,
            func.max(Message.id).label("max_id"),
        )
        .where(Message.conversation_id.in_(conversation_ids))
        .group_by(Message.conversation_id)
        .subquery()
    )
    rows = db.scalars(select(Message).join(subquery, Message.id == subquery.c.max_id))
    return {message.conversation_id: message for message in rows}


def recent_events(db: Session, limit: int = 8) -> list[EventLog]:
    return list(
        db.scalars(select(EventLog).order_by(EventLog.created_at.desc(), EventLog.id.desc()).limit(limit))
    )
