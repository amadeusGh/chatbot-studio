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

    # Additive migrations for databases created before these columns existed.
    # SQLite cannot add a NOT NULL column without a default, so every new
    # column is either nullable or has one.
    with engine.connect() as conn:
        def ensure_column(table: str, column: str, ddl: str) -> None:
            existing = {
                row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")
            }
            if column not in existing:
                conn.exec_driver_sql(
                    f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"
                )

        ensure_column("bots", "ai_daily_budget_usd", "FLOAT DEFAULT 0")
        ensure_column("ai_jobs", "provider", "VARCHAR(30) DEFAULT ''")
        ensure_column("ai_jobs", "model", "VARCHAR(120) DEFAULT ''")
        ensure_column("ai_jobs", "prompt_tokens", "INTEGER")
        ensure_column("ai_jobs", "completion_tokens", "INTEGER")
        ensure_column("ai_jobs", "cost_usd", "FLOAT")
        ensure_column("ai_jobs", "error_type", "VARCHAR(40) DEFAULT ''")
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_ai_jobs_created ON ai_jobs(created_at)"
        )
        conn.commit()

    # Create FTS5 virtual table for message search (idempotent)
    with engine.connect() as conn:
        conn.exec_driver_sql(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS message_search USING fts5(
                message_id UNINDEXED,
                bot_id UNINDEXED,
                conversation_id UNINDEXED,
                text,
                sender UNINDEXED,
                created_at UNINDEXED
            )
            """
        )
        # Insert trigger: keeps FTS in sync with new messages
        conn.exec_driver_sql(
            """
            CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
                INSERT INTO message_search(message_id, bot_id, conversation_id, text, sender, created_at)
                VALUES (new.id, new.bot_id, new.conversation_id, new.text, new.sender, new.created_at);
            END;
            """
        )
        conn.commit()

    # Backfill existing messages into FTS (run once per init on an empty FTS table)
    with engine.connect() as conn:
        fts_empty = conn.exec_driver_sql(
            "SELECT count(*) FROM message_search"
        ).scalar() or 0
        if fts_empty == 0:
            conn.exec_driver_sql(
                """
                INSERT INTO message_search(message_id, bot_id, conversation_id, text, sender, created_at)
                SELECT id, bot_id, conversation_id, text, sender, created_at FROM messages
                """
            )
            conn.commit()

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
        if db.get(AppSetting, "ai_model_pricing") is None:
            from .services.usage import default_pricing_json

            db.add(AppSetting(key="ai_model_pricing", value=default_pricing_json()))
