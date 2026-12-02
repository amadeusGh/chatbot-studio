"""Broadcast campaign audience, scheduling and cancellation."""
from __future__ import annotations

from typing import Any


def _make_bot(client, auth, monkeypatch, name: str) -> int:
    async def fake_get_me(token: str) -> dict[str, Any]:
        return {
            "id": 987654321,
            "is_bot": True,
            "first_name": name,
            "username": "campaign_test_bot",
            "can_join_groups": False,
            "can_read_all_group_messages": False,
            "supports_inline_queries": False,
        }

    monkeypatch.setattr("app.routers.bots.telegram.get_me", fake_get_me)
    response = client.post(
        "/api/bots",
        headers=auth,
        json={
            "name": name,
            "token": "987654321:campaign-test-token",
            "launch_mode": "polling",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _seed_subscribers(bot_id: int, count: int) -> None:
    from app.database import SessionLocal
    from app.models import Bot, Conversation, Subscriber

    db = SessionLocal()
    try:
        bot = db.get(Bot, bot_id)
        for index in range(count):
            subscriber = Subscriber(
                bot_id=bot.id,
                telegram_id=5000 + index,
                first_name=f"Subscriber {index}",
                username=f"subscriber{index}",
            )
            db.add(subscriber)
            db.flush()
            db.add(Conversation(bot_id=bot.id, subscriber_id=subscriber.id))
        db.commit()
    finally:
        db.close()


def test_campaign_preview_create_and_cancel(client, auth, monkeypatch):
    bot_id = _make_bot(client, auth, monkeypatch, "Campaign Bot")
    _seed_subscribers(bot_id, 3)

    preview = client.post(
        f"/api/bots/{bot_id}/campaigns/preview",
        headers=auth,
        json={"segment_type": "all"},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["count"] == 3
    assert len(preview.json()["sample"]) == 3

    created = client.post(
        f"/api/bots/{bot_id}/campaigns",
        headers=auth,
        json={
            "name": "Launch",
            "message_text": "Hello everyone!",
            "segment_type": "all",
        },
    )
    assert created.status_code == 200, created.text
    campaign = created.json()
    assert campaign["status"] == "running"
    assert campaign["total_recipients"] == 3
    assert campaign["pending_count"] == 3
    campaign_id = campaign["id"]

    from worker import Worker

    worker = Worker()
    worker._campaign_tick()

    detail = client.get(f"/api/campaigns/{campaign_id}", headers=auth)
    assert detail.status_code == 200
    assert detail.json()["pending_count"] == 3

    recipients = client.get(
        f"/api/campaigns/{campaign_id}/recipients", headers=auth
    )
    assert recipients.status_code == 200
    assert recipients.json()["total"] == 3
    assert all(item["status"] == "queued" for item in recipients.json()["items"])

    cancelled = client.post(f"/api/campaigns/{campaign_id}/cancel", headers=auth)
    assert cancelled.status_code == 200, cancelled.text
    body = cancelled.json()
    assert body["status"] == "cancelled"
    assert body["cancelled_count"] == 3
    assert body["progress"] == 100

    # An active campaign cannot be deleted until it is cancelled.
    second = client.post(
        f"/api/bots/{bot_id}/campaigns",
        headers=auth,
        json={"name": "Delete me", "message_text": "Hi", "segment_type": "all"},
    )
    second_id = second.json()["id"]
    assert client.delete(f"/api/campaigns/{second_id}", headers=auth).status_code == 400
    assert client.post(f"/api/campaigns/{second_id}/cancel", headers=auth).status_code == 200
    assert client.delete(f"/api/campaigns/{second_id}", headers=auth).status_code == 200

    assert client.delete(f"/api/bots/{bot_id}", headers=auth).status_code == 200


def test_campaign_scheduling_and_tag_segment(client, auth, monkeypatch):
    bot_id = _make_bot(client, auth, monkeypatch, "Tag Campaign Bot")
    _seed_subscribers(bot_id, 2)

    tag = client.post(
        f"/api/bots/{bot_id}/tags",
        headers=auth,
        json={"name": "VIP", "color": "#6366f1"},
    )
    assert tag.status_code == 200, tag.text
    tag_id = tag.json()["id"]

    from app.database import SessionLocal
    from app.models import Conversation, ConversationTagMap

    db = SessionLocal()
    try:
        conversation = db.query(Conversation).filter(Conversation.bot_id == bot_id).first()
        db.add(ConversationTagMap(conversation_id=conversation.id, tag_id=tag_id))
        db.commit()
    finally:
        db.close()

    preview = client.post(
        f"/api/bots/{bot_id}/campaigns/preview",
        headers=auth,
        json={"segment_type": "tag", "segment_tag_id": tag_id},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["count"] == 1

    scheduled = client.post(
        f"/api/bots/{bot_id}/campaigns",
        headers=auth,
        json={
            "name": "VIP later",
            "message_text": "A special offer",
            "segment_type": "tag",
            "segment_tag_id": tag_id,
            "scheduled_at": "2030-01-01T10:00:00Z",
        },
    )
    assert scheduled.status_code == 200, scheduled.text
    assert scheduled.json()["status"] == "scheduled"
    assert scheduled.json()["total_recipients"] == 1

    campaign_id = scheduled.json()["id"]
    sent_now = client.post(f"/api/campaigns/{campaign_id}/send-now", headers=auth)
    assert sent_now.status_code == 200
    assert sent_now.json()["status"] == "running"

    assert client.delete(f"/api/bots/{bot_id}", headers=auth).status_code == 200
