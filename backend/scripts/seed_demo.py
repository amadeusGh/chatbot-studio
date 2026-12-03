"""Seed a small, realistic demo dataset for UI previews.

Run from the project root:

    cd backend && python3 scripts/seed_demo.py

The script is a no-op when the database already contains bots. Demo bots use
placeholder Telegram and AI credentials: they are meant to make the admin panel
look alive (chats, context files, audit events), not to talk to real services.
The demo bot marked as running will report an authentication error once a worker
starts, because its Telegram token is fake.
"""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from sqlalchemy import select  # noqa: E402

from app.database import init_db, session_scope, utcnow  # noqa: E402
from app.models import (  # noqa: E402
    AIJob,
    Bot,
    ContextFile,
    Conversation,
    Message,
    Subscriber,
)
from app.security import encrypt_secret  # noqa: E402
from app.services.handling import ensure_runtime  # noqa: E402
from app.services.logs import log_event  # noqa: E402


def make_bot(db, *, name, username, description, status, desired, ai=True):
    bot = Bot(
        name=name,
        description=description,
        token_encrypted=encrypt_secret(f"123456:{username.upper()}"),
        telegram_username=username,
        telegram_name=name,
        launch_mode="polling",
        desired_state=desired,
        status=status,
        status_message="Long polling active" if status == "running" else "Stopped by administrator",
        ai_provider="openai",
        ai_base_url="https://api.openai.com/v1" if ai else "",
        ai_model="gpt-4o-mini" if ai else "",
        ai_api_key_encrypted=encrypt_secret("sk-demo-placeholder") if ai else "",
        ai_daily_budget_usd=5.0 if ai else 0.0,
        system_prompt=(
            "You are a friendly support assistant for Acme Outdoor. "
            "Answer briefly and use the reference material when relevant."
        ),
        welcome_message="Hi! I'm Acme's assistant. How can I help you today?",
        help_message="Ask about orders, shipping, returns or product care. Use /reset to start over.",
        webhook_secret=f"secret-{username}",
        started_at=utcnow() - timedelta(hours=2) if status == "running" else None,
        stopped_at=utcnow() - timedelta(hours=3) if status != "running" else None,
        last_activity_at=utcnow() - timedelta(minutes=7),
    )
    db.add(bot)
    db.flush()
    ensure_runtime(db, bot)
    log_event(
        db,
        "bot.created",
        bot_id=bot.id,
        actor_type="admin",
        actor_id="1",
        message=f"Bot '{bot.name}' created (polling mode)",
        details={"launch_mode": "polling"},
    )
    if status == "running":
        log_event(
            db,
            "bot.started",
            bot_id=bot.id,
            actor_type="admin",
            actor_id="1",
            message=f"Bot '{bot.name}' start requested (polling)",
            details={"launch_mode": "polling"},
        )
    return bot


def make_conversation(db, bot, *, telegram_id, first, last, username, messages, archived=False):
    subscriber = Subscriber(
        bot_id=bot.id,
        telegram_id=telegram_id,
        username=username,
        first_name=first,
        last_name=last,
        language_code="en",
        message_count=len(messages),
        first_seen_at=utcnow() - timedelta(days=6),
        last_seen_at=utcnow() - timedelta(minutes=20),
        last_message_at=utcnow() - timedelta(minutes=20),
    )
    db.add(subscriber)
    db.flush()
    conversation = Conversation(
        bot_id=bot.id,
        subscriber_id=subscriber.id,
        is_archived=archived,
        needs_reply=False,
        created_at=utcnow() - timedelta(days=6),
    )
    db.add(conversation)
    db.flush()

    last_inbound = None
    last_outbound = None
    for direction, sender, text, status, minutes_ago, ai_generated in messages:
        created = utcnow() - timedelta(minutes=minutes_ago)
        message = Message(
            bot_id=bot.id,
            conversation_id=conversation.id,
            subscriber_id=subscriber.id,
            direction=direction,
            sender=sender,
            text=text,
            status=status,
            ai_generated=ai_generated,
            created_at=created,
            sent_at=created if status == "sent" else None,
            telegram_message_id=10000 + len(text) if status == "sent" else None,
        )
        db.add(message)
        db.flush()
        if direction == "inbound":
            last_inbound = message
        else:
            last_outbound = message

    conversation.message_count = len(messages)
    conversation.last_message_at = utcnow() - timedelta(minutes=20)
    if last_inbound:
        conversation.last_inbound_at = last_inbound.created_at
        conversation.last_inbound_message_id = last_inbound.id
    if last_outbound:
        conversation.last_outbound_at = last_outbound.created_at
    conversation.needs_reply = bool(
        last_inbound and (not last_outbound or last_outbound.created_at < last_inbound.created_at)
    )
    return conversation


