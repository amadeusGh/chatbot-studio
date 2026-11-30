"""Event logging (audit trail) and process logging setup."""
from __future__ import annotations

import logging
import logging.handlers
from typing import Any

from sqlalchemy.orm import Session

from ..config import LOG_DIR
from ..models import EventLog


def setup_logging(name: str, filename: str, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(level)
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S"
    )

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)

    file_handler = logging.handlers.RotatingFileHandler(
        LOG_DIR / filename, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.propagate = False
    return logger


def log_event(
    db: Session,
    action: str,
    *,
    level: str = "info",
    message: str = "",
    bot_id: int | None = None,
    actor_type: str = "system",
    actor_id: str | int | None = None,
    details: dict[str, Any] | None = None,
) -> EventLog:
    """Add an audit event to the current transaction."""
    entry = EventLog(
        bot_id=bot_id,
        actor_type=actor_type,
        actor_id=str(actor_id) if actor_id is not None else None,
        action=action,
        level=level,
        message=message[:4000],
        details=details or {},
    )
    db.add(entry)
    return entry
