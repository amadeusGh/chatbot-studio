"""Standalone bot worker.

Runs long polling for Telegram bots, registers webhooks, processes the AI reply
queue and delivers outbound messages. Every piece of state lives in SQLite, so
the process can be restarted at any moment without losing messages or jobs.

Run with:  python worker.py
"""
from __future__ import annotations

import asyncio
import logging
import os
import random
import signal
import socket
import string
import sys
import time
from collections import deque
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.config import AI_CONCURRENCY, OUTBOX_MAX_ATTEMPTS
from app.database import SessionLocal, init_db, session_scope, utcnow
from app.models import (
    AIJob,
    Bot,
    BotRuntime,
    Campaign,
    CampaignRecipient,
    Conversation,
    Message,
    OutboxMessage,
    Subscriber,
    WorkerState,
)
from app.security import decrypt_secret
from app.services import telegram
from app.services.ai import AIError, build_context_text, build_system_prompt, generate
from app.services.handling import (
    build_history,
    create_outbound_message,
    ensure_runtime,
    get_context_files,
    mark_job_failed,
    mark_outbound_failed,
    mark_outbound_sent,
    process_update,
)
from app.services.logs import log_event, setup_logging
from app.services.system import get_setting
from app.services.usage import (
    budget_state,
    classify_ai_error,
    estimate_cost,
    load_pricing,
)

logger = setup_logging("worker", "worker.log")

WORKER_ID = os.getenv(
    "WORKER_ID",
    f"{socket.gethostname()}-{os.getpid()}-{''.join(random.choices(string.ascii_lowercase + string.digits, k=4))}",
)
LEASE_SECONDS = 45
HEARTBEAT_SECONDS = 10

# Broadcast delivery: keep this many messages in flight per campaign and cap
# outbound API calls so we stay under Telegram's ~30 messages/second limit.
CAMPAIGN_BATCH = int(os.getenv("CAMPAIGN_BATCH", "100"))
OUTBOX_RATE_LIMIT = int(os.getenv("OUTBOX_RATE_LIMIT", "25"))


def _token(bot: Bot) -> str:
    return decrypt_secret(bot.token_encrypted)


def _set_bot_status(
    db,
    bot: Bot,
    status: str,
    message: str,
    *,
    level: str = "info",
    log: bool = True,
) -> None:
    changed = bot.status != status or bot.status_message != message
    if not changed:
        return
    bot.status = status
    bot.status_message = message
    if log and (status == "error" or level != "info"):
        log_event(
            db,
            "bot.status_changed",
            level=level,
            bot_id=bot.id,
            message=f"Bot status: {status} — {message}",
            details={"status": status},
        )


def _set_runtime_error(db, runtime: BotRuntime, error: str) -> None:
    runtime.last_error = error[:2000]
    runtime.last_error_at = utcnow()
    runtime.consecutive_failures = (runtime.consecutive_failures or 0) + 1


def _clear_runtime_error(runtime: BotRuntime) -> None:
    runtime.last_error = ""
    runtime.last_error_at = None
    runtime.consecutive_failures = 0


