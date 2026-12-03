"""Core domain logic: ingest Telegram updates, queue replies, create outbound messages."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import AI_MAX_ATTEMPTS, OUTBOX_MAX_ATTEMPTS
from ..database import utcnow
from ..models import (
    AIJob,
    Bot,
    BotRuntime,
    ContextFile,
    Conversation,
    Message,
    OutboxMessage,
    ProcessedUpdate,
    Subscriber,
)
from ..security import decrypt_secret
from .ai import ai_is_configured
from .logs import log_event
from .usage import budget_state

UNSUPPORTED_LABELS = {
    "photo": "Photo",
    "document": "Document",
    "voice": "Voice message",
    "audio": "Audio",
    "video": "Video",
    "video_note": "Video note",
    "sticker": "Sticker",
    "animation": "Animation",
    "location": "Location",
    "contact": "Contact",
    "poll": "Poll",
    "dice": "Dice",
}


def ensure_runtime(db: Session, bot: Bot) -> BotRuntime:
    runtime = db.get(BotRuntime, bot.id)
    if runtime is None:
        runtime = BotRuntime(bot_id=bot.id)
        db.add(runtime)
        db.flush()
    return runtime


def get_context_files(db: Session, bot_id: int) -> list[ContextFile]:
    return list(
        db.scalars(
            select(ContextFile)
            .where(ContextFile.bot_id == bot_id)
            .order_by(ContextFile.created_at.asc(), ContextFile.id.asc())
        )
    )


def get_or_create_subscriber(db: Session, bot: Bot, chat: dict[str, Any], user: dict[str, Any]) -> Subscriber:
    telegram_id = int(chat.get("id") or user.get("id"))
    subscriber = db.scalar(
        select(Subscriber).where(
            Subscriber.bot_id == bot.id, Subscriber.telegram_id == telegram_id
        )
    )
    display_first = chat.get("first_name") or user.get("first_name") or ""
    display_last = chat.get("last_name") or user.get("last_name") or ""
    if chat.get("type") in ("group", "supergroup", "channel") and chat.get("title"):
        display_first = chat["title"]
        display_last = ""
    username = chat.get("username") or user.get("username")
    now = utcnow()

    if subscriber is None:
        subscriber = Subscriber(
            bot_id=bot.id,
            telegram_id=telegram_id,
            username=username,
            first_name=display_first,
            last_name=display_last,
            language_code=user.get("language_code"),
            first_seen_at=now,
            last_seen_at=now,
        )
        db.add(subscriber)
        db.flush()
        log_event(
            db,
            "subscriber.joined",
            bot_id=bot.id,
            actor_type="subscriber",
            actor_id=telegram_id,
            message=f"New subscriber: {display_first} {display_last}".strip(),
        )
    else:
        subscriber.username = username or subscriber.username
        subscriber.first_name = display_first or subscriber.first_name
        subscriber.last_name = display_last or subscriber.last_name
        subscriber.last_seen_at = now
    return subscriber


def get_or_create_conversation(db: Session, bot: Bot, subscriber: Subscriber) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.bot_id == bot.id,
            Conversation.subscriber_id == subscriber.id,
        )
    )
    if conversation is None:
        conversation = Conversation(bot_id=bot.id, subscriber_id=subscriber.id)
        db.add(conversation)
        db.flush()
    return conversation


def enqueue_ai_job(
    db: Session, bot: Bot, conversation: Conversation, message: Message
) -> AIJob | None:
    if not ai_is_configured(bot):
        message.status = "failed"
        message.error = "AI provider is not configured. Add a base URL and model in bot settings."
        conversation.needs_reply = True
        log_event(
            db,
            "ai.not_configured",
            level="warning",
            bot_id=bot.id,
            message="Inbound message left for manual reply: AI provider is not configured.",
            details={"conversation_id": conversation.id, "message_id": message.id},
        )
        return None

    existing = db.scalar(select(AIJob).where(AIJob.message_id == message.id))
    if existing is not None:
        return existing

    budget = budget_state(db, bot)
    if budget["exhausted"]:
        conversation.needs_reply = True
        message.error = "Daily AI budget exhausted. Reply manually or raise the limit in bot settings."
        log_event(
            db,
            "ai.budget_exhausted",
            level="warning",
            bot_id=bot.id,
            message=(
                f"Daily AI budget exhausted for '{bot.name}': "
                f"${budget['spent_today_usd']:.4f} of ${budget['budget_usd']:.2f}"
            ),
            details={
                "conversation_id": conversation.id,
                "message_id": message.id,
                "spent_today_usd": budget["spent_today_usd"],
                "budget_usd": budget["budget_usd"],
            },
        )
        return None

    job = AIJob(
        bot_id=bot.id,
        conversation_id=conversation.id,
        message_id=message.id,
        status="queued",
        max_attempts=AI_MAX_ATTEMPTS,
        available_at=utcnow(),
    )
    db.add(job)
    db.flush()
    return job


def create_outbound_message(
    db: Session,
    bot: Bot,
    conversation: Conversation,
    subscriber: Subscriber,
    text: str,
    *,
    sender: str = "bot",
    ai_generated: bool = False,
    meta: dict[str, Any] | None = None,
    reply_to: int | None = None,
    in_reply_to: int | None = None,
    mark_replied: bool = True,
) -> Message:
    now = utcnow()
    payload_meta = dict(meta or {})
    if in_reply_to is not None:
        payload_meta["in_reply_to"] = in_reply_to
    message = Message(
        bot_id=bot.id,
        conversation_id=conversation.id,
        subscriber_id=subscriber.id,
        direction="outbound",
        sender=sender,
        text=text,
        status="queued",
        ai_generated=ai_generated,
        meta=payload_meta,
        created_at=now,
    )
    db.add(message)
    db.flush()

    db.add(
        OutboxMessage(
            bot_id=bot.id,
            conversation_id=conversation.id,
            message_id=message.id,
            chat_id=subscriber.telegram_id,
            text=text,
            status="queued",
            max_attempts=OUTBOX_MAX_ATTEMPTS,
            available_at=now,
        )
    )

    conversation.last_message_at = now
    if mark_replied and (in_reply_to is None or in_reply_to >= (conversation.last_inbound_message_id or 0)):
        conversation.needs_reply = False
    bot.last_activity_at = now
    return message


def cancel_pending_jobs(
    db: Session, conversation_id: int, reason: str = "Cancelled by an administrator"
) -> int:
    jobs = list(
        db.scalars(
            select(AIJob).where(
                AIJob.conversation_id == conversation_id,
                AIJob.status.in_(("queued", "processing")),
            )
        )
    )
    now = utcnow()
    for job in jobs:
        job.status = "cancelled"
        job.error = reason
        job.completed_at = now
        job.locked_by = None
        job.locked_at = None
    return len(jobs)


def reset_conversation_context(db: Session, conversation: Conversation) -> None:
    conversation.context_reset_at = utcnow()
    conversation.needs_reply = False
    cancel_pending_jobs(db, conversation.id, "Cancelled because the conversation was reset")


def _record_inbound(
    db: Session,
    bot: Bot,
    conversation: Conversation,
    subscriber: Subscriber,
    text: str,
    *,
    telegram_message_id: int | None,
) -> Message:
    now = utcnow()
    message = Message(
        bot_id=bot.id,
        conversation_id=conversation.id,
        subscriber_id=subscriber.id,
        direction="inbound",
        sender="user",
        text=text,
        status="received",
        telegram_message_id=telegram_message_id,
        created_at=now,
    )
    db.add(message)
    db.flush()

    subscriber.message_count = (subscriber.message_count or 0) + 1
    subscriber.last_message_at = now
    conversation.message_count = (conversation.message_count or 0) + 1
    conversation.last_message_at = now
    conversation.last_inbound_at = now
    conversation.last_inbound_message_id = message.id
    conversation.needs_reply = True
    bot.last_activity_at = now
    return message


def _send_system_reply(
    db: Session,
    bot: Bot,
    conversation: Conversation,
    subscriber: Subscriber,
    text: str,
    *,
    in_reply_to: int | None = None,
) -> Message:
    return create_outbound_message(
        db, bot, conversation, subscriber, text, sender="bot", in_reply_to=in_reply_to
    )


def process_update(db: Session, bot: Bot, update: dict[str, Any], source: str = "polling") -> str:
    """Persist one Telegram update. Returns duplicate|ignored|processed."""
    update_id = update.get("update_id")
    if update_id is None:
        return "ignored"

    exists = db.scalar(
        select(ProcessedUpdate.id).where(
            ProcessedUpdate.bot_id == bot.id,
            ProcessedUpdate.update_id == int(update_id),
        )
    )
    if exists:
        return "duplicate"

    try:
        with db.begin_nested():
            db.add(ProcessedUpdate(bot_id=bot.id, update_id=int(update_id)))
    except IntegrityError:
        return "duplicate"

    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        log_event(
            db,
            "telegram.update_ignored",
            bot_id=bot.id,
            details={"update_id": update_id, "source": source},
        )
        return "ignored"

    user = message.get("from") or {}
    chat = message.get("chat") or {}
    if not chat.get("id"):
        return "ignored"
    if user.get("is_bot"):
        return "ignored"

    subscriber = get_or_create_subscriber(db, bot, chat, user)
    conversation = get_or_create_conversation(db, bot, subscriber)
    telegram_message_id = message.get("message_id")

    text = (message.get("text") or message.get("caption") or "").strip()
    unsupported = ""
    if not text:
        for key, label in UNSUPPORTED_LABELS.items():
            if key in message:
                unsupported = label
                break
        if not unsupported:
            unsupported = "Unsupported message"
        text = f"[{unsupported}]"

    inbound = _record_inbound(
        db,
        bot,
        conversation,
        subscriber,
        text,
        telegram_message_id=telegram_message_id,
    )
    log_event(
        db,
        "message.received",
        bot_id=bot.id,
        actor_type="subscriber",
        actor_id=subscriber.telegram_id,
        message=text[:500],
        details={
            "message_id": inbound.id,
            "conversation_id": conversation.id,
            "telegram_message_id": telegram_message_id,
            "source": source,
        },
    )

    command = ""
    if text.startswith("/"):
        command = text.split()[0].lower().split("@")[0]

    if command == "/start":
        welcome = (bot.welcome_message or "").strip() or "Hi! How can I help you?"
        _send_system_reply(db, bot, conversation, subscriber, welcome, in_reply_to=inbound.id)
        log_event(
            db,
            "command.start",
            bot_id=bot.id,
            actor_type="subscriber",
            actor_id=subscriber.telegram_id,
            message="Sent welcome message",
        )
        return "processed"

    if command == "/help":
        help_text = (bot.help_message or "").strip() or (
            "Send me a text message and I'll reply. Use /reset to clear the conversation."
        )
        _send_system_reply(db, bot, conversation, subscriber, help_text, in_reply_to=inbound.id)
        log_event(
            db,
            "command.help",
            bot_id=bot.id,
            actor_type="subscriber",
            actor_id=subscriber.telegram_id,
            message="Sent help message",
        )
        return "processed"

    if command == "/reset":
        reset_conversation_context(db, conversation)
        _send_system_reply(
            db,
            bot,
            conversation,
            subscriber,
            "Conversation history cleared. Let's start fresh!",
            in_reply_to=inbound.id,
        )
        log_event(
            db,
            "command.reset",
            bot_id=bot.id,
            actor_type="subscriber",
            actor_id=subscriber.telegram_id,
            message="Conversation context reset",
        )
        return "processed"

    if unsupported:
        _send_system_reply(
            db,
            bot,
            conversation,
            subscriber,
            f"I can only process text messages right now. ({unsupported} received)",
            in_reply_to=inbound.id,
        )
        log_event(
            db,
            "message.unsupported",
            level="warning",
            bot_id=bot.id,
            actor_type="subscriber",
            actor_id=subscriber.telegram_id,
            message=f"Unsupported message type: {unsupported}",
            details={"message_id": inbound.id},
        )
        return "processed"

    enqueue_ai_job(db, bot, conversation, inbound)
    return "processed"


def mark_outbound_sent(
    db: Session,
    outbox: OutboxMessage,
    telegram_message_id: int | None,
    *,
    actor_type: str = "bot",
) -> None:
    now = utcnow()
    outbox.status = "sent"
    outbox.sent_at = now
    outbox.locked_by = None
    outbox.locked_at = None
    outbox.error = ""

    message = db.get(Message, outbox.message_id)
    if message is not None:
        message.status = "sent"
        message.sent_at = now
        message.telegram_message_id = telegram_message_id
        message.error = ""

    conversation = db.get(Conversation, outbox.conversation_id)
    if conversation is not None:
        conversation.last_outbound_at = now
        meta = (message.meta or {}) if message is not None else {}
        if not meta.get("broadcast"):
            in_reply_to = meta.get("in_reply_to")
            if in_reply_to is None or in_reply_to >= (conversation.last_inbound_message_id or 0):
                conversation.needs_reply = False

    bot = db.get(Bot, outbox.bot_id)
    if bot is not None:
        bot.last_activity_at = now

    log_event(
        db,
        "message.sent",
        bot_id=outbox.bot_id,
        actor_type=actor_type,
        actor_id=str(message.sender) if message else None,
        message=(outbox.text or "")[:300],
        details={
            "message_id": outbox.message_id,
            "conversation_id": outbox.conversation_id,
            "telegram_message_id": telegram_message_id,
        },
    )


def mark_outbound_failed(
    db: Session, outbox: OutboxMessage, error: str, *, permanent: bool
) -> None:
    now = utcnow()
    message = db.get(Message, outbox.message_id)
    conversation = db.get(Conversation, outbox.conversation_id)
    if permanent:
        outbox.status = "failed"
        outbox.error = error[:2000]
        outbox.locked_by = None
        outbox.locked_at = None
        if message is not None:
            message.status = "failed"
            message.error = error[:2000]
        if conversation is not None:
            meta = (message.meta or {}) if message is not None else {}
            if not meta.get("broadcast"):
                conversation.needs_reply = True
        log_event(
            db,
            "message.send_failed",
            level="error",
            bot_id=outbox.bot_id,
            message=f"Failed to send message: {error}",
            details={"message_id": outbox.message_id, "conversation_id": outbox.conversation_id},
        )
    else:
        outbox.error = error[:2000]
        outbox.locked_by = None
        outbox.locked_at = None


def mark_job_failed(
    db: Session, job: AIJob, error: str, *, retry: bool
) -> None:
    now = utcnow()
    job.error = error[:4000]
    job.locked_by = None
    job.locked_at = None
    message = db.get(Message, job.message_id)
    if retry:
        job.status = "queued"
        delay = min(120, 5 * (2 ** max(0, job.attempts - 1)))
        job.available_at = now + timedelta(seconds=delay)
        log_event(
            db,
            "ai.retry_scheduled",
            level="warning",
            bot_id=job.bot_id,
            message=f"AI reply failed, retry in {delay}s: {error}",
            details={"job_id": job.id, "attempt": job.attempts, "max_attempts": job.max_attempts},
        )
    else:
        job.status = "failed"
        job.completed_at = now
        if message is not None:
            message.status = "failed"
            message.error = error[:2000]
        conversation = db.get(Conversation, job.conversation_id)
        if conversation is not None:
            conversation.needs_reply = True
        log_event(
            db,
            "ai.failed",
            level="error",
            bot_id=job.bot_id,
            message=f"AI reply failed permanently: {error}",
            details={"job_id": job.id, "message_id": job.message_id},
        )


def build_history(db: Session, bot: Bot, conversation: Conversation, before_message_id: int) -> list[dict[str, str]]:
    """Return recent conversation messages in chronological order."""
    limit = max(0, min(bot.history_limit or 0, 100))
    if limit == 0:
        return []
    query = (
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.id < before_message_id,
            Message.direction.in_(("inbound", "outbound")),
        )
        .order_by(Message.id.desc())
        .limit(limit)
    )
    if conversation.context_reset_at is not None:
        query = query.where(Message.created_at >= conversation.context_reset_at)
    rows = list(db.scalars(query))
    rows.reverse()

    history: list[dict[str, str]] = []
    for row in rows:
        if row.direction == "outbound" and row.status not in ("sent", "queued"):
            continue
        if not row.text:
            continue
        history.append(
            {
                "role": "user" if row.direction == "inbound" else "assistant",
                "content": row.text,
            }
        )
    return history


def bot_token(bot: Bot) -> str:
    return decrypt_secret(bot.token_encrypted)
