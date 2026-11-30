"""Aggregated statistics used by the dashboard and bot pages."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import AIJob, Message, OutboxMessage

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def activity_series(db: Session, days: int = 14, bot_id: int | None = None) -> list[dict]:
    days = max(1, min(days, 90))
    start = (utcnow() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    query = (
        select(
            func.date(Message.created_at).label("day"),
            func.sum(case((Message.direction == "inbound", 1), else_=0)).label("inbound"),
            func.sum(case((Message.direction == "outbound", 1), else_=0)).label("outbound"),
        )
        .where(Message.created_at >= start)
        .group_by(func.date(Message.created_at))
    )
    if bot_id is not None:
        query = query.where(Message.bot_id == bot_id)
    rows = {str(day): (int(inbound or 0), int(outbound or 0)) for day, inbound, outbound in db.execute(query).all()}

    series: list[dict] = []
    for offset in range(days):
        current = start + timedelta(days=offset)
        key = current.strftime("%Y-%m-%d")
        inbound, outbound = rows.get(key, (0, 0))
        series.append(
            {
                "date": key,
                "label": current.strftime("%b %d"),
                "weekday": DAY_NAMES[current.weekday()],
                "inbound": inbound,
                "outbound": outbound,
                "total": inbound + outbound,
            }
        )
    return series


def bot_ai_stats(db: Session, bot_id: int, days: int = 7) -> dict:
    since = utcnow() - timedelta(days=days)
    rows = db.execute(
        select(AIJob.status, func.count(AIJob.id))
        .where(AIJob.bot_id == bot_id, AIJob.created_at >= since)
        .group_by(AIJob.status)
    ).all()
    counts = {status: int(count) for status, count in rows}
    done = counts.get("done", 0)
    failed = counts.get("failed", 0)
    total_finished = done + failed
    avg_latency = db.scalar(
        select(func.avg(AIJob.latency_ms)).where(
            AIJob.bot_id == bot_id,
            AIJob.created_at >= since,
            AIJob.latency_ms.is_not(None),
        )
    )
    return {
        "done": done,
        "failed": failed,
        "queued": counts.get("queued", 0) + counts.get("processing", 0),
        "cancelled": counts.get("cancelled", 0),
        "success_rate": round(done / total_finished * 100, 1) if total_finished else None,
        "avg_latency_ms": int(avg_latency) if avg_latency is not None else None,
    }


def outbox_stats(db: Session, bot_id: int | None = None) -> dict:
    query = select(OutboxMessage.status, func.count(OutboxMessage.id)).group_by(
        OutboxMessage.status
    )
    if bot_id is not None:
        query = query.where(OutboxMessage.bot_id == bot_id)
    return {status: int(count) for status, count in db.execute(query).all()}
