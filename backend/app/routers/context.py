"""Context file management for bots."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..deps import get_current_admin, get_db
from ..models import Admin, Bot, ContextFile
from ..schemas import ContextTextIn, ContextUpdateIn
from ..serializers import serialize_context_file
from ..services.logs import log_event

router = APIRouter(prefix="/api/bots/{bot_id}/context", tags=["context"])

ALLOWED_EXTENSIONS = {".txt", ".md", ".markdown", ".text", ".rst"}
MAX_FILE_BYTES = 1_000_000
MAX_FILES = 50


def _bot(db: Session, bot_id: int) -> Bot:
    bot = db.get(Bot, bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    return bot


def _file(db: Session, bot_id: int, file_id: int) -> ContextFile:
    row = db.get(ContextFile, file_id)
    if row is None or row.bot_id != bot_id:
        raise HTTPException(status_code=404, detail="Context file not found")
    return row


@router.get("")
def list_files(
    bot_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    _bot(db, bot_id)
    files = list(
        db.scalars(
            select(ContextFile)
            .where(ContextFile.bot_id == bot_id)
            .order_by(ContextFile.created_at.asc(), ContextFile.id.asc())
        )
    )
    return {
        "items": [serialize_context_file(file, include_content=False) for file in files],
        "total_chars": sum(file.char_count or 0 for file in files),
        "max_files": MAX_FILES,
    }


@router.get("/{file_id}")
def get_file(
    bot_id: int,
    file_id: int,
    db: Session = Depends(get_db),
    _admin: Admin = Depends(get_current_admin),
):
    return serialize_context_file(_file(db, bot_id, file_id))


@router.post("/upload")
async def upload_files(
    bot_id: int,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = _bot(db, bot_id)
    existing = int(
        db.scalar(
            select(func.count(ContextFile.id)).where(ContextFile.bot_id == bot_id)
        )
        or 0
    )
    if existing + len(files) > MAX_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"A bot can have at most {MAX_FILES} context files",
        )

    created: list[ContextFile] = []
    for upload in files:
        filename = Path(upload.filename or "context.txt").name
        extension = Path(filename).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{extension}'. Upload .txt or .md files.",
            )
        raw = await upload.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=400, detail=f"'{filename}' is larger than 1 MB"
            )
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            content = raw.decode("utf-8", errors="replace")
        content = content.strip()
        if not content:
            continue
        row = ContextFile(
            bot_id=bot.id,
            filename=filename,
            content=content,
            char_count=len(content),
        )
        db.add(row)
        db.flush()
        created.append(row)
        log_event(
            db,
            "context.uploaded",
            bot_id=bot.id,
            actor_type="admin",
            actor_id=admin.id,
            message=f"Uploaded context file '{filename}' ({len(content)} chars)",
            details={"file_id": row.id, "char_count": len(content)},
        )

    if not created:
        raise HTTPException(status_code=400, detail="No readable text content found")
    db.commit()
    return {"items": [serialize_context_file(file) for file in created]}


@router.post("/text")
def create_text_file(
    bot_id: int,
    payload: ContextTextIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    bot = _bot(db, bot_id)
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Content cannot be empty")
    row = ContextFile(
        bot_id=bot.id,
        filename=Path(payload.filename).name,
        content=content,
        char_count=len(content),
    )
    db.add(row)
    db.flush()
    log_event(
        db,
        "context.created",
        bot_id=bot.id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Created context note '{row.filename}' ({row.char_count} chars)",
        details={"file_id": row.id},
    )
    db.commit()
    return serialize_context_file(row)


@router.patch("/{file_id}")
def update_file(
    bot_id: int,
    file_id: int,
    payload: ContextUpdateIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    row = _file(db, bot_id, file_id)
    if payload.filename is not None:
        row.filename = Path(payload.filename).name
    if payload.content is not None:
        content = payload.content.strip()
        if not content:
            raise HTTPException(status_code=400, detail="Content cannot be empty")
        row.content = content
        row.char_count = len(content)
    log_event(
        db,
        "context.updated",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Updated context file '{row.filename}'",
        details={"file_id": row.id, "char_count": row.char_count},
    )
    db.commit()
    return serialize_context_file(row)


@router.delete("/{file_id}")
def delete_file(
    bot_id: int,
    file_id: int,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    row = _file(db, bot_id, file_id)
    filename = row.filename
    db.delete(row)
    log_event(
        db,
        "context.deleted",
        bot_id=bot_id,
        actor_type="admin",
        actor_id=admin.id,
        message=f"Deleted context file '{filename}'",
        details={"file_id": file_id},
    )
    db.commit()
    return {"ok": True}
