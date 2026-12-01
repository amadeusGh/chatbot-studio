"""Conversations, subscribers and manual admin replies."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from ..database import utcnow
from ..deps import get_current_admin, get_db
from ..models import AIJob, Admin, Bot, Conversation, ConversationTag, ConversationTagMap, Message, Subscriber
from ..schemas import AdminMessageIn, ConversationUpdateIn
from ..serializers import (
    serialize_conversation,
    serialize_message,
    serialize_subscriber,
    serialize_tag,
)
from ..services.ai import ai_is_configured
from ..services.handling import (
    cancel_pending_jobs,
    create_outbound_message,
    get_context_files,
)
from ..services.logs import log_event

router = APIRouter(prefix="/api", tags=["conversations"])


def _conversation(db: Session, conversation_id: int) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def _pending_job(db: Session, conversation_id: int) -> AIJob | None:
    return db.scalar(
        select(AIJob)
        .where(
            AIJob.conversation_id == conversation_id,
            AIJob.status.in_(("queued", "processing")),
        )
        .order_by(AIJob.id.desc())
        .limit(1)
    )


def _latest_message(db: Session, conversation_id: int) -> Message | None:
    return db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id.desc())
        .limit(1)
    )


@router.get("/bots/{bot_id}/conversations")
def list_conversations(
    bot_id: int,
    search: str = "",
    filter: str = "all",
    page: int = 1,
    page_size: int = 30,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    bot = db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")

    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    conditions = [Conversation.bot_id == bot_id]
    if filter == "needs_reply":
        conditions.append(Conversation.needs_reply.is_(True))
        conditions.append(Conversation.is_archived.is_(False))
    elif filter == "archived":
        conditions.append(Conversation.is_archived.is_(True))
    else:
        conditions.append(Conversation.is_archived.is_(False))

    if search.strip():
        term = f"%{search.strip()}%"
        message_match = (
            select(Message.id)
            .where(
                Message.conversation_id == Conversation.id,
                Message.text.ilike(term),
            )
            .exists()
        )
        conditions.append(
            or_(
                Subscriber.first_name.ilike(term),
                Subscriber.last_name.ilike(term),
                Subscriber.username.ilike(term),
                message_match,
            )
        )

    base = select(Conversation, Subscriber).join(
        Subscriber, Subscriber.id == Conversation.subscriber_id
    )
    for condition in conditions:
        base = base.where(condition)

    total = int(
        db.scalar(
            select(func.count())
            .select_from(Conversation)
            .join(Subscriber, Subscriber.id == Conversation.subscriber_id)
            .where(*conditions)
        )
        or 0
    )

    order = (
        Conversation.last_inbound_at.desc()
        if filter == "needs_reply"
        else func.coalesce(Conversation.last_message_at, Conversation.created_at).desc()
    )
    rows = db.execute(
        base.order_by(order, Conversation.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    conversation_ids = [conversation.id for conversation, _sub in rows]
    last_messages: dict[int, Message] = {}
    if conversation_ids:
        subquery = (
            select(Message.conversation_id, func.max(Message.id).label("max_id"))
            .where(Message.conversation_id.in_(conversation_ids))
            .group_by(Message.conversation_id)
            .subquery()
        )
        for message in db.scalars(
            select(Message).join(subquery, Message.id == subquery.c.max_id)
        ):
            last_messages[message.conversation_id] = message

    pending: dict[int, AIJob] = {}
    if conversation_ids:
        for job in db.scalars(
            select(AIJob).where(
                AIJob.conversation_id.in_(conversation_ids),
                AIJob.status.in_(("queued", "processing")),
            )
        ):
            pending[job.conversation_id] = job

    # Load tags for conversations
    tags_map: dict[int, list[ConversationTag]] = {}
    if conversation_ids:
        from sqlalchemy.orm import joinedload
        tag_rows = db.execute(
            select(ConversationTagMap, ConversationTag)
            .join(ConversationTag, ConversationTag.id == ConversationTagMap.tag_id)
            .where(ConversationTagMap.conversation_id.in_(conversation_ids))
        ).all()
        for mapping, tag in tag_rows:
            tags_map.setdefault(mapping.conversation_id, []).append(tag)

    return {
        "items": [
            serialize_conversation(
                conversation,
                subscriber,
                bot=bot,
                last_message=last_messages.get(conversation.id),
                pending_job=pending.get(conversation.id),
                tags=tags_map.get(conversation.id, []),
            )
            for conversation, subscriber in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "bot": {
            "id": bot.id,
            "name": bot.name,
            "status": bot.status,
            "ai_configured": ai_is_configured(bot),
        },
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: int,
    before_id: int | None = None,
    after_id: int | None = None,
    limit: int = 60,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    conversation = _conversation(db, conversation_id)
    subscriber = db.get(Subscriber, conversation.subscriber_id)
    bot = db.get(Bot, conversation.bot_id)
    if subscriber is None or bot is None:
        raise HTTPException(status_code=404, detail="Conversation data is missing")

    limit = max(10, min(limit, 200))
    if after_id is not None:
        rows = list(
            db.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation.id,
                    Message.id > after_id,
                )
                .order_by(Message.id.asc())
                .limit(limit)
            )
        )
        has_more = False
    else:
        query = select(Message).where(Message.conversation_id == conversation.id)
        if before_id:
            query = query.where(Message.id < before_id)
        rows = list(db.scalars(query.order_by(Message.id.desc()).limit(limit + 1)))
        has_more = len(rows) > limit
        rows = rows[:limit]
        rows.reverse()

    # Load tags for this conversation
    conv_tags = db.execute(
        select(ConversationTag)
        .join(ConversationTagMap, ConversationTag.id == ConversationTagMap.tag_id)
        .where(ConversationTagMap.conversation_id == conversation.id)
    ).scalars().all()

    return {
        "conversation": serialize_conversation(
            conversation,
            subscriber,
            bot=bot,
            last_message=rows[-1] if rows else None,
            pending_job=_pending_job(db, conversation.id),
            tags=conv_tags,
        ),
        "messages": [serialize_message(message) for message in rows],
        "has_more": has_more,
        "context_files": len(get_context_files(db, bot.id)),
        "ai_configured": ai_is_configured(bot),
    }


@router.post("/conversations/{conversation_id}/messages")
def send_admin_message(
    conversation_id: int,
    payload: AdminMessageIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    conversation = _conversation(db, conversation_id)
    subscriber = db.get(Subscriber, conversation.subscriber_id)
    bot = db.get(Bot, conversation.bot_id)
    if subscriber is None or bot is None:
        raise HTTPException(status_code=404, detail="Conversation data is missing")
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    cancelled = cancel_pending_jobs(
        db, conversation.id, "Cancelled because an administrator replied"
    )
    message = create_outbound_message(
        db,
        bot,
        conversation,
        subscriber,
        text,
        sender="admin",
        in_reply_to=conversation.last_inbound_message_id,
        meta={"admin_id": admin.id, "cancelled_jobs": cancelled},
    )
    conversation.is_archived = False
    log_event(
        db,
        "admin.reply_queued",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Admin reply queued to {subscriber.first_name or subscriber.telegram_id}",
        details={
            "conversation_id": conversation.id,
            "message_id": message.id,
            "cancelled_jobs": cancelled,
        },
    )
    db.commit()
    return {
        "message": serialize_message(message),
        "conversation": serialize_conversation(
            conversation, subscriber, bot=bot, last_message=message
        ),
    }


@router.post("/conversations/{conversation_id}/retry-ai")
def retry_ai(
    conversation_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    conversation = _conversation(db, conversation_id)
    bot = db.get(Bot, conversation.bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    if not ai_is_configured(bot):
        raise HTTPException(
            status_code=400,
            detail="AI provider is not configured for this bot. Configure it first or reply manually.",
        )

    inbound = db.scalar(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == "inbound",
        )
        .order_by(Message.id.desc())
        .limit(1)
    )
    if inbound is None:
        raise HTTPException(status_code=400, detail="There is no user message to answer")

    answered = db.scalar(
        select(Message.id)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == "outbound",
            Message.created_at > inbound.created_at,
            Message.status.in_(("queued", "sent")),
        )
        .limit(1)
    )
    if answered:
        raise HTTPException(
            status_code=400, detail="This message already has a reply"
        )

    job = db.scalar(select(AIJob).where(AIJob.message_id == inbound.id))
    if job is not None and job.status in ("queued", "processing"):
        raise HTTPException(status_code=409, detail="An AI reply is already in progress")

    now = utcnow()
    if job is None:
        job = AIJob(
            bot_id=bot.id,
            conversation_id=conversation.id,
            message_id=inbound.id,
            status="queued",
            max_attempts=3,
            available_at=now,
        )
        db.add(job)
    else:
        job.status = "queued"
        job.attempts = 0
        job.error = ""
        job.available_at = now
        job.completed_at = None
        job.locked_by = None
        job.locked_at = None
        job.response_message_id = None
        job.latency_ms = None
    inbound.status = "received"
    inbound.error = ""
    conversation.needs_reply = True
    db.flush()
    log_event(
        db,
        "admin.ai_retry",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message="AI reply retry requested",
        details={"conversation_id": conversation.id, "job_id": job.id},
    )
    db.commit()
    return {"ok": True, "job_id": job.id, "status": job.status}


@router.post("/conversations/{conversation_id}/resolve")
def resolve_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    conversation = _conversation(db, conversation_id)
    conversation.needs_reply = False
    cancelled = cancel_pending_jobs(
        db, conversation.id, "Cancelled because the conversation was marked resolved"
    )
    log_event(
        db,
        "admin.conversation_resolved",
        bot_id=conversation.bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message="Conversation marked as resolved",
        details={"conversation_id": conversation.id, "cancelled_jobs": cancelled},
    )
    db.commit()
    subscriber = db.get(Subscriber, conversation.subscriber_id)
    bot = db.get(Bot, conversation.bot_id)
    return {
        "ok": True,
        "conversation": serialize_conversation(
            conversation,
            subscriber,
            bot=bot,
            last_message=_latest_message(db, conversation.id),
        )
        if subscriber and bot
        else None,
    }


@router.patch("/conversations/{conversation_id}")
def update_conversation(
    conversation_id: int,
    payload: ConversationUpdateIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    conversation = _conversation(db, conversation_id)
    if payload.is_archived is not None:
        conversation.is_archived = payload.is_archived
        log_event(
            db,
            "admin.conversation_archived" if payload.is_archived else "admin.conversation_unarchived",
            bot_id=conversation.bot_id,
            actor_type="admin",
            actor_id=admin.id,
            message="Conversation "
            + ("archived" if payload.is_archived else "restored"),
            details={"conversation_id": conversation.id},
        )
    db.commit()
    subscriber = db.get(Subscriber, conversation.subscriber_id)
    bot = db.get(Bot, conversation.bot_id)
    return {
        "ok": True,
        "conversation": serialize_conversation(
            conversation,
            subscriber,
            bot=bot,
            last_message=_latest_message(db, conversation.id),
        )
        if subscriber and bot
        else None,
    }


@router.get("/subscribers/{subscriber_id}")
def get_subscriber(
    subscriber_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    subscriber = db.get(Subscriber, subscriber_id)
    if subscriber is None:
        raise HTTPException(status_code=404, detail="Subscriber not found")
    conversation = db.scalar(
        select(Conversation).where(Conversation.subscriber_id == subscriber.id)
    )
    return {
        "subscriber": serialize_subscriber(subscriber),
        "conversation_id": conversation.id if conversation else None,
    }


@router.get("/bots/{bot_id}/messages/search")
def search_messages(
    bot_id: int,
    q: str = "",
    page: int = 1,
    page_size: int = 30,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    """Full-text search messages using FTS5."""
    bot = db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")

    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    if not q.strip():
        return {"items": [], "total": 0, "page": page, "page_size": page_size, "pages": 0}

    # Use FTS5 MATCH query
    fts_query = f'"{q.strip()}"'
    try:
        total = db.scalar(
            text(
                "SELECT count(*) FROM message_search WHERE message_search MATCH :q AND bot_id = :bot_id"
            ),
            {"q": fts_query, "bot_id": bot_id},
        ) or 0
    except Exception:
        # Fallback to LIKE if FTS fails
        total = db.scalar(
            select(func.count(Message.id)).where(
                Message.bot_id == bot_id,
                Message.text.ilike(f"%{q.strip()}%"),
            )
        ) or 0

    try:
        rows = db.execute(
            text(
                """
                SELECT ms.message_id, ms.bot_id, ms.conversation_id, ms.text, ms.sender, ms.created_at
                FROM message_search ms
                WHERE ms MATCH :q AND ms.bot_id = :bot_id
                ORDER BY ms.created_at DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            {"q": fts_query, "bot_id": bot_id, "limit": page_size, "offset": (page - 1) * page_size},
        ).all()
    except Exception:
        rows = db.execute(
            select(Message).where(
                Message.bot_id == bot_id,
                Message.text.ilike(f"%{q.strip()}%"),
            ).order_by(Message.created_at.desc()).limit(page_size).offset((page - 1) * page_size)
        ).scalars().all()

    # Get conversation and subscriber info for each message
    results = []
    for row in rows:
        msg_id = row.message_id if hasattr(row, 'message_id') else row.id
        message = db.get(Message, msg_id)
        if message:
            conv = db.get(Conversation, message.conversation_id)
            sub = db.get(Subscriber, message.subscriber_id) if conv else None
            results.append({
                "id": message.id,
                "text": message.text,
                "sender": message.sender,
                "direction": message.direction,
                "created_at": message.created_at.isoformat() + "Z" if message.created_at else None,
                "conversation": {
                    "id": conv.id if conv else None,
                    "subscriber": {
                        "id": sub.id if sub else None,
                        "name": f"{sub.first_name or ''} {sub.last_name or ''}".strip() or f"User {sub.telegram_id}" if sub else "Unknown",
                        "username": sub.username if sub else None,
                    } if conv else None,
                },
            })

    return {
        "items": results,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
    }
