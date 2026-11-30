"""Telegram webhook ingestion endpoint."""
from __future__ import annotations

import hmac
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import session_scope, utcnow
from ..deps import get_db
from ..models import Bot
from ..services.handling import ensure_runtime, process_update
from ..services.logs import log_event, setup_logging

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])
logger = setup_logging("webhook", "webhook.log")


@router.post("/telegram/{bot_id}/{secret}")
async def telegram_webhook(
    bot_id: int,
    secret: str,
    request: Request,
    db: Session = Depends(get_db),
):
    bot = db.get(Bot, bot_id)
    if bot is None or not bot.webhook_secret:
        raise HTTPException(status_code=404, detail="Not found")
    if not hmac.compare_digest(secret, bot.webhook_secret):
        raise HTTPException(status_code=404, detail="Not found")

    header_secret = request.headers.get("x-telegram-bot-api-secret-token", "")
    if header_secret and not hmac.compare_digest(header_secret, bot.webhook_secret):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")

    if bot.launch_mode != "webhook" or bot.desired_state != "running":
        log_event(
            db,
            "webhook.ignored",
            level="warning",
            bot_id=bot.id,
            message="Webhook update ignored because the bot is not running in webhook mode",
        )
        db.commit()
        return {"ok": True, "outcome": "ignored"}

    try:
        update = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc
    if not isinstance(update, dict):
        raise HTTPException(status_code=400, detail="Invalid update payload")

    try:
        outcome = process_update(db, bot, update, source="webhook")
        runtime = ensure_runtime(db, bot)
        runtime.last_update_at = utcnow()
        runtime.consecutive_failures = 0
        db.commit()
        return {"ok": True, "outcome": outcome}
    except Exception as exc:  # noqa: BLE001 - we must log and let Telegram retry
        db.rollback()
        logger.exception("Failed to process webhook update for bot %s", bot_id)
        try:
            with session_scope() as log_db:
                log_event(
                    log_db,
                    "webhook.error",
                    level="error",
                    bot_id=bot_id,
                    message=f"Webhook update failed: {exc}",
                    details={"update_id": update.get("update_id")},
                )
        except Exception:  # noqa: BLE001
            logger.exception("Could not persist webhook error log")
        raise HTTPException(status_code=500, detail="Failed to process update") from exc
