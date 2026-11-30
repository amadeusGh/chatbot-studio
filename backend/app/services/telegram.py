"""Minimal async client for the Telegram Bot API."""
from __future__ import annotations

import os
from typing import Any

import httpx

# Override with TELEGRAM_API_BASE when running a local Bot API server or tests.
TELEGRAM_API = os.getenv("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/")
MESSAGE_LIMIT = 4000


class TelegramError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        description: str | None = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.description = description or message
        self.retry_after = retry_after


def split_message(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """Split long messages on paragraph / line / word boundaries."""
    text = text or ""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        window = remaining[:limit]
        cut = window.rfind("\n\n")
        if cut < limit // 2:
            cut = window.rfind("\n")
        if cut < limit // 2:
            cut = window.rfind(" ")
        if cut < limit // 2:
            cut = limit
        chunks.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
    return [chunk for chunk in chunks if chunk]


async def call(
    token: str,
    method: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float = 40.0,
) -> Any:
    url = f"{TELEGRAM_API}/bot{token}/{method}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, json=payload or {})
    except httpx.TimeoutException as exc:
        raise TelegramError("Telegram API request timed out") from exc
    except httpx.HTTPError as exc:
        raise TelegramError(f"Telegram API network error: {exc}") from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise TelegramError(
            f"Telegram API returned HTTP {response.status_code}",
            status_code=response.status_code,
        ) from exc

    if not data.get("ok"):
        description = data.get("description", "Unknown Telegram error")
        retry_after = (data.get("parameters") or {}).get("retry_after")
        raise TelegramError(
            description,
            status_code=response.status_code,
            description=description,
            retry_after=retry_after,
        )
    return data.get("result")


async def get_me(token: str) -> dict[str, Any]:
    return await call(token, "getMe", timeout=15.0)


async def get_updates(
    token: str,
    offset: int,
    *,
    timeout: int = 25,
    allowed_updates: list[str] | None = None,
) -> list[dict[str, Any]]:
    payload: dict[str, Any] = {
        "offset": offset,
        "timeout": timeout,
        "allowed_updates": allowed_updates or ["message"],
    }
    return await call(token, "getUpdates", payload, timeout=timeout + 15)


async def send_message(
    token: str, chat_id: int, text: str, *, reply_to: int | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": True,
    }
    if reply_to:
        payload["reply_to_message_id"] = reply_to
        payload["allow_sending_without_reply"] = True
    return await call(token, "sendMessage", payload, timeout=30.0)


async def set_webhook(
    token: str, url: str, secret_token: str, *, drop_pending: bool = False
) -> bool:
    payload: dict[str, Any] = {
        "url": url,
        "secret_token": secret_token,
        "allowed_updates": ["message"],
        "drop_pending_updates": drop_pending,
    }
    return bool(await call(token, "setWebhook", payload, timeout=20.0))


async def delete_webhook(token: str, *, drop_pending: bool = False) -> bool:
    return bool(
        await call(
            token,
            "deleteWebhook",
            {"drop_pending_updates": drop_pending},
            timeout=20.0,
        )
    )


async def get_webhook_info(token: str) -> dict[str, Any]:
    return await call(token, "getWebhookInfo", timeout=15.0)


async def set_commands(token: str, commands: list[dict[str, str]]) -> bool:
    return bool(await call(token, "setMyCommands", {"commands": commands}, timeout=15.0))
