"""Bot management endpoints."""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..deps import get_current_admin, get_db
from ..models import (
    AIJob,
    Admin,
    Bot,
    BotRuntime,
    ContextFile,
    Conversation,
    ConversationTag,
    ConversationTagMap,
    CannedResponse,
    EventLog,
    Message,
    OutboxMessage,
)
from ..schemas import BotCreateIn, BotUpdateIn, TestAIIn, TestTelegramIn
from ..security import decrypt_secret, encrypt_secret
from ..serializers import iso, serialize_bot, serialize_log
from ..services import telegram
from ..services.ai import (
    AIError,
    ai_is_configured,
    build_context_text,
    build_system_prompt,
    generate,
)
from ..services.handling import bot_token, cancel_pending_jobs, ensure_runtime, get_context_files
from ..services.logs import log_event
from ..services.stats import activity_series, bot_ai_stats, outbox_stats
from ..services.usage import bot_spend_today
from ..services.system import (
    bot_count_map,
    public_base_url,
    queue_stats,
    runtime_map,
    worker_is_online,
)

router = APIRouter(prefix="/api/bots", tags=["bots"])


def get_bot(db: Session, bot_id: int) -> Bot:
    bot = db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    return bot


def _counts(db: Session, bot_id: int) -> dict[str, Any]:
    return bot_count_map(db, [bot_id]).get(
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


def _detail(db: Session, bot: Bot) -> dict[str, Any]:
    return serialize_bot(
        bot,
        counts=_counts(db, bot.id),
        runtime=db.get(BotRuntime, bot.id),
        public_base_url=public_base_url(db),
        worker_online=worker_is_online(db),
        detailed=True,
        ai_spend_today_usd=bot_spend_today(db, bot.id),
    )


async def _probe_token(token: str) -> tuple[dict[str, Any] | None, str | None]:
    """Return (bot_info, warning). Raises 400 for a token Telegram rejects."""
    try:
        info = await telegram.get_me(token)
        return info, None
    except telegram.TelegramError as exc:
        if exc.status_code in (401, 403, 404):
            raise HTTPException(
                status_code=400,
                detail=f"Telegram rejected this token: {exc.description}",
            )
        return None, f"Could not verify token now: {exc.description}"


def _stop_pending_work(db: Session, bot_id: int) -> None:
    """Cancel queued bot work when a bot is stopped."""
    now = utcnow()
    jobs = list(
        db.scalars(
            select(AIJob).where(AIJob.bot_id == bot_id, AIJob.status == "queued")
        )
    )
    for job in jobs:
        job.status = "cancelled"
        job.error = "Cancelled because the bot was stopped"
        job.completed_at = now

    outbox_rows = list(
        db.scalars(
            select(OutboxMessage)
            .join(Message, Message.id == OutboxMessage.message_id)
            .where(
                OutboxMessage.bot_id == bot_id,
                OutboxMessage.status == "queued",
                Message.sender == "bot",
            )
        )
    )
    for row in outbox_rows:
        row.status = "cancelled"
        row.error = "Cancelled because the bot was stopped"
        message = db.get(Message, row.message_id)
        if message is not None:
            message.status = "cancelled"
            message.error = "Cancelled because the bot was stopped"


@router.get("")
def list_bots(
    search: str = "",
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    query = select(Bot).order_by(Bot.created_at.desc())
    if search.strip():
        term = f"%{search.strip()}%"
        query = query.where(
            or_(
                Bot.name.ilike(term),
                Bot.telegram_username.ilike(term),
                Bot.description.ilike(term),
            )
        )
    bots = list(db.scalars(query))
    counts = bot_count_map(db, [bot.id for bot in bots])
    runtimes = runtime_map(db, [bot.id for bot in bots])
    online = worker_is_online(db)
    base_url = public_base_url(db)
    return {
        "items": [
            serialize_bot(
                bot,
                counts=counts.get(bot.id, {}),
                runtime=runtimes.get(bot.id),
                public_base_url=base_url,
                worker_online=online,
            )
            for bot in bots
        ],
        "total": len(bots),
    }


@router.post("")
async def create_bot(
    payload: BotCreateIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    info, warning = await _probe_token(payload.token)
    bot = Bot(
        name=payload.name.strip(),
        description=payload.description.strip(),
        token_encrypted=encrypt_secret(payload.token),
        telegram_username=(info or {}).get("username"),
        telegram_name=(info or {}).get("first_name"),
        launch_mode=payload.launch_mode,
        desired_state="stopped",
        status="draft",
        status_message=warning or "Configure the bot and press Start when ready.",
        ai_provider=payload.ai_provider,
        ai_base_url=payload.ai_base_url.strip(),
        ai_model=payload.ai_model.strip(),
        ai_api_key_encrypted=encrypt_secret(payload.ai_api_key),
        ai_daily_budget_usd=payload.ai_daily_budget_usd,
        system_prompt=payload.system_prompt,
        welcome_message=payload.welcome_message,
        help_message=payload.help_message,
        webhook_secret=secrets.token_urlsafe(32),
    )
    db.add(bot)
    db.flush()
    ensure_runtime(db, bot)
    log_event(
        db,
        "bot.created",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Bot '{bot.name}' created ({bot.launch_mode} mode)",
        details={"launch_mode": bot.launch_mode},
    )
    db.commit()
    return _detail(db, bot)


@router.get("/{bot_id}")
def get_bot_detail(
    bot_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    return _detail(db, bot)


@router.patch("/{bot_id}")
async def update_bot(
    bot_id: int,
    payload: BotUpdateIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    data = payload.model_dump(exclude_unset=True)
    changed: list[str] = []
    restart_required = False
    warning: str | None = None

    if data.get("token"):
        info, warning = await _probe_token(data["token"])
        bot.token_encrypted = encrypt_secret(data["token"])
        if info:
            bot.telegram_username = info.get("username")
            bot.telegram_name = info.get("first_name")
        restart_required = True
        changed.append("token")
    data.pop("token", None)

    if payload.clear_ai_api_key:
        bot.ai_api_key_encrypted = ""
        changed.append("ai_api_key")
    elif payload.ai_api_key:
        bot.ai_api_key_encrypted = encrypt_secret(payload.ai_api_key)
        changed.append("ai_api_key")

    simple_fields = (
        "name",
        "description",
        "ai_provider",
        "ai_base_url",
        "ai_model",
        "ai_temperature",
        "ai_max_tokens",
        "ai_daily_budget_usd",
        "system_prompt",
        "welcome_message",
        "help_message",
        "history_limit",
        "context_max_chars",
    )
    for field in simple_fields:
        if field in data and data[field] is not None:
            value = data[field]
            if field in ("name", "ai_base_url", "ai_model"):
                value = value.strip()
            setattr(bot, field, value)
            changed.append(field)

    if payload.launch_mode and payload.launch_mode != bot.launch_mode:
        bot.launch_mode = payload.launch_mode
        restart_required = True
        changed.append("launch_mode")

    if restart_required:
        runtime = ensure_runtime(db, bot)
        runtime.webhook_registered = False
        runtime.last_error = ""
        if bot.desired_state == "running":
            bot.status = "starting"
            bot.status_message = "Applying configuration changes..."

    if warning:
        bot.status_message = warning

    log_event(
        db,
        "bot.updated",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Bot '{bot.name}' settings updated",
        details={"fields": changed},
    )
    db.commit()
    return _detail(db, bot)


@router.delete("/{bot_id}")
async def delete_bot(
    bot_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    name = bot.name
    token = bot_token(bot)
    try:
        await telegram.delete_webhook(token)
    except telegram.TelegramError:
        pass
    db.delete(bot)
    log_event(
        db,
        "bot.deleted",
        actor_type="admin",
        actor_id=admin.id,
        message=f"Bot '{name}' deleted",
        details={"bot_name": name, "bot_id": bot_id},
    )
    db.commit()
    return {"ok": True}


@router.post("/{bot_id}/start")
async def start_bot(
    bot_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    token = bot_token(bot)
    if not token:
        raise HTTPException(status_code=400, detail="Bot token is missing")

    info, warning = await _probe_token(token)
    if info:
        bot.telegram_username = info.get("username")
        bot.telegram_name = info.get("first_name")

    if bot.launch_mode == "webhook" and not public_base_url(db):
        raise HTTPException(
            status_code=400,
            detail="Set the public base URL in Settings before starting a webhook bot.",
        )

    runtime = ensure_runtime(db, bot)
    runtime.last_error = ""
    runtime.last_error_at = None
    runtime.consecutive_failures = 0
    runtime.webhook_registered = False

    if bot.launch_mode == "polling":
        # A webhook and long polling cannot be active at the same time.
        try:
            await telegram.delete_webhook(token)
        except telegram.TelegramError:
            pass

    bot.desired_state = "running"
    bot.status = "starting"
    bot.status_message = warning or (
        "Waiting for the worker to register the webhook..."
        if bot.launch_mode == "webhook"
        else "Waiting for the worker to start polling..."
    )
    bot.started_at = utcnow()
    bot.stopped_at = None
    log_event(
        db,
        "bot.started",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Bot '{bot.name}' start requested ({bot.launch_mode})",
        details={"launch_mode": bot.launch_mode},
    )
    db.commit()
    return _detail(db, bot)


@router.post("/{bot_id}/stop")
async def stop_bot(
    bot_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    token = bot_token(bot)
    if bot.launch_mode == "webhook" and token:
        try:
            await telegram.delete_webhook(token)
        except telegram.TelegramError:
            pass
    _stop_pending_work(db, bot.id)
    runtime = ensure_runtime(db, bot)
    runtime.webhook_registered = False
    bot.desired_state = "stopped"
    bot.status = "stopped"
    bot.status_message = "Stopped by administrator"
    bot.stopped_at = utcnow()
    log_event(
        db,
        "bot.stopped",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Bot '{bot.name}' stopped",
    )
    db.commit()
    return _detail(db, bot)


@router.post("/{bot_id}/restart")
async def restart_bot(
    bot_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    token = bot_token(bot)
    if not token:
        raise HTTPException(status_code=400, detail="Bot token is missing")
    if bot.launch_mode == "webhook" and not public_base_url(db):
        raise HTTPException(
            status_code=400,
            detail="Set the public base URL in Settings before starting a webhook bot.",
        )
    info, warning = await _probe_token(token)
    if info:
        bot.telegram_username = info.get("username")
        bot.telegram_name = info.get("first_name")
    runtime = ensure_runtime(db, bot)
    runtime.webhook_registered = False
    runtime.last_error = ""
    runtime.last_error_at = None
    runtime.consecutive_failures = 0
    bot.desired_state = "running"
    bot.status = "starting"
    bot.status_message = warning or "Restarting..."
    bot.started_at = utcnow()
    bot.stopped_at = None
    log_event(
        db,
        "bot.restarted",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Bot '{bot.name}' restart requested",
    )
    db.commit()
    return _detail(db, bot)


@router.post("/{bot_id}/test-telegram")
async def test_telegram(
    bot_id: int,
    payload: TestTelegramIn | None = None,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    token = (payload.token.strip() if payload and payload.token else "") or bot_token(bot)
    if not token:
        raise HTTPException(status_code=400, detail="Bot token is missing")
    try:
        info = await telegram.get_me(token)
    except telegram.TelegramError as exc:
        log_event(
            db,
            "telegram.check_failed",
            level="error",
            bot_id=bot.id,
            actor_type="admin",
            actor_id=admin.id,
            message=f"Telegram token check failed: {exc.description}",
        )
        db.commit()
        raise HTTPException(status_code=400, detail=exc.description) from exc
    bot.telegram_username = info.get("username")
    bot.telegram_name = info.get("first_name")
    log_event(
        db,
        "telegram.check_ok",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Telegram connection verified as @{info.get('username')}",
    )
    db.commit()
    return {
        "ok": True,
        "id": info.get("id"),
        "username": info.get("username"),
        "first_name": info.get("first_name"),
        "can_join_groups": info.get("can_join_groups"),
    }


@router.post("/{bot_id}/test-ai")
async def test_ai(
    bot_id: int,
    payload: TestAIIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    if not ai_is_configured(bot):
        raise HTTPException(
            status_code=400,
            detail="AI provider is not configured. Fill in the base URL and model first.",
        )
    files = get_context_files(db, bot.id)
    context = build_context_text(bot, files)
    system_prompt = build_system_prompt(bot, context)
    try:
        result = await generate(
            bot, system_prompt=system_prompt, history=[], user_text=payload.prompt
        )
    except AIError as exc:
        log_event(
            db,
            "ai.test_failed",
            level="error",
            bot_id=bot.id,
            actor_type="admin",
            actor_id=admin.id,
            message=f"AI test failed: {exc.message}",
        )
        db.commit()
        raise HTTPException(status_code=400, detail=exc.message) from exc

    log_event(
        db,
        "ai.test_ok",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"AI test succeeded with {result.model}",
        details={"latency_ms": result.latency_ms, "provider": result.provider},
    )
    db.commit()
    return {
        "ok": True,
        "reply": result.text,
        "model": result.model,
        "provider": result.provider,
        "latency_ms": result.latency_ms,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "context_files": len(files),
    }


@router.post("/{bot_id}/webhook/sync")
async def sync_webhook(
    bot_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    if bot.launch_mode != "webhook":
        raise HTTPException(status_code=400, detail="This bot is using long polling")
    base = public_base_url(db)
    if not base:
        raise HTTPException(status_code=400, detail="Public base URL is not configured")
    runtime = ensure_runtime(db, bot)
    url = f"{base}/api/webhooks/telegram/{bot.id}/{bot.webhook_secret}"
    try:
        await telegram.set_webhook(bot_token(bot), url, bot.webhook_secret)
    except telegram.TelegramError as exc:
        runtime.last_error = exc.description
        runtime.last_error_at = utcnow()
        log_event(
            db,
            "webhook.register_failed",
            level="error",
            bot_id=bot.id,
            actor_type="admin",
            actor_id=admin.id,
            message=f"Webhook registration failed: {exc.description}",
        )
        db.commit()
        raise HTTPException(status_code=400, detail=exc.description) from exc
    runtime.webhook_registered = True
    runtime.last_error = ""
    log_event(
        db,
        "webhook.registered",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message="Webhook registered manually",
        details={"url": url},
    )
    db.commit()
    return {"ok": True, "url": url}


@router.get("/{bot_id}/stats")
def bot_stats(
    bot_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    bot = get_bot(db, bot_id)
    events = list(
        db.scalars(
            select(EventLog)
            .where(EventLog.bot_id == bot.id)
            .order_by(EventLog.created_at.desc(), EventLog.id.desc())
            .limit(8)
        )
    )
    return {
        "bot_id": bot.id,
        "counts": _counts(db, bot.id),
        "series": activity_series(db, days=14, bot_id=bot.id),
        "ai": bot_ai_stats(db, bot.id),
        "outbox": outbox_stats(db, bot.id),
        "queue": queue_stats(db),
        "recent_events": [serialize_log(event) for event in events],
        "context_files": len(get_context_files(db, bot.id)),
        "generated_at": iso(utcnow()),
    }


# ---------- Conversation Tags ----------

@router.get("/{bot_id}/tags")
def list_tags(
    bot_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    get_bot(db, bot_id)
    tags = list(
        db.scalars(
            select(ConversationTag)
            .where(ConversationTag.bot_id == bot_id)
            .order_by(ConversationTag.name)
        )
    )
    return {"items": [{"id": t.id, "name": t.name, "color": t.color} for t in tags]}


@router.post("/{bot_id}/tags")
def create_tag(
    bot_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    get_bot(db, bot_id)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name is required")
    color = payload.get("color") or "#6366f1"
    tag = ConversationTag(bot_id=bot_id, name=name, color=color)
    db.add(tag)
    log_event(
        db,
        "tag.created",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Created conversation tag '{name}'",
        details={"tag_id": tag.id},
    )
    db.commit()
    return {"id": tag.id, "name": tag.name, "color": tag.color}


@router.patch("/{bot_id}/tags/{tag_id}")
def update_tag(
    bot_id: int,
    tag_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    tag = db.get(ConversationTag, tag_id)
    if tag is None or tag.bot_id != bot_id:
        raise HTTPException(status_code=404, detail="Tag not found")
    if "name" in payload and payload["name"]:
        tag.name = payload["name"].strip()
    if "color" in payload and payload["color"]:
        tag.color = payload["color"]
    log_event(
        db,
        "tag.updated",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Updated conversation tag '{tag.name}'",
    )
    db.commit()
    return {"id": tag.id, "name": tag.name, "color": tag.color}


@router.delete("/{bot_id}/tags/{tag_id}")
def delete_tag(
    bot_id: int,
    tag_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    tag = db.get(ConversationTag, tag_id)
    if tag is None or tag.bot_id != bot_id:
        raise HTTPException(status_code=404, detail="Tag not found")
    name = tag.name
    db.delete(tag)
    log_event(
        db,
        "tag.deleted",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Deleted conversation tag '{name}'",
    )
    db.commit()
    return {"ok": True}


@router.post("/{bot_id}/conversations/{conversation_id}/tags/{tag_id}")
def add_tag_to_conversation(
    bot_id: int,
    conversation_id: int,
    tag_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.bot_id != bot_id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    tag = db.get(ConversationTag, tag_id)
    if tag is None or tag.bot_id != bot_id:
        raise HTTPException(status_code=404, detail="Tag not found")
    exists = db.scalar(
        select(ConversationTagMap).where(
            ConversationTagMap.conversation_id == conversation_id,
            ConversationTagMap.tag_id == tag_id,
        )
    )
    if not exists:
        db.add(ConversationTagMap(conversation_id=conversation_id, tag_id=tag_id))
        log_event(
            db,
            "tag.assigned",
            bot_id=bot_id,
            actor_type="admin",
            actor_id=admin.id,
            message=f"Assigned tag '{tag.name}' to conversation {conversation_id}",
        )
        db.commit()
    return {"ok": True}


@router.delete("/{bot_id}/conversations/{conversation_id}/tags/{tag_id}")
def remove_tag_from_conversation(
    bot_id: int,
    conversation_id: int,
    tag_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    mapping = db.scalar(
        select(ConversationTagMap).where(
            ConversationTagMap.conversation_id == conversation_id,
            ConversationTagMap.tag_id == tag_id,
        )
    )
    if mapping:
        db.delete(mapping)
        tag = db.get(ConversationTag, tag_id)
        log_event(
            db,
            "tag.removed",
            bot_id=bot_id,
            actor_type="admin",
            actor_id=admin.id,
            message=f"Removed tag '{tag.name}' from conversation {conversation_id}",
        )
        db.commit()
    return {"ok": True}


# ---------- Canned Responses ----------

@router.get("/{bot_id}/canned")
def list_canned(
    bot_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    get_bot(db, bot_id)
    items = list(
        db.scalars(
            select(CannedResponse)
            .where(CannedResponse.bot_id == bot_id)
            .order_by(CannedResponse.title)
        )
    )
    return {"items": [{"id": i.id, "title": i.title, "text": i.text} for i in items]}


@router.post("/{bot_id}/canned")
def create_canned(
    bot_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    get_bot(db, bot_id)
    title = (payload.get("title") or "").strip()
    text = payload.get("text") or ""
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    item = CannedResponse(bot_id=bot_id, title=title, text=text)
    db.add(item)
    log_event(
        db,
        "canned.created",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Created canned response '{title}'",
    )
    db.commit()
    return {"id": item.id, "title": item.title, "text": item.text}


@router.patch("/{bot_id}/canned/{item_id}")
def update_canned(
    bot_id: int,
    item_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    item = db.get(CannedResponse, item_id)
    if item is None or item.bot_id != bot_id:
        raise HTTPException(status_code=404, detail="Canned response not found")
    if "title" in payload and payload["title"]:
        item.title = payload["title"].strip()
    if "text" in payload:
        item.text = payload["text"]
    log_event(
        db,
        "canned.updated",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Updated canned response '{item.title}'",
    )
    db.commit()
    return {"id": item.id, "title": item.title, "text": item.text}


@router.delete("/{bot_id}/canned/{item_id}")
def delete_canned(
    bot_id: int,
    item_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    item = db.get(CannedResponse, item_id)
    if item is None or item.bot_id != bot_id:
        raise HTTPException(status_code=404, detail="Canned response not found")
    title = item.title
    db.delete(item)
    log_event(
        db,
        "canned.deleted",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Deleted canned response '{title}'",
    )
    db.commit()
    return {"ok": True}


# ---------- Webhook URL Tester ----------

@router.post("/{bot_id}/webhook/test")
async def test_webhook_url(
    bot_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    """Send a fake update to the bot's webhook URL to test it."""
    bot = get_bot(db, bot_id)
    if bot.launch_mode != "webhook":
        raise HTTPException(status_code=400, detail="This bot is using long polling")
    base = public_base_url(db)
    if not base:
        raise HTTPException(status_code=400, detail="Public base URL is not configured")
    url = f"{base}/api/webhooks/telegram/{bot.id}/{bot.webhook_secret}"
    try:
        import httpx
        test_update = {
            "update_id": 999999,
            "message": {
                "message_id": 1,
                "date": int(utcnow().timestamp()),
                "chat": {"id": 123456, "type": "private", "first_name": "Test", "username": "testuser"},
                "from": {"id": 123456, "is_bot": False, "first_name": "Test", "username": "testuser"},
                "text": "/start",
            },
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=test_update)
        if resp.status_code == 200:
            log_event(
                db,
                "webhook.test_ok",
                bot_id=bot.id,
                actor_type="admin",
                actor_id=admin.id,
                message="Webhook test succeeded",
                details={"url": url, "status": resp.status_code},
            )
            db.commit()
            return {"ok": True, "status": resp.status_code, "response": resp.json()}
        else:
            log_event(
                db,
                "webhook.test_failed",
                level="error",
                bot_id=bot.id,
                actor_type="admin",
                actor_id=admin.id,
                message=f"Webhook test failed: {resp.status_code}",
                details={"url": url, "status": resp.status_code, "body": resp.text[:500]},
            )
            db.commit()
            raise HTTPException(status_code=400, detail=f"Webhook returned {resp.status_code}: {resp.text[:200]}")
    except httpx.RequestError as exc:
        log_event(
            db,
            "webhook.test_failed",
            level="error",
            bot_id=bot.id,
            actor_type="admin",
            actor_id=admin.id,
            message=f"Webhook test connection failed: {exc}",
        )
        db.commit()
        raise HTTPException(status_code=400, detail=f"Connection failed: {exc}")
