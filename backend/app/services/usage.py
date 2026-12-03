"""AI usage, cost estimation and daily budget helpers.

Prices are stored in `AppSetting('ai_model_pricing')` as USD per one million
tokens. Matching is deliberately forgiving: a dated model such as
`gpt-4o-mini-2024-07-18` inherits the price of `gpt-4o-mini`; the longest
matching key wins so `gpt-4o` never shadows `gpt-4o-mini`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import AIJob, Bot, Message
from ..serializers import iso
from .system import get_setting, set_setting

PRICING_SETTING = "ai_model_pricing"

# USD per 1,000,000 tokens. Local models default to zero cost.
DEFAULT_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60},
    "gpt-4.1": {"input": 2.00, "output": 8.00},
    "o3-mini": {"input": 1.10, "output": 4.40},
    "claude-3-5-haiku": {"input": 0.80, "output": 4.00},
    "claude-3-5-sonnet": {"input": 3.00, "output": 15.00},
    "claude-sonnet-4": {"input": 3.00, "output": 15.00},
    "claude-opus-4": {"input": 15.00, "output": 75.00},
    "llama3.2": {"input": 0.0, "output": 0.0},
}


def default_pricing_json() -> str:
    return json.dumps(DEFAULT_PRICING, separators=(",", ":"), sort_keys=True)


def _clean_pricing(raw: Any) -> dict[str, dict[str, float]]:
    pricing: dict[str, dict[str, float]] = {}
    if not isinstance(raw, dict):
        return pricing
    for model, value in raw.items():
        name = str(model or "").strip()
        if not name or not isinstance(value, dict):
            continue
        try:
            input_price = float(value.get("input", 0) or 0)
            output_price = float(value.get("output", 0) or 0)
        except (TypeError, ValueError):
            continue
        if input_price < 0 or output_price < 0:
            continue
        pricing[name] = {
            "input": round(input_price, 6),
            "output": round(output_price, 6),
        }
    return pricing


def load_pricing(db: Session) -> dict[str, dict[str, float]]:
    raw = get_setting(db, PRICING_SETTING, "")
    if raw:
        try:
            parsed = _clean_pricing(json.loads(raw))
            if parsed:
                return parsed
        except (TypeError, ValueError):
            pass
    return {key: dict(value) for key, value in DEFAULT_PRICING.items()}


def pricing_items(db: Session) -> list[dict[str, Any]]:
    return [
        {
            "model": model,
            "input_per_million": price["input"],
            "output_per_million": price["output"],
        }
        for model, price in sorted(load_pricing(db).items(), key=lambda item: item[0].lower())
    ]


def save_pricing(db: Session, items: list[Any]) -> list[dict[str, Any]]:
    pricing: dict[str, dict[str, float]] = {}
    for item in items:
        if hasattr(item, "model_dump"):
            data = item.model_dump()
        elif isinstance(item, dict):
            data = item
        else:
            continue
        name = str(data.get("model") or "").strip()
        if not name:
            continue
        pricing[name] = {
            "input": max(0.0, round(float(data.get("input_per_million") or 0), 6)),
            "output": max(0.0, round(float(data.get("output_per_million") or 0), 6)),
        }
    if not pricing:
        pricing = {key: dict(value) for key, value in DEFAULT_PRICING.items()}
    set_setting(
        db,
        PRICING_SETTING,
        json.dumps(pricing, separators=(",", ":"), sort_keys=True),
    )
    return pricing_items(db)


def find_price(
    pricing: dict[str, dict[str, float]], model: str
) -> dict[str, float] | None:
    name = (model or "").strip().lower()
    if not name:
        return None
    if name in pricing:
        return pricing[name]
    best_length = -1
    best: dict[str, float] | None = None
    for key, price in pricing.items():
        candidate = key.strip().lower()
        if not candidate:
            continue
        if candidate in name or candidate.endswith(f"/{name}"):
            if len(candidate) > best_length:
                best_length = len(candidate)
                best = price
    return best


def estimate_cost(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    pricing: dict[str, dict[str, float]],
    model: str,
) -> float:
    price = find_price(pricing, model)
    if price is None:
        return 0.0
    prompt = max(0, int(prompt_tokens or 0))
    completion = max(0, int(completion_tokens or 0))
    cost = (
        prompt / 1_000_000 * float(price.get("input", 0))
        + completion / 1_000_000 * float(price.get("output", 0))
    )
    return round(cost, 8)


def classify_ai_error(error: Any = None, status_code: int | None = None) -> str:
    """Map provider failures to stable buckets for the error breakdown."""
    status = status_code
    if status is None and error is not None:
        status = getattr(error, "status_code", None)
    message = str(getattr(error, "message", error) or "").lower()

    if status == 429:
        return "rate_limit"
    if status in (401, 403):
        return "auth"
    if status == 408 or "timed out" in message or "timeout" in message:
        return "timeout"
    if status is not None and status >= 500:
        return "provider"
    if "network" in message or "connection" in message:
        return "network"
    if "empty response" in message:
        return "empty_response"
    if "unexpected response" in message:
        return "invalid_response"
    if "not configured" in message:
        return "not_configured"
    if "budget" in message:
        return "budget"
    return "other"


def start_of_today() -> datetime:
    now = utcnow()
    return datetime(now.year, now.month, now.day)


def bot_spend_today(db: Session, bot_id: int) -> float:
    value = db.scalar(
        select(func.sum(func.coalesce(AIJob.cost_usd, 0.0))).where(
            AIJob.bot_id == bot_id,
            AIJob.created_at >= start_of_today(),
        )
    )
    return round(float(value or 0.0), 6)


def budget_state(db: Session, bot: Bot) -> dict[str, Any]:
    budget = round(float(bot.ai_daily_budget_usd or 0.0), 4)
    spent = bot_spend_today(db, bot.id)
    enabled = budget > 0
    remaining = round(max(0.0, budget - spent), 6) if enabled else None
    return {
        "enabled": enabled,
        "budget_usd": budget,
        "spent_today_usd": spent,
        "remaining_usd": remaining,
        "exhausted": bool(enabled and spent >= budget),
    }


def _empty_usage_totals() -> dict[str, Any]:
    return {
        "requests": 0,
        "done": 0,
        "failed": 0,
        "success_rate": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "tokens": 0,
        "cost_usd": 0.0,
        "avg_latency_ms": None,
        "ai_replies": 0,
        "manual_replies": 0,
        "ai_share": None,
    }


def ai_usage_report(
    db: Session, *, days: int = 7, bot_id: int | None = None
) -> dict[str, Any]:
    days = max(1, min(days, 90))
    start = (utcnow() - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    job_filters = [AIJob.created_at >= start]
    if bot_id is not None:
        job_filters.append(AIJob.bot_id == bot_id)

    rows = db.execute(
        select(
            func.date(AIJob.created_at).label("day"),
            func.count(AIJob.id),
            func.sum(case((AIJob.status == "done", 1), else_=0)),
            func.sum(case((AIJob.status == "failed", 1), else_=0)),
            func.sum(func.coalesce(AIJob.prompt_tokens, 0)),
            func.sum(func.coalesce(AIJob.completion_tokens, 0)),
            func.sum(func.coalesce(AIJob.cost_usd, 0.0)),
        )
        .where(*job_filters)
        .group_by(func.date(AIJob.created_at))
    ).all()
    by_day = {
        str(day): {
            "requests": int(requests or 0),
            "done": int(done or 0),
            "failed": int(failed or 0),
            "prompt_tokens": int(prompt or 0),
            "completion_tokens": int(completion or 0),
            "cost_usd": float(cost or 0.0),
        }
        for day, requests, done, failed, prompt, completion, cost in rows
    }

    series: list[dict[str, Any]] = []
    for offset in range(days):
        current = start + timedelta(days=offset)
        key = current.strftime("%Y-%m-%d")
        day = by_day.get(key, {})
        prompt_tokens = int(day.get("prompt_tokens", 0))
        completion_tokens = int(day.get("completion_tokens", 0))
        series.append(
            {
                "date": key,
                "label": current.strftime("%b %d"),
                "requests": int(day.get("requests", 0)),
                "done": int(day.get("done", 0)),
                "errors": int(day.get("failed", 0)),
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "tokens": prompt_tokens + completion_tokens,
                "cost_usd": round(float(day.get("cost_usd", 0.0)), 6),
            }
        )

    totals = _empty_usage_totals()
    for day in series:
        totals["requests"] += day["requests"]
        totals["done"] += day["done"]
        totals["failed"] += day["errors"]
        totals["prompt_tokens"] += day["prompt_tokens"]
        totals["completion_tokens"] += day["completion_tokens"]
        totals["tokens"] += day["tokens"]
        totals["cost_usd"] += day["cost_usd"]
    totals["cost_usd"] = round(float(totals["cost_usd"]), 6)
    finished = totals["done"] + totals["failed"]
    totals["success_rate"] = (
        round(totals["done"] / finished * 100, 1) if finished else None
    )
    avg_latency = db.scalar(
        select(func.avg(AIJob.latency_ms)).where(
            *job_filters,
            AIJob.status == "done",
            AIJob.latency_ms.is_not(None),
        )
    )
    totals["avg_latency_ms"] = int(avg_latency) if avg_latency is not None else None

    message_filters = [
        Message.created_at >= start,
        Message.direction == "outbound",
    ]
    if bot_id is not None:
        message_filters.append(Message.bot_id == bot_id)
    broadcast = func.coalesce(func.json_extract(Message.meta, "$.broadcast"), 0)
    ai_replies = int(
        db.scalar(
            select(func.count(Message.id)).where(
                *message_filters, Message.ai_generated.is_(True)
            )
        )
        or 0
    )
    manual_replies = int(
        db.scalar(
            select(func.count(Message.id)).where(
                *message_filters,
                Message.sender == "admin",
                Message.ai_generated.is_(False),
                broadcast != 1,
            )
        )
        or 0
    )
    reply_total = ai_replies + manual_replies
    totals["ai_replies"] = ai_replies
    totals["manual_replies"] = manual_replies
    totals["ai_share"] = (
        round(ai_replies / reply_total * 100, 1) if reply_total else None
    )

    provider_expr = func.coalesce(func.nullif(AIJob.provider, ""), Bot.ai_provider)
    model_expr = func.coalesce(func.nullif(AIJob.model, ""), Bot.ai_model)
    model_rows = db.execute(
        select(
            provider_expr.label("provider"),
            model_expr.label("model"),
            func.count(AIJob.id),
            func.sum(func.coalesce(AIJob.prompt_tokens, 0) + func.coalesce(AIJob.completion_tokens, 0)),
            func.sum(func.coalesce(AIJob.cost_usd, 0.0)),
            func.sum(case((AIJob.status == "failed", 1), else_=0)),
            func.avg(
                case((AIJob.status == "done", AIJob.latency_ms), else_=None)
            ),
        )
        .join(Bot, Bot.id == AIJob.bot_id)
        .where(*job_filters)
        .group_by(provider_expr, model_expr)
        .order_by(func.sum(func.coalesce(AIJob.cost_usd, 0.0)).desc())
    ).all()
    models: list[dict[str, Any]] = []
    providers: dict[str, dict[str, Any]] = {}
    for provider, model, requests, tokens, cost, failures, latency in model_rows:
        provider_name = provider or "unknown"
        model_name = model or "unknown"
        cost_value = round(float(cost or 0.0), 6)
        tokens_value = int(tokens or 0)
        models.append(
            {
                "provider": provider_name,
                "model": model_name,
                "requests": int(requests or 0),
                "tokens": tokens_value,
                "cost_usd": cost_value,
                "failures": int(failures or 0),
                "avg_latency_ms": int(latency) if latency is not None else None,
            }
        )
        bucket = providers.setdefault(
            provider_name,
            {
                "provider": provider_name,
                "requests": 0,
                "tokens": 0,
                "cost_usd": 0.0,
                "failures": 0,
            },
        )
        bucket["requests"] += int(requests or 0)
        bucket["tokens"] += tokens_value
        bucket["cost_usd"] = round(bucket["cost_usd"] + cost_value, 6)
        bucket["failures"] += int(failures or 0)
    provider_rows = sorted(
        providers.values(), key=lambda item: item["cost_usd"], reverse=True
    )

    bot_rows = db.execute(
        select(
            AIJob.bot_id,
            Bot.name,
            Bot.ai_daily_budget_usd,
            func.count(AIJob.id),
            func.sum(func.coalesce(AIJob.prompt_tokens, 0) + func.coalesce(AIJob.completion_tokens, 0)),
            func.sum(func.coalesce(AIJob.cost_usd, 0.0)),
        )
        .join(Bot, Bot.id == AIJob.bot_id)
        .where(*job_filters)
        .group_by(AIJob.bot_id, Bot.name, Bot.ai_daily_budget_usd)
        .order_by(func.sum(func.coalesce(AIJob.cost_usd, 0.0)).desc())
    ).all()
    today_filters = [AIJob.created_at >= start_of_today()]
    if bot_id is not None:
        today_filters.append(AIJob.bot_id == bot_id)
    today_rows = {
        int(row_bot_id): round(float(row_cost or 0.0), 6)
        for row_bot_id, row_cost in db.execute(
            select(AIJob.bot_id, func.sum(func.coalesce(AIJob.cost_usd, 0.0)))
            .where(*today_filters)
            .group_by(AIJob.bot_id)
        ).all()
    }
    bots: list[dict[str, Any]] = []
    for row_bot_id, name, budget, requests, tokens, cost in bot_rows:
        budget_value = round(float(budget or 0.0), 4)
        spent_today = today_rows.get(int(row_bot_id), 0.0)
        enabled = budget_value > 0
        bots.append(
            {
                "id": int(row_bot_id),
                "name": name,
                "requests": int(requests or 0),
                "tokens": int(tokens or 0),
                "cost_usd": round(float(cost or 0.0), 6),
                "budget_usd": budget_value,
                "spent_today_usd": spent_today,
                "remaining_usd": (
                    round(max(0.0, budget_value - spent_today), 6)
                    if enabled
                    else None
                ),
                "exhausted": bool(enabled and spent_today >= budget_value),
            }
        )

    error_expr = func.coalesce(func.nullif(AIJob.error_type, ""), "other")
    error_rows = db.execute(
        select(error_expr, func.count(AIJob.id))
        .where(*job_filters, AIJob.status == "failed")
        .group_by(error_expr)
        .order_by(func.count(AIJob.id).desc())
    ).all()

    return {
        "days": days,
        "since": iso(start),
        "totals": totals,
        "series": series,
        "providers": provider_rows,
        "models": models,
        "bots": bots,
        "errors": [
            {"type": error_type, "count": int(count)} for error_type, count in error_rows
        ],
        "generated_at": iso(utcnow()),
    }
