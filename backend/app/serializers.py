"""Response serializers shared by routers and the worker."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .models import (
    AIJob,
    Bot,
    BotRuntime,
    Campaign,
    CampaignRecipient,
    CannedResponse,
    ContextFile,
    Conversation,
    ConversationTag,
    EventLog,
    Message,
    Subscriber,
)
from .security import decrypt_secret, mask_secret
from .services.ai import ai_is_configured


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.isoformat(timespec="seconds") + "Z"
    return value.isoformat(timespec="seconds")


def bot_token_hint(bot: Bot) -> str:
    return mask_secret(decrypt_secret(bot.token_encrypted))


def ai_key_hint(bot: Bot) -> str:
    return mask_secret(decrypt_secret(bot.ai_api_key_encrypted))


def serialize_runtime(runtime: BotRuntime | None) -> dict[str, Any] | None:
    if runtime is None:
        return None
    return {
        "update_offset": runtime.update_offset,
        "webhook_registered": runtime.webhook_registered,
        "last_poll_at": iso(runtime.last_poll_at),
        "last_update_at": iso(runtime.last_update_at),
        "last_error": runtime.last_error,
        "last_error_at": iso(runtime.last_error_at),
        "consecutive_failures": runtime.consecutive_failures,
        "updated_at": iso(runtime.updated_at),
    }


def serialize_bot(
    bot: Bot,
    *,
    counts: dict[str, Any] | None = None,
    runtime: BotRuntime | None = None,
    public_base_url: str = "",
    worker_online: bool = False,
    detailed: bool = False,
    ai_spend_today_usd: float | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": bot.id,
        "name": bot.name,
        "description": bot.description,
        "launch_mode": bot.launch_mode,
        "desired_state": bot.desired_state,
        "status": bot.status,
        "status_message": bot.status_message,
        "telegram_username": bot.telegram_username,
        "telegram_name": bot.telegram_name,
        "ai_provider": bot.ai_provider,
        "ai_base_url": bot.ai_base_url,
        "ai_model": bot.ai_model,
        "ai_daily_budget_usd": round(float(bot.ai_daily_budget_usd or 0), 4),
        "ai_configured": ai_is_configured(bot),
        "has_token": bool(bot.token_encrypted),
        "token_hint": bot_token_hint(bot),
        "has_ai_key": bool(bot.ai_api_key_encrypted),
        "ai_key_hint": ai_key_hint(bot),
        "created_at": iso(bot.created_at),
        "updated_at": iso(bot.updated_at),
        "started_at": iso(bot.started_at),
        "stopped_at": iso(bot.stopped_at),
        "last_activity_at": iso(bot.last_activity_at),
        "runtime": serialize_runtime(runtime),
        "worker_online": worker_online,
    }
    data.update(counts or {})

    if detailed:
        data.update(
            {
                "ai_temperature": bot.ai_temperature,
                "ai_max_tokens": bot.ai_max_tokens,
                "ai_spend_today_usd": round(float(ai_spend_today_usd or 0), 6),
                "ai_budget_remaining_usd": (
                    round(
                        max(
                            0.0,
                            float(bot.ai_daily_budget_usd or 0)
                            - float(ai_spend_today_usd or 0),
                        ),
                        6,
                    )
                    if float(bot.ai_daily_budget_usd or 0) > 0
                    else None
                ),
                "ai_budget_exhausted": bool(
                    float(bot.ai_daily_budget_usd or 0) > 0
                    and float(ai_spend_today_usd or 0)
                    >= float(bot.ai_daily_budget_usd or 0)
                ),
                "system_prompt": bot.system_prompt,
                "welcome_message": bot.welcome_message,
                "help_message": bot.help_message,
                "history_limit": bot.history_limit,
                "context_max_chars": bot.context_max_chars,
                "webhook_secret": bot.webhook_secret,
                "webhook_url": (
                    f"{public_base_url.rstrip('/')}/api/webhooks/telegram/{bot.id}/{bot.webhook_secret}"
                    if public_base_url and bot.webhook_secret
                    else ""
                ),
            }
        )
    return data


def serialize_subscriber(subscriber: Subscriber) -> dict[str, Any]:
    name = " ".join(
        part for part in (subscriber.first_name, subscriber.last_name) if part
    ).strip()
    return {
        "id": subscriber.id,
        "telegram_id": subscriber.telegram_id,
        "name": name or (subscriber.username or f"User {subscriber.telegram_id}"),
        "username": subscriber.username,
        "first_name": subscriber.first_name,
        "last_name": subscriber.last_name,
        "language_code": subscriber.language_code,
        "is_blocked": subscriber.is_blocked,
        "message_count": subscriber.message_count,
        "first_seen_at": iso(subscriber.first_seen_at),
        "last_seen_at": iso(subscriber.last_seen_at),
        "last_message_at": iso(subscriber.last_message_at),
    }


def serialize_conversation(
    conversation: Conversation,
    subscriber: Subscriber,
    *,
    bot: Bot | None = None,
    last_message: Message | None = None,
    pending_job: AIJob | None = None,
    tags: list[ConversationTag] | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": conversation.id,
        "bot_id": conversation.bot_id,
        "needs_reply": conversation.needs_reply,
        "is_archived": conversation.is_archived,
        "message_count": conversation.message_count,
        "last_message_at": iso(conversation.last_message_at),
        "last_inbound_at": iso(conversation.last_inbound_at),
        "last_outbound_at": iso(conversation.last_outbound_at),
        "created_at": iso(conversation.created_at),
        "subscriber": serialize_subscriber(subscriber),
        "last_message": serialize_message(last_message) if last_message else None,
        "pending_job": (
            {
                "id": pending_job.id,
                "status": pending_job.status,
                "attempts": pending_job.attempts,
                "error": pending_job.error,
            }
            if pending_job
            else None
        ),
        "tags": [serialize_tag(t) for t in tags] if tags else [],
    }
    if bot is not None:
        data["bot"] = {
            "id": bot.id,
            "name": bot.name,
            "status": bot.status,
            "telegram_username": bot.telegram_username,
        }
    return data


def serialize_message(message: Message) -> dict[str, Any]:
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "direction": message.direction,
        "sender": message.sender,
        "text": message.text,
        "status": message.status,
        "error": message.error,
        "telegram_message_id": message.telegram_message_id,
        "ai_generated": message.ai_generated,
        "meta": message.meta or {},
        "created_at": iso(message.created_at),
        "sent_at": iso(message.sent_at),
    }


def serialize_log(entry: EventLog, *, bot_name: str | None = None) -> dict[str, Any]:
    data = {
        "id": entry.id,
        "bot_id": entry.bot_id,
        "actor_type": entry.actor_type,
        "actor_id": entry.actor_id,
        "action": entry.action,
        "level": entry.level,
        "message": entry.message,
        "details": entry.details or {},
        "created_at": iso(entry.created_at),
    }
    if bot_name is not None:
        data["bot_name"] = bot_name
    return data


def serialize_context_file(file: ContextFile, *, include_content: bool = True) -> dict[str, Any]:
    data = {
        "id": file.id,
        "bot_id": file.bot_id,
        "filename": file.filename,
        "char_count": file.char_count,
        "created_at": iso(file.created_at),
        "updated_at": iso(file.updated_at),
    }
    if include_content:
        data["content"] = file.content
    return data


def serialize_tag(tag: ConversationTag) -> dict[str, Any]:
    return {"id": tag.id, "name": tag.name, "color": tag.color}


def serialize_canned(canned: CannedResponse) -> dict[str, Any]:
    return {"id": canned.id, "title": canned.title, "text": canned.text}


def serialize_campaign(
    campaign: Campaign,
    *,
    bot_name: str | None = None,
    tag_name: str | None = None,
) -> dict[str, Any]:
    total = campaign.total_recipients or 0
    processed = (
        (campaign.sent_count or 0)
        + (campaign.failed_count or 0)
        + (campaign.cancelled_count or 0)
    )
    data: dict[str, Any] = {
        "id": campaign.id,
        "bot_id": campaign.bot_id,
        "name": campaign.name,
        "message_text": campaign.message_text,
        "segment_type": campaign.segment_type,
        "segment_days": campaign.segment_days,
        "segment_tag_id": campaign.segment_tag_id,
        "segment_tag_name": tag_name,
        "status": campaign.status,
        "total_recipients": total,
        "sent_count": campaign.sent_count or 0,
        "failed_count": campaign.failed_count or 0,
        "cancelled_count": campaign.cancelled_count or 0,
        "pending_count": max(0, total - processed),
        "progress": round((processed / total) * 100) if total else 0,
        "scheduled_at": iso(campaign.scheduled_at),
        "started_at": iso(campaign.started_at),
        "completed_at": iso(campaign.completed_at),
        "created_by": campaign.created_by,
        "created_at": iso(campaign.created_at),
        "updated_at": iso(campaign.updated_at),
    }
    if bot_name is not None:
        data["bot_name"] = bot_name
    return data


def serialize_campaign_recipient(
    recipient: CampaignRecipient, subscriber: Subscriber | None = None
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": recipient.id,
        "campaign_id": recipient.campaign_id,
        "subscriber_id": recipient.subscriber_id,
        "conversation_id": recipient.conversation_id,
        "telegram_id": recipient.telegram_id,
        "status": recipient.status,
        "error": recipient.error,
        "created_at": iso(recipient.created_at),
        "sent_at": iso(recipient.sent_at),
    }
    if subscriber is not None:
        data["subscriber"] = serialize_subscriber(subscriber)
    return data
