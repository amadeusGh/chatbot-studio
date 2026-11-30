"""OpenAI-compatible and Anthropic chat completion clients."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..models import Bot
from ..security import decrypt_secret

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://localhost:11434/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "custom": "",
}


class AIError(Exception):
    def __init__(self, message: str, *, retryable: bool = True, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.status_code = status_code


@dataclass
class AIResult:
    text: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int = 0
    provider: str = "openai"


def ai_is_configured(bot: Bot) -> bool:
    return bool((bot.ai_base_url or "").strip() and (bot.ai_model or "").strip())


def build_context_text(bot: Bot, files: list[Any]) -> str:
    if not files:
        return ""
    limit = max(1000, bot.context_max_chars or 24000)
    parts: list[str] = []
    used = 0
    for file in files:
        header = f"\n### {file.filename}\n"
        body = (file.content or "").strip()
        remaining = limit - used - len(header)
        if remaining <= 0:
            break
        if len(body) > remaining:
            body = body[:remaining] + "\n[context truncated]"
        parts.append(header + body)
        used += len(header) + len(body)
    return "".join(parts)


def build_system_prompt(bot: Bot, context_text: str) -> str:
    base = (bot.system_prompt or "You are a helpful assistant.").strip()
    if not context_text:
        return base
    return (
        f"{base}\n\n"
        "Use the reference material below when it is relevant. "
        "If the answer is not in the reference material, say so honestly instead of inventing details.\n"
        "--- REFERENCE CONTEXT ---\n"
        f"{context_text}\n"
        "--- END OF REFERENCE CONTEXT ---"
    )


def _merge_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    merged: list[dict[str, str]] = []
    for item in messages:
        if not item.get("content"):
            continue
        if merged and merged[-1]["role"] == item["role"]:
            merged[-1]["content"] += "\n\n" + item["content"]
        else:
            merged.append(dict(item))
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    return merged


async def generate(
    bot: Bot,
    *,
    system_prompt: str,
    history: list[dict[str, str]],
    user_text: str,
) -> AIResult:
    if not ai_is_configured(bot):
        raise AIError(
            "AI provider is not configured (base URL and model are required).",
            retryable=False,
        )

    messages = _merge_messages(
        [*history, {"role": "user", "content": user_text}]
    )
    if not messages:
        messages = [{"role": "user", "content": user_text}]

    api_key = decrypt_secret(bot.ai_api_key_encrypted)
    started = time.monotonic()

    if bot.ai_provider == "anthropic":
        result = await _call_anthropic(bot, system_prompt, messages, api_key)
    else:
        result = await _call_openai(bot, system_prompt, messages, api_key)

    result.latency_ms = int((time.monotonic() - started) * 1000)
    return result


def _endpoint(base_url: str, path: str) -> str:
    base = (base_url or "").rstrip("/")
    if base.endswith(path):
        return base
    return f"{base}/{path.lstrip('/')}"


def _error_message(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                return str(error.get("message") or error)
            if error:
                return str(error)
            if data.get("message"):
                return str(data["message"])
    except ValueError:
        pass
    text = response.text.strip()
    return text[:500] if text else f"HTTP {response.status_code}"


async def _call_openai(
    bot: Bot, system_prompt: str, messages: list[dict[str, str]], api_key: str
) -> AIResult:
    url = _endpoint(bot.ai_base_url, "chat/completions")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload: dict[str, Any] = {
        "model": bot.ai_model,
        "messages": [{"role": "system", "content": system_prompt}, *messages],
        "temperature": bot.ai_temperature,
        "max_tokens": bot.ai_max_tokens,
        "stream": False,
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise AIError("AI provider request timed out.") from exc
    except httpx.HTTPError as exc:
        raise AIError(f"AI provider network error: {exc}") from exc

    if response.status_code >= 400:
        retryable = response.status_code in (408, 409, 429) or response.status_code >= 500
        raise AIError(
            f"AI provider error ({response.status_code}): {_error_message(response)}",
            retryable=retryable,
            status_code=response.status_code,
        )

    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        text = (content or "").strip()
        usage = data.get("usage") or {}
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AIError("AI provider returned an unexpected response.") from exc

    if not text:
        raise AIError("AI provider returned an empty response.", retryable=True)

    return AIResult(
        text=text,
        model=data.get("model") or bot.ai_model,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        provider=bot.ai_provider,
    )


async def _call_anthropic(
    bot: Bot, system_prompt: str, messages: list[dict[str, str]], api_key: str
) -> AIResult:
    url = _endpoint(bot.ai_base_url, "messages")
    headers = {
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
    }
    if api_key:
        headers["x-api-key"] = api_key
    payload: dict[str, Any] = {
        "model": bot.ai_model,
        "system": system_prompt,
        "messages": messages,
        "temperature": bot.ai_temperature,
        "max_tokens": bot.ai_max_tokens,
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise AIError("AI provider request timed out.") from exc
    except httpx.HTTPError as exc:
        raise AIError(f"AI provider network error: {exc}") from exc

    if response.status_code >= 400:
        retryable = response.status_code in (408, 409, 429) or response.status_code >= 500
        raise AIError(
            f"AI provider error ({response.status_code}): {_error_message(response)}",
            retryable=retryable,
            status_code=response.status_code,
        )

    try:
        data = response.json()
        blocks = data.get("content") or []
        text = "".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        usage = data.get("usage") or {}
    except (ValueError, TypeError) as exc:
        raise AIError("AI provider returned an unexpected response.") from exc

    if not text:
        raise AIError("AI provider returned an empty response.", retryable=True)

    return AIResult(
        text=text,
        model=data.get("model") or bot.ai_model,
        prompt_tokens=usage.get("input_tokens"),
        completion_tokens=usage.get("output_tokens"),
        provider=bot.ai_provider,
    )
