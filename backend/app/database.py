"""Database engine, session factory and bootstrap helpers."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .config import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
    pool_pre_ping=True,
    future=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def utcnow() -> datetime:
    """Naive UTC timestamp used consistently across the database."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


@contextmanager
def session_scope() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    from . import models  # noqa: F401  (register mappings)
    from .models import Admin, AppSetting
    from .security import hash_password

    models.Base.metadata.create_all(bind=engine)

    with session_scope() as db:
        admin = db.query(Admin).filter(Admin.username == "admin").first()
        if admin is None:
            default_password = "admin123"
            db.add(
                Admin(
                    username="admin",
                    password_hash=hash_password(default_password),
                    display_name="Administrator",
                )
            )
        if db.get(AppSetting, "public_base_url") is None:
            db.add(AppSetting(key="public_base_url", value=""))
        if db.get(AppSetting, "default_ai_base_url") is None:
            db.add(AppSetting(key="default_ai_base_url", value="https://api.openai.com/v1"))
