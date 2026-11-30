"""Audit log endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..deps import get_current_admin, get_db
from ..models import Admin, Bot, EventLog
from ..serializers import serialize_log

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("")
def list_logs(
    bot_id: int | None = None,
    level: str = "",
    actor_type: str = "",
    search: str = "",
    page: int = 1,
    page_size: int = 40,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    page = max(1, page)
    page_size = max(1, min(page_size, 200))

    conditions = []
    if bot_id:
        conditions.append(EventLog.bot_id == bot_id)
    if level:
        conditions.append(EventLog.level == level)
    if actor_type:
        conditions.append(EventLog.actor_type == actor_type)
    if search.strip():
        term = f"%{search.strip()}%"
        conditions.append(
            or_(
                EventLog.message.ilike(term),
                EventLog.action.ilike(term),
                EventLog.actor_id.ilike(term),
            )
        )

    count_query = select(func.count(EventLog.id))
    data_query = select(EventLog, Bot.name).outerjoin(Bot, Bot.id == EventLog.bot_id)
    for condition in conditions:
        count_query = count_query.where(condition)
        data_query = data_query.where(condition)

    total = int(db.scalar(count_query) or 0)
    rows = db.execute(
        data_query.order_by(EventLog.created_at.desc(), EventLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    level_counts = {
        level_name: int(count)
        for level_name, count in db.execute(
            select(EventLog.level, func.count(EventLog.id)).group_by(EventLog.level)
        ).all()
    }

    return {
        "items": [serialize_log(entry, bot_name=bot_name) for entry, bot_name in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "level_counts": level_counts,
    }
