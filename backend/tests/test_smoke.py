"""Smoke tests covering auth, bots, context and read-only dashboards."""
from __future__ import annotations

from typing import Any


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_auth_is_required(client):
    assert client.get("/api/bots").status_code == 401
    assert client.get("/api/stats/overview").status_code == 401
    assert client.get("/api/settings").status_code == 401


def test_login_and_current_admin(client, auth):
    assert client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "wrong-password"},
    ).status_code == 401

    response = client.get("/api/auth/me", headers=auth)
    assert response.status_code == 200
    assert response.json()["username"] == "admin"


def test_dashboard_endpoints(client, auth):
    overview = client.get("/api/stats/overview", headers=auth)
    assert overview.status_code == 200
    data = overview.json()
    assert "bots" in data and "conversations" in data and "queue" in data

    activity = client.get("/api/stats/activity?days=7", headers=auth)
    assert activity.status_code == 200
    assert len(activity.json()["items"]) == 7

    settings = client.get("/api/settings", headers=auth)
    assert settings.status_code == 200
    assert "public_base_url" in settings.json()

    logs = client.get("/api/logs?page=1&page_size=10", headers=auth)
    assert logs.status_code == 200
    assert "items" in logs.json()


def test_bot_lifecycle_and_context(client, auth, monkeypatch):
    async def fake_get_me(token: str) -> dict[str, Any]:
        assert token
        return {
            "id": 123456789,
            "is_bot": True,
            "first_name": "Smoke Test",
            "username": "smoke_test_bot",
            "can_join_groups": False,
            "can_read_all_group_messages": False,
            "supports_inline_queries": False,
        }

    monkeypatch.setattr("app.routers.bots.telegram.get_me", fake_get_me)

    created = client.post(
        "/api/bots",
        headers=auth,
        json={
            "name": "Smoke Test Bot",
            "token": "123456789:smoke-test-token",
            "launch_mode": "polling",
            "description": "Created by the automated smoke test.",
            "ai_provider": "openai",
            "ai_base_url": "https://api.openai.com/v1",
            "ai_model": "gpt-4o-mini",
            "ai_api_key": "sk-test",
        },
    )
    assert created.status_code == 200, created.text
    bot = created.json()
    bot_id = bot["id"]
    assert bot["telegram_username"] == "smoke_test_bot"

    listed = client.get("/api/bots", headers=auth)
    assert listed.status_code == 200
    assert any(item["id"] == bot_id for item in listed.json()["items"])

    detail = client.get(f"/api/bots/{bot_id}", headers=auth)
    assert detail.status_code == 200
    assert detail.json()["name"] == "Smoke Test Bot"

    updated = client.patch(
        f"/api/bots/{bot_id}",
        headers=auth,
        json={"description": "Updated by the smoke test.", "ai_temperature": 0.2},
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "Updated by the smoke test."

    note = client.post(
        f"/api/bots/{bot_id}/context/text",
        headers=auth,
        json={
            "filename": "smoke.md",
            "content": "The smoke test support desk is open Monday to Friday.",
        },
    )
    assert note.status_code == 200, note.text
    file_id = note.json()["id"]

    files = client.get(f"/api/bots/{bot_id}/context", headers=auth)
    assert files.status_code == 200
    assert any(item["id"] == file_id for item in files.json()["items"])

    deleted_file = client.delete(f"/api/bots/{bot_id}/context/{file_id}", headers=auth)
    assert deleted_file.status_code == 200

    deleted = client.delete(f"/api/bots/{bot_id}", headers=auth)
    assert deleted.status_code == 200
    assert client.get(f"/api/bots/{bot_id}", headers=auth).status_code == 404
