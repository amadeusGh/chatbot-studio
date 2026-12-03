"""AI usage accounting, model pricing and daily budget fallback."""
from __future__ import annotations

import asyncio
from typing import Any


def _make_bot(client, auth, monkeypatch, **overrides) -> int:
    async def fake_get_me(token: str) -> dict[str, Any]:
        return {
            "id": 246813579,
            "is_bot": True,
            "first_name": "Usage Bot",
            "username": "usage_test_bot",
            "can_join_groups": False,
            "can_read_all_group_messages": False,
            "supports_inline_queries": False,
        }

    monkeypatch.setattr("app.routers.bots.telegram.get_me", fake_get_me)
    payload = {
        "name": "Usage Bot",
        "token": "246813579:usage-test-token",
        "launch_mode": "polling",
        "ai_provider": "openai",
        "ai_base_url": "https://api.openai.com/v1",
        "ai_model": "gpt-4o-mini",
        "ai_api_key": "sk-test",
        "ai_daily_budget_usd": 0.001,
    }
    payload.update(overrides)
    response = client.post("/api/bots", headers=auth, json=payload)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _seed_conversation(bot_id: int) -> tuple[int, int, int]:
    from app.database import SessionLocal
    from app.models import Bot, Conversation, Message, Subscriber
    from app.database import utcnow

    db = SessionLocal()
    try:
        bot = db.get(Bot, bot_id)
        bot.desired_state = "running"
        bot.status = "running"
        subscriber = Subscriber(
            bot_id=bot_id,
            telegram_id=880011,
            first_name="Usage Tester",
            username="usage_tester",
        )
        db.add(subscriber)
        db.flush()
        conversation = Conversation(bot_id=bot_id, subscriber_id=subscriber.id)
        db.add(conversation)
        db.flush()
        inbound = Message(
            bot_id=bot_id,
            conversation_id=conversation.id,
            subscriber_id=subscriber.id,
            direction="inbound",
            sender="user",
            text="How do I use this?",
            status="received",
            created_at=utcnow(),
        )
        db.add(inbound)
        db.commit()
        return bot_id, conversation.id, inbound.id
    finally:
        db.close()


def _make_job(bot_id: int, conversation_id: int, inbound_id: int, status: str) -> int:
    from app.database import SessionLocal
    from app.models import AIJob
    from worker import WORKER_ID

    db = SessionLocal()
    try:
        job = AIJob(
            bot_id=bot_id,
            conversation_id=conversation_id,
            message_id=inbound_id,
            status=status,
            attempts=1,
            locked_by=WORKER_ID if status == "processing" else None,
        )
        db.add(job)
        db.commit()
        return job.id
    finally:
        db.close()


def test_worker_records_usage_and_budget_falls_back_to_manual(client, auth, monkeypatch):
    bot_id = _make_bot(client, auth, monkeypatch)
    _, conversation_id, inbound_id = _seed_conversation(bot_id)
    job_id = _make_job(bot_id, conversation_id, inbound_id, "processing")

    async def fake_generate(bot, **kwargs):
        from app.services.ai import AIResult

        assert bot.id == bot_id
        return AIResult(
            text="Here is how it works.",
            model="gpt-4o-mini",
            prompt_tokens=1_000_000,
            completion_tokens=1_000_000,
            latency_ms=321,
            provider="openai",
        )

    monkeypatch.setattr("worker.generate", fake_generate)
    from worker import Worker

    asyncio.run(Worker()._process_job(job_id))

    from app.database import SessionLocal
    from app.models import AIJob, Conversation

    db = SessionLocal()
    try:
        job = db.get(AIJob, job_id)
        assert job.status == "done"
        assert job.provider == "openai"
        assert job.model == "gpt-4o-mini"
        assert job.prompt_tokens == 1_000_000
        assert job.completion_tokens == 1_000_000
        assert job.cost_usd == 0.75
        assert job.latency_ms == 321
        conversation = db.get(Conversation, conversation_id)
        assert conversation.needs_reply is False
    finally:
        db.close()

    usage = client.get("/api/stats/ai-usage?days=7", headers=auth)
    assert usage.status_code == 200, usage.text
    report = usage.json()
    assert report["totals"]["requests"] == 1
    assert report["totals"]["tokens"] == 2_000_000
    assert report["totals"]["cost_usd"] == 0.75
    assert report["totals"]["avg_latency_ms"] == 321
    assert report["totals"]["ai_replies"] == 1
    assert report["models"][0]["model"] == "gpt-4o-mini"
    bot_usage = next(item for item in report["bots"] if item["id"] == bot_id)
    assert bot_usage["exhausted"] is True
    assert bot_usage["spent_today_usd"] == 0.75

    # The next inbound message is left for a human instead of calling the AI.
    from app.database import SessionLocal as Session2
    from app.models import Bot, Conversation as Conv2, Message, Subscriber
    from app.database import utcnow
    from app.services.handling import enqueue_ai_job

    db = Session2()
    try:
        bot = db.get(Bot, bot_id)
        subscriber = db.query(Subscriber).filter(Subscriber.bot_id == bot_id).first()
        conversation = db.get(Conv2, conversation_id)
        follow_up = Message(
            bot_id=bot_id,
            conversation_id=conversation.id,
            subscriber_id=subscriber.id,
            direction="inbound",
            sender="user",
            text="Any update?",
            status="received",
            created_at=utcnow(),
        )
        db.add(follow_up)
        db.flush()
        conversation.needs_reply = True
        assert enqueue_ai_job(db, bot, conversation, follow_up) is None
        db.commit()
        assert conversation.needs_reply is True
    finally:
        db.close()

    assert client.delete(f"/api/bots/{bot_id}", headers=auth).status_code == 200


