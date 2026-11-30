"""Administrator authentication endpoints."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..deps import get_current_admin, get_db
from ..models import Admin
from ..schemas import ChangePasswordIn, LoginIn
from ..security import create_token, hash_password, verify_password
from ..serializers import iso
from ..services.logs import log_event

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Very small in-memory brute-force guard. The platform is designed for a
# single admin, so this is enough to slow down password guessing.
_failed_attempts: dict[str, deque[float]] = defaultdict(deque)
_WINDOW_SECONDS = 600
_MAX_ATTEMPTS = 10


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate_limit(key: str) -> None:
    now = time.time()
    attempts = _failed_attempts[key]
    while attempts and now - attempts[0] > _WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= _MAX_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail="Too many failed sign-in attempts. Try again in a few minutes.",
        )


def _admin_payload(admin: Admin) -> dict:
    return {
        "id": admin.id,
        "username": admin.username,
        "display_name": admin.display_name,
        "last_login_at": iso(admin.last_login_at),
    }


@router.post("/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    key = _client_key(request)
    _check_rate_limit(key)

    admin = db.scalar(select(Admin).where(Admin.username == payload.username.strip()))
    if admin is None or not verify_password(payload.password, admin.password_hash):
        _failed_attempts[key].append(time.time())
        log_event(
            db,
            "admin.login_failed",
            level="warning",
            actor_type="anonymous",
            actor_id=key,
            message=f"Failed sign-in attempt for username '{payload.username}'",
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid username or password")

    _failed_attempts.pop(key, None)
    admin.last_login_at = utcnow()
    token = create_token(admin.id, admin.username)
    log_event(
        db,
        "admin.login",
        actor_type="admin",
        actor_id=admin.id,
        message=f"{admin.username} signed in",
    )
    db.commit()
    return {"token": token, "admin": _admin_payload(admin)}


@router.get("/me")
def me(admin: Admin = Depends(get_current_admin)):
    return _admin_payload(admin)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordIn,
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    if not verify_password(payload.current_password, admin.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if payload.current_password == payload.new_password:
        raise HTTPException(status_code=400, detail="New password must be different")
    admin.password_hash = hash_password(payload.new_password)
    log_event(
        db,
        "admin.password_changed",
        actor_type="admin",
        actor_id=admin.id,
        message="Administrator password changed",
    )
    db.commit()
    return {"ok": True}


@router.post("/logout")
def logout(
    db: Session = Depends(get_db),
    admin: Admin = Depends(get_current_admin),
):
    log_event(
        db,
        "admin.logout",
        actor_type="admin",
        actor_id=admin.id,
        message=f"{admin.username} signed out",
    )
    db.commit()
    return {"ok": True}