class Worker:
    def __init__(self) -> None:
        self.stop_event = asyncio.Event()
        self.lease_lost = False
        self.poll_tasks: dict[int, tuple[asyncio.Task, tuple[str, str]]] = {}
        self.webhook_retry_at: dict[int, float] = {}
        self.background: list[asyncio.Task] = []
        self.jobs_processed = 0
        self.messages_sent = 0
        self._ai_tasks: set[asyncio.Task] = set()
        self._send_times: deque[float] = deque()

    # ------------------------------------------------------------------ lifecycle

    async def run(self) -> None:
        init_db()
        logger.info("Worker %s starting", WORKER_ID)
        while not self.stop_event.is_set():
            if not await self._acquire_lease():
                logger.warning("Another worker holds the lease; standing by")
                await self._sleep(5)
                continue

            logger.info("Lease acquired by %s", WORKER_ID)
            await self._recover_state()
            self._log_system_event("worker.started", "Worker process started")
            try:
                await self._run_active()
            finally:
                await self._shutdown_tasks()
                await self._release_lease()
            if self.lease_lost:
                logger.error("Worker lease was lost; exiting so a supervisor can restart us")
                break
            if self.stop_event.is_set():
                break
            await self._sleep(2)

        logger.info("Worker %s stopped", WORKER_ID)

    async def _run_active(self) -> None:
        heartbeat = asyncio.create_task(self._heartbeat_loop())
        supervisor = asyncio.create_task(self._supervisor_loop())
        ai_loop = asyncio.create_task(self._ai_queue_loop())
        outbox_loop = asyncio.create_task(self._outbox_loop())
        campaigns_loop = asyncio.create_task(self._campaign_loop())
        self.background = [heartbeat, supervisor, ai_loop, outbox_loop, campaigns_loop]
        try:
            await self.stop_event.wait()
        finally:
            for task in self.background:
                task.cancel()
            await asyncio.gather(*self.background, return_exceptions=True)
            self.background = []
            for task in list(self._ai_tasks):
                task.cancel()
            await asyncio.gather(*list(self._ai_tasks), return_exceptions=True)
            self._ai_tasks.clear()

    async def _shutdown_tasks(self) -> None:
        for task, _key in list(self.poll_tasks.values()):
            task.cancel()
        await asyncio.gather(
            *[task for task, _key in self.poll_tasks.values()], return_exceptions=True
        )
        self.poll_tasks.clear()

    async def _sleep(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self.stop_event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    def request_stop(self) -> None:
        logger.info("Stop requested")
        self.stop_event.set()

    # ------------------------------------------------------------------ lease

    async def _acquire_lease(self) -> bool:
        now = utcnow()
        cutoff = now - timedelta(seconds=LEASE_SECONDS)
        try:
            with session_scope() as db:
                state = db.get(WorkerState, 1)
                if state is None:
                    db.add(
                        WorkerState(
                            id=1,
                            worker_id=WORKER_ID,
                            hostname=socket.gethostname(),
                            pid=os.getpid(),
                            status="running",
                            started_at=now,
                            heartbeat_at=now,
                        )
                    )
                    return True
                result = db.execute(
                    update(WorkerState)
                    .where(
                        WorkerState.id == 1,
                        or_(
                            WorkerState.worker_id == WORKER_ID,
                            WorkerState.heartbeat_at < cutoff,
                            WorkerState.status != "running",
                        ),
                    )
                    .values(
                        worker_id=WORKER_ID,
                        hostname=socket.gethostname(),
                        pid=os.getpid(),
                        status="running",
                        started_at=now,
                        heartbeat_at=now,
                        jobs_processed=0,
                        messages_sent=0,
                        last_error="",
                    )
                )
                return int(result.rowcount or 0) == 1
        except IntegrityError:
            return False
        except Exception:  # noqa: BLE001
            logger.exception("Failed to acquire worker lease")
            return False

    async def _release_lease(self) -> None:
        try:
            with session_scope() as db:
                db.execute(
                    update(WorkerState)
                    .where(WorkerState.id == 1, WorkerState.worker_id == WORKER_ID)
                    .values(
                        status="stopped",
                        heartbeat_at=utcnow(),
                        jobs_processed=self.jobs_processed,
                        messages_sent=self.messages_sent,
                    )
                )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to release worker lease")

    async def _heartbeat_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                with session_scope() as db:
                    result = db.execute(
                        update(WorkerState)
                        .where(WorkerState.id == 1, WorkerState.worker_id == WORKER_ID)
                        .values(
                            heartbeat_at=utcnow(),
                            jobs_processed=self.jobs_processed,
                            messages_sent=self.messages_sent,
                            status="running",
                        )
                    )
                    if int(result.rowcount or 0) == 0:
                        logger.error("Heartbeat failed: worker lease is no longer ours")
                        self.lease_lost = True
                        self.stop_event.set()
                        return
            except Exception:  # noqa: BLE001
                logger.exception("Heartbeat update failed")
            await self._sleep(HEARTBEAT_SECONDS)

    def _log_system_event(self, action: str, message: str, level: str = "info") -> None:
        try:
            with session_scope() as db:
                log_event(db, action, level=level, message=message, actor_type="system")
        except Exception:  # noqa: BLE001
            logger.exception("Could not write system event %s", action)

    # ------------------------------------------------------------------ recovery

    async def _recover_state(self) -> None:
        """Reset in-flight work after a crash and prepare bots to resume."""
        now = utcnow()
        cutoff = now - timedelta(seconds=60)
        try:
            with session_scope() as db:
                jobs = list(
                    db.scalars(
                        select(AIJob).where(
                            AIJob.status == "processing",
                            or_(
                                AIJob.locked_by == WORKER_ID,
                                AIJob.locked_at.is_(None),
                                AIJob.locked_at < cutoff,
                            ),
                        )
                    )
                )
                for job in jobs:
                    job.status = "queued"
                    job.attempts = max(0, job.attempts - 1)
                    job.error = "Recovered after worker restart"
                    job.available_at = now
                    job.locked_by = None
                    job.locked_at = None
                if jobs:
                    log_event(
                        db,
                        "worker.recovered_jobs",
                        level="warning",
                        message=f"Recovered {len(jobs)} interrupted AI jobs",
                    )

                outbox_rows = list(
                    db.scalars(
                        select(OutboxMessage).where(
                            OutboxMessage.status == "sending",
                            or_(
                                OutboxMessage.locked_by == WORKER_ID,
                                OutboxMessage.locked_at.is_(None),
                                OutboxMessage.locked_at < cutoff,
                            ),
                        )
                    )
                )
                for row in outbox_rows:
                    row.status = "queued"
                    row.attempts = max(0, row.attempts - 1)
                    row.error = "Recovered after worker restart"
                    row.available_at = now
                    row.locked_by = None
                    row.locked_at = None
                if outbox_rows:
                    log_event(
                        db,
                        "worker.recovered_outbox",
                        level="warning",
                        message=f"Recovered {len(outbox_rows)} interrupted outbound messages",
                    )

                for bot in db.scalars(select(Bot).where(Bot.desired_state == "running")):
                    runtime = ensure_runtime(db, bot)
                    if bot.launch_mode == "webhook":
                        # Force a fresh registration check after every restart.
                        runtime.webhook_registered = False
                    bot.status = "starting"
                    bot.status_message = "Worker reconnected, resuming..."
                logger.info(
                    "Recovery complete: %s jobs, %s outbox messages",
                    len(jobs),
                    len(outbox_rows),
                )
        except Exception:  # noqa: BLE001
            logger.exception("State recovery failed")

    # ------------------------------------------------------------------ supervisor

    async def _supervisor_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                await self._supervise_once()
            except Exception:  # noqa: BLE001
                logger.exception("Supervisor cycle failed")
            await self._sleep(2)

    async def _supervise_once(self) -> None:
        async_webhook_actions: list[tuple[int, str]] = []
        with session_scope() as db:
            running = list(db.scalars(select(Bot).where(Bot.desired_state == "running")))
            running_ids = {bot.id for bot in running}

            # Cancel polling loops for bots that are no longer running.
            for bot_id in list(self.poll_tasks.keys()):
                if bot_id not in running_ids:
                    task, _key = self.poll_tasks.pop(bot_id)
                    task.cancel()
                    runtime = db.get(BotRuntime, bot_id)
                    if runtime is not None and runtime.webhook_registered:
                        bot = db.get(Bot, bot_id)
                        if bot is not None:
                            async_webhook_actions.append((bot_id, _token(bot)))
                        runtime.webhook_registered = False

            for bot in running:
                runtime = ensure_runtime(db, bot)
                token = _token(bot)
                if not token:
                    _set_bot_status(db, bot, "error", "Bot token is missing", level="error")
                    continue

                if bot.launch_mode == "polling":
                    key = (bot.token_encrypted, "polling")
                    existing = self.poll_tasks.get(bot.id)
                    if existing is not None and (existing[0].done() or existing[1] != key):
                        existing[0].cancel()
                        self.poll_tasks.pop(bot.id, None)
                        existing = None
                    if existing is None:
                        task = asyncio.create_task(self._poll_bot_loop(bot.id, token, key))
                        self.poll_tasks[bot.id] = (task, key)
                        _set_bot_status(db, bot, "running", "Long polling active")
                    else:
                        if bot.status in ("starting", "error") and runtime.last_error:
                            _set_bot_status(db, bot, "running", "Long polling active")
                else:
                    # Webhook mode: make sure no polling loop is active.
                    existing = self.poll_tasks.pop(bot.id, None)
                    if existing is not None:
                        existing[0].cancel()
                    if not runtime.webhook_registered:
                        retry_at = self.webhook_retry_at.get(bot.id, 0)
                        if asyncio.get_event_loop().time() >= retry_at:
                            base_url = (get_setting(db, "public_base_url", "") or "").strip().rstrip("/")
                            if not base_url:
                                _set_bot_status(
                                    db,
                                    bot,
                                    "error",
                                    "Public base URL is not configured in Settings",
                                    level="error",
                                )
                                self.webhook_retry_at[bot.id] = (
                                    asyncio.get_event_loop().time() + 15
                                )
                            else:
                                async_webhook_actions.append((bot.id, token))
                    else:
                        if bot.status in ("starting", "error"):
                            _set_bot_status(db, bot, "running", "Webhook active")

        for bot_id, token in async_webhook_actions:
            if self.stop_event.is_set():
                return
            with session_scope() as db:
                bot = db.get(Bot, bot_id)
                if bot is None:
                    continue
                runtime = ensure_runtime(db, bot)
                if bot.desired_state != "running":
                    runtime.webhook_registered = False
                    try:
                        await telegram.delete_webhook(token)
                    except telegram.TelegramError:
                        pass
                    continue

                base_url = (get_setting(db, "public_base_url", "") or "").strip().rstrip("/")
                if not base_url:
                    _set_bot_status(
                        db,
                        bot,
                        "error",
                        "Public base URL is not configured in Settings",
                        level="error",
                    )
                    continue
                url = f"{base_url}/api/webhooks/telegram/{bot.id}/{bot.webhook_secret}"
                try:
                    await telegram.set_webhook(token, url, bot.webhook_secret)
                    try:
                        await telegram.set_commands(
                            token,
                            [
                                {"command": "start", "description": "Start the conversation"},
                                {"command": "help", "description": "Show available commands"},
                                {"command": "reset", "description": "Clear conversation history"},
                            ],
                        )
                    except telegram.TelegramError:
                        pass
                    runtime.webhook_registered = True
                    _clear_runtime_error(runtime)
                    self.webhook_retry_at.pop(bot.id, None)
                    _set_bot_status(db, bot, "running", "Webhook active")
                    log_event(
                        db,
                        "webhook.registered",
                        bot_id=bot.id,
                        message="Webhook registered by worker",
                        details={"url": url},
                    )
                except telegram.TelegramError as exc:
                    _set_runtime_error(db, runtime, exc.description)
                    failures = runtime.consecutive_failures or 1
                    delay = min(300, 10 * (2 ** min(failures - 1, 5)))
                    self.webhook_retry_at[bot.id] = (
                        asyncio.get_event_loop().time() + delay
                    )
                    _set_bot_status(
                        db,
                        bot,
                        "error",
                        f"Webhook registration failed: {exc.description}",
                        level="error",
                    )
                    logger.warning("Webhook registration failed for bot %s: %s", bot.id, exc)
                except Exception as exc:  # noqa: BLE001
                    _set_runtime_error(db, runtime, str(exc))
                    _set_bot_status(db, bot, "error", f"Webhook registration failed: {exc}", level="error")
                    logger.exception("Unexpected webhook registration error")

        # Clean up finished polling tasks.
        for bot_id, (task, _key) in list(self.poll_tasks.items()):
            if task.done():
                self.poll_tasks.pop(bot_id, None)
                if task.cancelled():
                    continue
                exc = task.exception()
                if exc is not None:
                    logger.error("Polling task for bot %s crashed: %s", bot_id, exc)

    # ------------------------------------------------------------------ polling

    async def _poll_bot_loop(self, bot_id: int, token: str, key: tuple[str, str]) -> None:
        backoff = 1.0
        while not self.stop_event.is_set():
            offset = 0
            try:
                with session_scope() as db:
                    bot = db.get(Bot, bot_id)
                    if bot is None:
                        return
                    if bot.desired_state != "running" or bot.launch_mode != "polling":
                        return
                    if (bot.token_encrypted, "polling") != key:
                        return
                    runtime = ensure_runtime(db, bot)
                    offset = runtime.update_offset or 0

                updates = await telegram.get_updates(token, offset, timeout=25)

                with session_scope() as db:
                    bot = db.get(Bot, bot_id)
                    if bot is None:
                        return
                    if bot.desired_state != "running" or bot.launch_mode != "polling":
                        return
                    runtime = ensure_runtime(db, bot)
                    now = utcnow()
                    runtime.last_poll_at = now
                    _clear_runtime_error(runtime)
                    if updates:
                        runtime.last_update_at = now
                    _set_bot_status(db, bot, "running", "Long polling active")

                    max_update_id = None
                    for raw_update in updates:
                        try:
                            with db.begin_nested():
                                process_update(db, bot, raw_update, source="polling")
                        except Exception as exc:  # noqa: BLE001
                            logger.exception(
                                "Failed to process update %s for bot %s",
                                raw_update.get("update_id"),
                                bot_id,
                            )
                            log_event(
                                db,
                                "update.processing_failed",
                                level="error",
                                bot_id=bot_id,
                                message=f"Failed to process Telegram update: {exc}",
                                details={"update_id": raw_update.get("update_id")},
                            )
                        update_id = raw_update.get("update_id")
                        if isinstance(update_id, int):
                            max_update_id = update_id if max_update_id is None else max(max_update_id, update_id)
                    if max_update_id is not None:
                        runtime.update_offset = max_update_id + 1
                backoff = 1.0
            except asyncio.CancelledError:
                raise
            except telegram.TelegramError as exc:
                if exc.status_code in (401, 403):
                    with session_scope() as db:
                        bot = db.get(Bot, bot_id)
                        if bot is None:
                            return
                        runtime = ensure_runtime(db, bot)
                        _set_runtime_error(db, runtime, exc.description)
                        _set_bot_status(
                            db,
                            bot,
                            "error",
                            f"Telegram rejected the token: {exc.description}",
                            level="error",
                        )
                    logger.error("Bot %s token rejected: %s", bot_id, exc.description)
                    await self._sleep(60)
                    continue
                if exc.status_code == 409:
                    logger.warning("Polling conflict for bot %s; clearing webhook", bot_id)
                    try:
                        await telegram.delete_webhook(token)
                    except telegram.TelegramError:
                        pass
                    await self._sleep(3)
                    continue
                with session_scope() as db:
                    bot = db.get(Bot, bot_id)
                    if bot is not None:
                        runtime = ensure_runtime(db, bot)
                        _set_runtime_error(db, runtime, exc.description)
                        _set_bot_status(
                            db,
                            bot,
                            "error",
                            f"Telegram connection issue: {exc.description}",
                            level="warning",
                        )
                logger.warning("Polling error for bot %s: %s", bot_id, exc.description)
                await self._sleep(backoff)
                backoff = min(30.0, backoff * 2)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Unexpected polling error for bot %s", bot_id)
                with session_scope() as db:
                    bot = db.get(Bot, bot_id)
                    if bot is not None:
                        runtime = ensure_runtime(db, bot)
                        _set_runtime_error(db, runtime, str(exc))
                        _set_bot_status(
                            db,
                            bot,
                            "error",
                            f"Polling crashed: {exc}",
                            level="error",
                        )
                await self._sleep(backoff)
                backoff = min(30.0, backoff * 2)

    # ------------------------------------------------------------------ AI queue

    def _claim_job(self) -> int | None:
        now = utcnow()
        with session_scope() as db:
            job = db.scalar(
                select(AIJob)
                .where(AIJob.status == "queued", AIJob.available_at <= now)
                .order_by(AIJob.available_at.asc(), AIJob.id.asc())
                .limit(1)
            )
            if job is None:
                return None
            job.status = "processing"
            job.attempts = (job.attempts or 0) + 1
            job.locked_by = WORKER_ID
            job.locked_at = now
            job.error = ""
            db.flush()
            return job.id

    async def _ai_queue_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                while len(self._ai_tasks) < max(1, AI_CONCURRENCY):
                    job_id = self._claim_job()
                    if job_id is None:
                        break
                    task = asyncio.create_task(self._process_job(job_id))
                    self._ai_tasks.add(task)
                    task.add_done_callback(self._ai_tasks.discard)
                if self._ai_tasks:
                    done, _pending = await asyncio.wait(
                        self._ai_tasks, timeout=0.5, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in done:
                        if task.cancelled():
                            continue
                        exc = task.exception()
                        if exc is not None:
                            logger.error("AI job task crashed: %s", exc)
                else:
                    await self._sleep(1)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("AI queue loop error")
                await self._sleep(2)

    async def _process_job(self, job_id: int) -> None:
        snapshot: dict[str, Any] | None = None
        try:
            with session_scope() as db:
                job = db.get(AIJob, job_id)
                if job is None or job.status != "processing" or job.locked_by != WORKER_ID:
                    return
                bot = db.get(Bot, job.bot_id)
                conversation = db.get(Conversation, job.conversation_id)
                inbound = db.get(Message, job.message_id)
                subscriber = db.get(Subscriber, conversation.subscriber_id) if conversation else None
                if bot is None or conversation is None or inbound is None or subscriber is None:
                    job.status = "failed"
                    job.error = "Related data is missing"
                    job.completed_at = utcnow()
                    return

                if bot.desired_state != "running":
                    job.status = "cancelled"
                    job.error = "Bot is stopped"
                    job.completed_at = utcnow()
                    return

                if conversation.context_reset_at and inbound.created_at < conversation.context_reset_at:
                    job.status = "cancelled"
                    job.error = "Conversation context was reset"
                    job.completed_at = utcnow()
                    return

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
                    job.status = "done"
                    job.error = "Skipped: the message was already answered"
                    job.completed_at = utcnow()
                    job.locked_by = None
                    job.locked_at = None
                    log_event(
                        db,
                        "ai.skipped",
                        bot_id=bot.id,
                        message="AI reply skipped because a reply already exists",
                        details={"job_id": job.id, "conversation_id": conversation.id},
                    )
                    return

                budget = budget_state(db, bot)
                if budget["exhausted"]:
                    job.status = "cancelled"
                    job.error = "Daily AI budget exhausted"
                    job.completed_at = utcnow()
                    job.error_type = "budget"
                    job.locked_by = None
                    job.locked_at = None
                    conversation.needs_reply = True
                    log_event(
                        db,
                        "ai.budget_exhausted",
                        level="warning",
                        bot_id=bot.id,
                        message=(
                            f"AI reply skipped for '{bot.name}': daily budget "
                            f"${budget['budget_usd']:.2f} exhausted"
                        ),
                        details={
                            "job_id": job.id,
                            "conversation_id": conversation.id,
                            "spent_today_usd": budget["spent_today_usd"],
                            "budget_usd": budget["budget_usd"],
                        },
                    )
                    return

                files = get_context_files(db, bot.id)
                context_text = build_context_text(bot, files)
                system_prompt = build_system_prompt(bot, context_text)
                history = build_history(db, bot, conversation, inbound.id)
                snapshot = {
                    "job_id": job.id,
                    "bot": bot,
                    "conversation_id": conversation.id,
                    "subscriber_id": subscriber.id,
                    "inbound_id": inbound.id,
                    "inbound_created_at": inbound.created_at,
                    "system_prompt": system_prompt,
                    "history": history,
                    "user_text": inbound.text,
                    "chat_id": subscriber.telegram_id,
                    "context_chars": len(context_text),
                }

            assert snapshot is not None
            bot = snapshot["bot"]
            try:
                result = await generate(
                    bot,
                    system_prompt=snapshot["system_prompt"],
                    history=snapshot["history"],
                    user_text=snapshot["user_text"],
                )
            except AIError as exc:
                await self._handle_ai_failure(
                    job_id,
                    exc.message,
                    retryable=exc.retryable,
                    provider=bot.ai_provider,
                    model=bot.ai_model,
                    error_type=classify_ai_error(exc),
                )
                return
            except Exception as exc:  # noqa: BLE001
                logger.exception("Unexpected AI error for job %s", job_id)
                await self._handle_ai_failure(
                    job_id,
                    f"Unexpected error: {exc}",
                    retryable=True,
                    provider=bot.ai_provider,
                    model=bot.ai_model,
                    error_type=classify_ai_error(exc),
                )
                return

            with session_scope() as db:
                job = db.get(AIJob, job_id)
                if job is None or job.status != "processing":
                    logger.info("Job %s was cancelled while the AI was working", job_id)
                    return
                bot = db.get(Bot, job.bot_id)
                conversation = db.get(Conversation, job.conversation_id)
                inbound = db.get(Message, job.message_id)
                subscriber = db.get(Subscriber, conversation.subscriber_id) if conversation else None
                if bot is None or conversation is None or inbound is None or subscriber is None:
                    job.status = "failed"
                    job.error = "Related data disappeared during generation"
                    job.completed_at = utcnow()
                    return
                if bot.desired_state != "running":
                    job.status = "cancelled"
                    job.error = "Bot was stopped during generation"
                    job.completed_at = utcnow()
                    return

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
                    job.status = "done"
                    job.error = "Skipped: an administrator replied first"
                    job.completed_at = utcnow()
                    job.locked_by = None
                    job.locked_at = None
                    log_event(
                        db,
                        "ai.skipped",
                        bot_id=bot.id,
                        message="AI reply discarded because a reply appeared during generation",
                        details={"job_id": job.id, "conversation_id": conversation.id},
                    )
                    return

                cost_usd = estimate_cost(
                    result.prompt_tokens,
                    result.completion_tokens,
                    load_pricing(db),
                    result.model,
                )
                message = create_outbound_message(
                    db,
                    bot,
                    conversation,
                    subscriber,
                    result.text,
                    sender="bot",
                    ai_generated=True,
                    in_reply_to=inbound.id,
                    meta={
                        "job_id": job.id,
                        "provider": result.provider,
                        "model": result.model,
                        "latency_ms": result.latency_ms,
                        "prompt_tokens": result.prompt_tokens,
                        "completion_tokens": result.completion_tokens,
                        "cost_usd": cost_usd,
                        "context_chars": snapshot["context_chars"],
                    },
                )
                job.status = "done"
                job.error = ""
                job.error_type = ""
                job.completed_at = utcnow()
                job.response_message_id = message.id
                job.latency_ms = result.latency_ms
                job.provider = result.provider
                job.model = result.model
                job.prompt_tokens = result.prompt_tokens
                job.completion_tokens = result.completion_tokens
                job.cost_usd = cost_usd
                job.locked_by = None
                job.locked_at = None
                self.jobs_processed += 1
                log_event(
                    db,
                    "ai.reply_generated",
                    bot_id=bot.id,
                    message=f"AI reply generated in {result.latency_ms} ms ({result.model})",
                    details={
                        "job_id": job.id,
                        "conversation_id": conversation.id,
                        "message_id": message.id,
                        "latency_ms": result.latency_ms,
                        "model": result.model,
                        "provider": result.provider,
                        "prompt_tokens": result.prompt_tokens,
                        "completion_tokens": result.completion_tokens,
                        "cost_usd": cost_usd,
                    },
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unhandled error in AI job %s", job_id)
            await self._handle_ai_failure(
                job_id,
                f"Worker error: {exc}",
                retryable=True,
                error_type="worker",
            )

    async def _handle_ai_failure(
        self,
        job_id: int,
        error: str,
        *,
        retryable: bool,
        provider: str | None = None,
        model: str | None = None,
        error_type: str = "other",
    ) -> None:
        try:
            with session_scope() as db:
                job = db.get(AIJob, job_id)
                if job is None:
                    return
                if job.status == "cancelled":
                    return
                if job.status != "processing":
                    return
                if provider:
                    job.provider = provider
                if model:
                    job.model = model
                job.error_type = error_type
                should_retry = retryable and job.attempts < job.max_attempts
                mark_job_failed(db, job, error, retry=should_retry)
                if not should_retry:
                    logger.error("AI job %s failed permanently: %s", job_id, error)
                else:
                    logger.warning("AI job %s failed, will retry: %s", job_id, error)
        except Exception:  # noqa: BLE001
            logger.exception("Could not persist AI job failure for job %s", job_id)

    # ------------------------------------------------------------------ campaigns

    async def _campaign_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                self._campaign_tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("Campaign loop error")
            await self._sleep(1.0)

    def _campaign_tick(self) -> None:
        now = utcnow()
        with session_scope() as db:
            due = list(
                db.scalars(
                    select(Campaign).where(
                        Campaign.status == "scheduled",
                        Campaign.scheduled_at.is_not(None),
                        Campaign.scheduled_at <= now,
                    )
                )
            )
            for campaign in due:
                campaign.status = "running"
                campaign.started_at = now
                log_event(
                    db,
                    "campaign.started",
                    bot_id=campaign.bot_id,
                    actor_type="system",
                    message=f"Started scheduled broadcast '{campaign.name}'",
                    details={"campaign_id": campaign.id},
                )

            running = list(db.scalars(select(Campaign).where(Campaign.status == "running")))
            for campaign in running:
                self._advance_campaign(db, campaign, now)

    def _advance_campaign(self, db, campaign: Campaign, now) -> None:
        """Reconcile finished sends, feed the outbox and update progress."""
        rows = db.execute(
            select(CampaignRecipient, Message)
            .join(Message, Message.id == CampaignRecipient.message_id)
            .where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.status.in_(("queued", "sending")),
                Message.status.in_(("sent", "failed", "cancelled")),
            )
        ).all()
        for recipient, message in rows:
            if message.status == "sent":
                recipient.status = "sent"
                recipient.sent_at = message.sent_at or now
            elif message.status == "failed":
                subscriber = db.get(Subscriber, recipient.subscriber_id)
                recipient.status = (
                    "blocked" if subscriber is not None and subscriber.is_blocked else "failed"
                )
                recipient.error = (message.error or "")[:2000]
            else:
                recipient.status = "cancelled"

        in_flight = (
            db.scalar(
                select(func.count())
                .select_from(CampaignRecipient)
                .where(
                    CampaignRecipient.campaign_id == campaign.id,
                    CampaignRecipient.status.in_(("queued", "sending")),
                )
            )
            or 0
        )
        slots = max(0, CAMPAIGN_BATCH - in_flight)
        if slots:
            pending = list(
                db.scalars(
                    select(CampaignRecipient)
                    .where(
                        CampaignRecipient.campaign_id == campaign.id,
                        CampaignRecipient.status == "pending",
                    )
                    .order_by(CampaignRecipient.id.asc())
                    .limit(slots)
                )
            )
            if pending:
                bot = db.get(Bot, campaign.bot_id)
                if bot is None:
                    campaign.status = "failed"
                    campaign.completed_at = now
                    log_event(
                        db,
                        "campaign.failed",
                        level="error",
                        bot_id=campaign.bot_id,
                        actor_type="system",
                        message=f"Broadcast '{campaign.name}' failed: bot no longer exists",
                        details={"campaign_id": campaign.id},
                    )
                    return
                for recipient in pending:
                    subscriber = db.get(Subscriber, recipient.subscriber_id)
                    if subscriber is None or subscriber.is_blocked:
                        recipient.status = "skipped"
                        continue
                    conversation = (
                        db.get(Conversation, recipient.conversation_id)
                        if recipient.conversation_id
                        else None
                    )
                    if conversation is None:
                        conversation = db.scalar(
                            select(Conversation).where(
                                Conversation.bot_id == campaign.bot_id,
                                Conversation.subscriber_id == subscriber.id,
                            )
                        )
                    if conversation is None:
                        conversation = Conversation(
                            bot_id=campaign.bot_id, subscriber_id=subscriber.id
                        )
                        db.add(conversation)
                        db.flush()
                    message = create_outbound_message(
                        db,
                        bot,
                        conversation,
                        subscriber,
                        campaign.message_text,
                        sender="admin",
                        mark_replied=False,
                        meta={
                            "campaign_id": campaign.id,
                            "campaign_name": campaign.name,
                            "broadcast": True,
                        },
                    )
                    recipient.conversation_id = conversation.id
                    recipient.message_id = message.id
                    recipient.status = "queued"

        # SessionLocal has autoflush disabled, so make progress visible to the
        # aggregate queries below (and to the next tick) explicitly.
        db.flush()
        counts = {
            status: amount
            for status, amount in db.execute(
                select(CampaignRecipient.status, func.count())
                .where(CampaignRecipient.campaign_id == campaign.id)
                .group_by(CampaignRecipient.status)
            ).all()
        }
        campaign.sent_count = counts.get("sent", 0)
        campaign.failed_count = counts.get("failed", 0) + counts.get("blocked", 0)
        campaign.cancelled_count = counts.get("cancelled", 0) + counts.get("skipped", 0)

        active = (
            counts.get("pending", 0) + counts.get("queued", 0) + counts.get("sending", 0)
        )
        if active == 0:
            campaign.status = "completed"
            campaign.completed_at = now
            log_event(
                db,
                "campaign.completed",
                bot_id=campaign.bot_id,
                actor_type="system",
                message=(
                    f"Broadcast '{campaign.name}' finished: "
                    f"{campaign.sent_count} sent, {campaign.failed_count} failed, "
                    f"{campaign.cancelled_count} skipped"
                ),
                details={
                    "campaign_id": campaign.id,
                    "sent": campaign.sent_count,
                    "failed": campaign.failed_count,
                    "cancelled": campaign.cancelled_count,
                },
            )

    # ------------------------------------------------------------------ outbox

    async def _wait_for_send_slot(self) -> None:
        while not self.stop_event.is_set():
            now = time.monotonic()
            while self._send_times and now - self._send_times[0] >= 1.0:
                self._send_times.popleft()
            if len(self._send_times) < OUTBOX_RATE_LIMIT:
                self._send_times.append(now)
                return
            await self._sleep(0.05)

    def _claim_outbox(self) -> int | None:
        now = utcnow()
        with session_scope() as db:
            row = db.scalar(
                select(OutboxMessage)
                .where(OutboxMessage.status == "queued", OutboxMessage.available_at <= now)
                .order_by(OutboxMessage.available_at.asc(), OutboxMessage.id.asc())
                .limit(1)
            )
            if row is None:
                return None
            row.status = "sending"
            row.attempts = (row.attempts or 0) + 1
            row.locked_by = WORKER_ID
            row.locked_at = now
            row.error = ""
            db.flush()
            return row.id

    async def _outbox_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                outbox_id = self._claim_outbox()
                if outbox_id is None:
                    await self._sleep(0.7)
                    continue
                await self._wait_for_send_slot()
                await self._deliver(outbox_id)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("Outbox loop error")
                await self._sleep(2)

    async def _deliver(self, outbox_id: int) -> None:
        with session_scope() as db:
            outbox = db.get(OutboxMessage, outbox_id)
            if outbox is None or outbox.status != "sending":
                return
            bot = db.get(Bot, outbox.bot_id)
            message = db.get(Message, outbox.message_id)
            if bot is None:
                outbox.status = "failed"
                outbox.error = "Bot no longer exists"
                return
            if message is not None and message.sender == "bot" and bot.desired_state != "running":
                outbox.status = "cancelled"
                outbox.error = "Bot is stopped"
                message.status = "cancelled"
                message.error = "Bot is stopped"
                return
            token = _token(bot)
            chat_id = outbox.chat_id
            text = outbox.text

        if not token:
            self._finish_outbox_failure(outbox_id, "Bot token is missing", permanent=True)
            return

        chunks = telegram.split_message(text)
        if not chunks:
            self._finish_outbox_failure(outbox_id, "Message text is empty", permanent=True)
            return
        last_message_id: int | None = None
        try:
            for chunk in chunks:
                sent = await telegram.send_message(token, chat_id, chunk)
                last_message_id = sent.get("message_id")
        except telegram.TelegramError as exc:
            permanent = exc.status_code in (400, 401, 403)
            if exc.status_code == 403:
                with session_scope() as db:
                    outbox = db.get(OutboxMessage, outbox_id)
                    if outbox is not None:
                        subscriber = db.scalar(
                            select(Subscriber).where(
                                Subscriber.bot_id == outbox.bot_id,
                                Subscriber.telegram_id == outbox.chat_id,
                            )
                        )
                        if subscriber is not None:
                            subscriber.is_blocked = True
                        log_event(
                            db,
                            "subscriber.blocked",
                            level="warning",
                            bot_id=outbox.bot_id,
                            message="User blocked the bot or deleted the chat",
                            details={"conversation_id": outbox.conversation_id},
                        )
            if exc.status_code == 401:
                with session_scope() as db:
                    outbox = db.get(OutboxMessage, outbox_id)
                    bot = db.get(Bot, outbox.bot_id) if outbox is not None else None
                    if bot is not None:
                        _set_bot_status(
                            db,
                            bot,
                            "error",
                            f"Telegram rejected the token: {exc.description}",
                            level="error",
                        )
            self._finish_outbox_failure(outbox_id, exc.description, permanent=permanent)
            logger.warning("Outbox %s delivery failed: %s", outbox_id, exc.description)
            return
        except Exception as exc:  # noqa: BLE001
            self._finish_outbox_failure(outbox_id, f"Unexpected delivery error: {exc}", permanent=False)
            logger.exception("Unexpected outbox error for %s", outbox_id)
            return

        with session_scope() as db:
            outbox = db.get(OutboxMessage, outbox_id)
            if outbox is None:
                return
            mark_outbound_sent(db, outbox, last_message_id)
            self.messages_sent += 1

    def _finish_outbox_failure(self, outbox_id: int, error: str, *, permanent: bool) -> None:
        with session_scope() as db:
            outbox = db.get(OutboxMessage, outbox_id)
            if outbox is None or outbox.status != "sending":
                return
            if not permanent and outbox.attempts < (outbox.max_attempts or OUTBOX_MAX_ATTEMPTS):
                delay = min(300, 3 * (2 ** max(0, outbox.attempts - 1)))
                outbox.status = "queued"
                outbox.available_at = utcnow() + timedelta(seconds=delay)
                outbox.error = error[:2000]
                outbox.locked_by = None
                outbox.locked_at = None
                message = db.get(Message, outbox.message_id)
                if message is not None:
                    message.status = "queued"
                    message.error = error[:2000]
                log_event(
                    db,
                    "message.send_retry",
                    level="warning",
                    bot_id=outbox.bot_id,
                    message=f"Message delivery failed, retry in {delay}s: {error}",
                    details={"message_id": outbox.message_id, "attempt": outbox.attempts},
                )
            else:
                mark_outbound_failed(db, outbox, error, permanent=True)


async def main() -> None:
    worker = Worker()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, worker.request_stop)
        except NotImplementedError:
            pass
    try:
        await worker.run()
    except asyncio.CancelledError:
        pass
    except Exception:  # noqa: BLE001
        logger.exception("Worker crashed")
        sys.exit(1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