def test_ai_usage_breakdown_and_pricing_settings(client, auth, monkeypatch):
    bot_id = _make_bot(
        client, auth, monkeypatch, name="Analytics Bot", ai_daily_budget_usd=0
    )
    _, conversation_id, inbound_id = _seed_conversation(bot_id)

    from app.database import SessionLocal, utcnow
    from app.models import AIJob, Bot, Conversation, Message, Subscriber

    db = SessionLocal()
    try:
        conversation = db.get(Conversation, conversation_id)
        subscriber = db.query(Subscriber).filter(Subscriber.bot_id == bot_id).first()
        db.add(
            AIJob(
                bot_id=bot_id,
                conversation_id=conversation_id,
                message_id=inbound_id,
                status="done",
                provider="openai",
                model="gpt-4o-mini",
                prompt_tokens=1000,
                completion_tokens=500,
                cost_usd=0.00045,
                latency_ms=250,
                created_at=utcnow(),
            )
        )
        db.add(
            Message(
                bot_id=bot_id,
                conversation_id=conversation_id,
                subscriber_id=subscriber.id,
                direction="outbound",
                sender="bot",
                text="AI answer",
                status="sent",
                ai_generated=True,
                created_at=utcnow(),
            )
        )
        db.add(
            Message(
                bot_id=bot_id,
                conversation_id=conversation_id,
                subscriber_id=subscriber.id,
                direction="outbound",
                sender="admin",
                text="Manual answer",
                status="sent",
                ai_generated=False,
                created_at=utcnow(),
            )
        )
        db.add(
            Message(
                bot_id=bot_id,
                conversation_id=conversation_id,
                subscriber_id=subscriber.id,
                direction="outbound",
                sender="admin",
                text="Broadcast",
                status="sent",
                ai_generated=False,
                meta={"broadcast": True},
                created_at=utcnow(),
            )
        )
        failed_inbound = Message(
            bot_id=bot_id,
            conversation_id=conversation_id,
            subscriber_id=subscriber.id,
            direction="inbound",
            sender="user",
            text="A second question",
            status="received",
            created_at=utcnow(),
        )
        db.add(failed_inbound)
        db.flush()
        db.add(
            AIJob(
                bot_id=bot_id,
                conversation_id=conversation_id,
                message_id=failed_inbound.id,
                status="failed",
                provider="openai",
                model="gpt-4o-mini",
                error_type="rate_limit",
                error="429 too many requests",
                created_at=utcnow(),
            )
        )
        db.commit()
    finally:
        db.close()

    report = client.get("/api/stats/ai-usage?days=7", headers=auth).json()
    assert report["totals"]["ai_replies"] == 1
    assert report["totals"]["manual_replies"] == 1
    assert report["totals"]["ai_share"] == 50.0
    assert report["errors"] == [{"type": "rate_limit", "count": 1}]
    assert report["providers"][0]["provider"] == "openai"
    assert report["models"][0]["tokens"] == 1500

    updated = client.put(
        "/api/settings/ai-pricing",
        headers=auth,
        json={
            "items": [
                {
                    "model": "custom-chat",
                    "input_per_million": 1.25,
                    "output_per_million": 5.0,
                }
            ]
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["items"] == [
        {
            "model": "custom-chat",
            "input_per_million": 1.25,
            "output_per_million": 5.0,
        }
    ]
    assert any(
        item["model"] == "custom-chat"
        for item in client.get("/api/settings", headers=auth).json()["ai_pricing"]
    )

    # Restore the default table for other tests in the same session.
    from app.services.usage import DEFAULT_PRICING

    db = SessionLocal()
    try:
        from app.services.usage import save_pricing

        save_pricing(
            db,
            [
                {
                    "model": model,
                    "input_per_million": price["input"],
                    "output_per_million": price["output"],
                }
                for model, price in DEFAULT_PRICING.items()
            ],
        )
        db.commit()
    finally:
        db.close()

    assert client.delete(f"/api/bots/{bot_id}", headers=auth).status_code == 200