def make_usage_jobs(db, bot) -> None:
    """Create completed and failed AI runs so analytics has realistic history."""
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.bot_id == bot.id, Message.direction == "inbound")
            .order_by(Message.created_at.asc())
        )
    )
    for index, message in enumerate(messages):
        ai_reply = db.scalar(
            select(Message)
            .where(
                Message.conversation_id == message.conversation_id,
                Message.direction == "outbound",
                Message.ai_generated.is_(True),
                Message.created_at > message.created_at,
            )
            .limit(1)
        )
        conversation = db.get(Conversation, message.conversation_id)
        if ai_reply is None and not (conversation and conversation.needs_reply):
            continue
        prompt_tokens = 1600 + index * 430
        completion_tokens = 180 + index * 35
        completed = ai_reply is not None
        cost = round(
            prompt_tokens / 1_000_000 * 0.15
            + completion_tokens / 1_000_000 * 0.60,
            8,
        )
        job = AIJob(
            bot_id=bot.id,
            conversation_id=message.conversation_id,
            message_id=message.id,
            status="done" if completed else "failed",
            attempts=1,
            provider="openai",
            model="gpt-4o-mini",
            prompt_tokens=prompt_tokens if completed else None,
            completion_tokens=completion_tokens if completed else None,
            cost_usd=cost if completed else None,
            latency_ms=640 + index * 95 if completed else None,
            error_type="" if completed else ("rate_limit" if index % 2 else "timeout"),
            error="" if completed else "Provider temporarily unavailable",
            response_message_id=ai_reply.id if ai_reply is not None else None,
            created_at=message.created_at,
            completed_at=message.created_at + timedelta(seconds=2),
        )
        db.add(job)


def main() -> None:
    init_db()
    with session_scope() as db:
        if db.query(Bot).count():
            print("Database already has bots; skipping seed")
            return

        support = make_bot(
            db,
            name="Acme Support",
            username="acme_support_bot",
            description="Answers product, shipping and returns questions for Acme Outdoor.",
            status="running",
            desired="running",
        )

        db.add(
            ContextFile(
                bot_id=support.id,
                filename="shipping-and-returns.md",
                content=(
                    "# Shipping\n"
                    "We ship worldwide. Orders leave the warehouse within 2 business days. "
                    "Standard delivery takes 5-9 business days; express takes 2-4.\n\n"
                    "# Returns\n"
                    "Unused items can be returned within 30 days of delivery. Start a return from "
                    "the order page and we will email a prepaid label. Refunds are issued within "
                    "5 business days after the parcel arrives."
                ),
                char_count=390,
            )
        )

        make_conversation(
            db,
            support,
            telegram_id=1001,
            first="Alice",
            last="Johnson",
            username="alicej",
            messages=[
                ("inbound", "user", "Hi! Do you ship to Canada?", "received", 95, False),
                (
                    "outbound",
                    "bot",
                    "Yes — we ship worldwide, including Canada. Standard delivery usually takes 5-9 business days.",
                    "sent",
                    92,
                    True,
                ),
                ("inbound", "user", "Great. What is your return policy?", "received", 24, False),
            ],
        )

        make_conversation(
            db,
            support,
            telegram_id=1002,
            first="Bob",
            last="Martinez",
            username="bobm",
            messages=[
                ("inbound", "user", "My order arrived today, everything looks great!", "received", 1500, False),
                (
                    "outbound",
                    "admin",
                    "Wonderful — thanks for letting us know, Bob! Enjoy your hike.",
                    "sent",
                    1495,
                    False,
                ),
            ],
        )

        make_conversation(
            db,
            support,
            telegram_id=1003,
            first="Carol",
            last="Nguyen",
            username="caroln",
            archived=True,
            messages=[
                ("inbound", "user", "Do you have the trail jacket in green?", "received", 7200, False),
                (
                    "outbound",
                    "bot",
                    "The trail jacket is available in forest green, sizes S-XXL.",
                    "sent",
                    7190,
                    True,
                ),
            ],
        )

        sales = make_bot(
            db,
            name="Sales Copilot",
            username="acme_sales_bot",
            description="Drafts product recommendations for the sales team. Not launched yet.",
            status="stopped",
            desired="stopped",
            ai=False,
        )
        log_event(
            db,
            "bot.updated",
            bot_id=sales.id,
            actor_type="admin",
            actor_id="1",
            message="Bot 'Sales Copilot' settings updated",
            details={"fields": ["description", "system_prompt"]},
        )

        make_usage_jobs(db, support)

        log_event(
            db,
            "message.received",
            bot_id=support.id,
            actor_type="bot",
            actor_id=str(support.id),
            message="Message received from Alice Johnson",
            details={"conversation_id": 1},
        )
        log_event(
            db,
            "ai.reply_generated",
            bot_id=support.id,
            actor_type="bot",
            actor_id=str(support.id),
            message="AI reply generated in 812 ms (gpt-4o-mini)",
            details={"conversation_id": 1, "latency_ms": 812},
        )
        log_event(
            db,
            "admin.reply_queued",
            bot_id=support.id,
            actor_type="admin",
            actor_id="1",
            message="Admin reply queued to Bob Martinez",
            details={"conversation_id": 2},
        )
        log_event(
            db,
            "telegram.check_ok",
            bot_id=support.id,
            actor_type="admin",
            actor_id="1",
            message="Telegram connection verified as @acme_support_bot",
        )
        log_event(
            db,
            "webhook.register_failed",
            level="warning",
            bot_id=sales.id,
            actor_type="system",
            message="Webhook registration skipped because polling mode is active",
        )

        print(f"Seeded demo bots: {support.id}, {sales.id}")


if __name__ == "__main__":
    main()
