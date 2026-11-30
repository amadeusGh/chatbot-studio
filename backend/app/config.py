"""Application configuration and filesystem paths."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
LOG_DIR = DATA_DIR / "logs"
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "app.db"))

DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH}")

# CORS origins used by the Vite dev server. In production the SPA is served
# by FastAPI itself, so no cross-origin requests are made.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173",
    ).split(",")
    if origin.strip()
]

TOKEN_TTL_HOURS = int(os.getenv("TOKEN_TTL_HOURS", "72"))

# How many messages a single AI job may process before giving up.
AI_MAX_ATTEMPTS = int(os.getenv("AI_MAX_ATTEMPTS", "3"))
OUTBOX_MAX_ATTEMPTS = int(os.getenv("OUTBOX_MAX_ATTEMPTS", "5"))
AI_CONCURRENCY = int(os.getenv("AI_CONCURRENCY", "2"))
HISTORY_DEFAULT = int(os.getenv("HISTORY_DEFAULT", "12"))
CONTEXT_MAX_CHARS_DEFAULT = int(os.getenv("CONTEXT_MAX_CHARS_DEFAULT", "24000"))


def _load_secret() -> str:
    """Persist a generated secret so tokens survive restarts."""
    env_secret = os.getenv("APP_SECRET")
    if env_secret:
        return env_secret
    secret_file = DATA_DIR / "secret.key"
    if secret_file.exists():
        value = secret_file.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = secrets.token_urlsafe(48)
    secret_file.write_text(value, encoding="utf-8")
    try:
        secret_file.chmod(0o600)
    except OSError:
        pass
    return value


APP_SECRET = _load_secret()
