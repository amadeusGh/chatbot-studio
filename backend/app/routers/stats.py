"""Dashboard statistics endpoints."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..deps import get_current_admin, get_db
from ..models import (
    AIJob,
    Admin,
    Bot,
    Conversation,
    EventLog,
    Message,
    Subscriber,
)
from ..serializers import iso, serialize_bot, serialize_conversation, serialize_log
from ..services.stats import activity_series
from ..services.system import (
    bot_count_map,
    last_message_map,
    public_base_url,
    queue_stats,
    runtime_map,
    start_of_day,
    worker_is_online,
    worker_payload,
)
from ..services.usage import ai_usage_report

router = APIRouter(prefix="/api/stats", tags=["stats"])


def _scalar_int(db: Session, query) -> int:
    return int(db.scalar(query) or 0)


@router.get("/overview")
def overview(
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    now = utcnow()
    today = start_of_day()
    week_ago = now - timedelta(days=7)

    status_rows = db.execute(
        select(Bot.status, func.count(Bot.id)).group_by(Bot.status)
    ).all()
    by_status = {status: int(count) for status, count in status_rows}
    bots_total = sum(by_status.values())

    subscribers_total = _scalar_int(db, select(func.count(Subscriber.id)))
    subscribers_today = _scalar_int(
        db,
        select(func.count(Subscriber.id)).where(Subscriber.first_seen_at >= today),
    )
    subscribers_week = _scalar_int(
        db,
        select(func.count(Subscriber.id)).where(Subscriber.first_seen_at >= week_ago),
    )

    messages_total = _scalar_int(db, select(func.count(Message.id)))
    messages_today = _scalar_int(
        db, select(func.count(Message.id)).where(Message.created_at >= today)
    )
    inbound_today = _scalar_int(
        db,
        select(func.count(Message.id)).where(
            Message.created_at >= today, Message.direction == "inbound"
        ),
    )
    outbound_today = _scalar_int(
        db,
        select(func.count(Message.id)).where(
            Message.created_at >= today, Message.direction == "outbound"
        ),
    )
    messages_week = _scalar_int(
        db, select(func.count(Message.id)).where(Message.created_at >= week_ago)
    )

    conversations_total = _scalar_int(db, select(func.count(Conversation.id)))
    unanswered_total = _scalar_int(
        db,
        select(func.count(Conversation.id)).where(
            Conversation.needs_reply.is_(True), Conversation.is_archived.is_(False)
        ),
    )

    ai_rows = db.execute(
        select(AIJob.status, func.count(AIJob.id))
        .where(AIJob.created_at >= week_ago)
        .group_by(AIJob.status)
    ).all()
    ai_counts = {status: int(count) for status, count in ai_rows}
    ai_done = ai_counts.get("done", 0)
    ai_failed = ai_counts.get("failed", 0)
    ai_finished = ai_done + ai_failed
    avg_latency = db.scalar(
        select(func.avg(AIJob.latency_ms)).where(
            AIJob.created_at >= week_ago, AIJob.latency_ms.is_not(None)
        )
    )

    bots = list(
        db.scalars(
            select(Bot)
            .order_by(
                case((Bot.status == "running", 0), else_=1),
                func.coalesce(Bot.last_activity_at, Bot.created_at).desc(),
            )
            .limit(6)
        )
    )
    counts = bot_count_map(db, [bot.id for bot in bots])
    runtimes = runtime_map(db, [bot.id for bot in bots])
    online = worker_is_online(db)
    base_url = public_base_url(db)

    unanswered_rows = db.execute(
        select(Conversation, Subscriber, Bot)
        .join(Subscriber, Subscriber.id == Conversation.subscriber_id)
        .join(Bot, Bot.id == Conversation.bot_id)
        .where(Conversation.needs_reply.is_(True), Conversation.is_archived.is_(False))
        .order_by(Conversation.last_inbound_at.desc())
        .limit(8)
    ).all()
    last_messages = last_message_map(db, [row[0].id for row in unanswered_rows])

    recent_rows = db.execute(
        select(EventLog, Bot.name)
        .outerjoin(Bot, Bot.id == EventLog.bot_id)
        .order_by(EventLog.created_at.desc(), EventLog.id.desc())
        .limit(10)
    ).all()

    return {
        "bots": {
            "total": bots_total,
            "running": by_status.get("running", 0),
            "starting": by_status.get("starting", 0),
            "stopped": by_status.get("stopped", 0),
            "error": by_status.get("error", 0),
            "draft": by_status.get("draft", 0),
        },
        "subscribers": {
            "total": subscribers_total,
            "today": subscribers_today,
            "week": subscribers_week,
        },
        "messages": {
            "total": messages_total,
            "today": messages_today,
            "inbound_today": inbound_today,
            "outbound_today": outbound_today,
            "week": messages_week,
        },
        "conversations": {
            "total": conversations_total,
            "unanswered": unanswered_total,
        },
        "ai": {
            "done_7d": ai_done,
            "failed_7d": ai_failed,
            "success_rate": round(ai_done / ai_finished * 100, 1) if ai_finished else None,
            "avg_latency_ms": int(avg_latency) if avg_latency is not None else None,
        },
        "queue": queue_stats(db),
        "worker": worker_payload(db),
        "series": activity_series(db, days=14),
        "bots_list": [
            serialize_bot(
                bot,
                counts=counts.get(bot.id, {}),
                runtime=runtimes.get(bot.id),
                public_base_url=base_url,
                worker_online=online,
            )
            for bot in bots
        ],
        "unanswered": [
            serialize_conversation(
                conversation,
                subscriber,
                bot=bot,
                last_message=last_messages.get(conversation.id),
            )
            for conversation, subscriber, bot in unanswered_rows
        ],
        "recent_events": [
            serialize_log(entry, bot_name=bot_name) for entry, bot_name in recent_rows
        ],
        "generated_at": iso(now),
    }


@router.get("/activity")
def activity(
    days: int = 30,
    bot_id: int | None = None,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    return {"items": activity_series(db, days=days, bot_id=bot_id), "days": days}


@router.get("/ai-usage")
def ai_usage(
    days: int = 7,
    bot_id: int | None = None,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    return ai_usage_report(db, days=days, bot_id=bot_id)
