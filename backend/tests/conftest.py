"""Shared pytest fixtures.

Environment variables must be set before the application package is imported,
so the test database never touches the real `backend/data` directory.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TEST_DATA = Path(tempfile.mkdtemp(prefix="chatbot-studio-tests-"))
os.environ["DATA_DIR"] = str(_TEST_DATA)
os.environ["DB_PATH"] = str(_TEST_DATA / "app.db")
os.environ["APP_SECRET"] = "test-secret-not-for-production"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def auth(client):
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}
