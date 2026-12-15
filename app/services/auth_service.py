from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    SINGLE_ROLE,
    hash_password,
    verify_csrf_token,
    verify_password,
    verify_session_token,
)
from app.database import get_db
from app.models.user import User


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    """Authenticate an active single-operator user against MySQL."""
    clean_username = (username or "").strip()
    if not clean_username or not password:
        return None
    user = db.query(User).filter(User.username == clean_username).first()
    if user is None or not user.is_active or user.role != SINGLE_ROLE:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def get_authenticated_session(request: Request, db: Session) -> dict[str, Any] | None:
    """Validate cookie session token and confirm the operator account is active."""
    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    payload = verify_session_token(token)
    if payload is None:
        return None
    user = (
        db.query(User)
        .filter(
            User.username == payload["sub"],
            User.role == SINGLE_ROLE,
            User.is_active.is_(True),
        )
        .first()
    )
    if user is None:
        return None
    return payload


def require_authenticated_api(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """FastAPI dependency requiring an authenticated single-operator session."""
    session = get_authenticated_session(request, db)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autentikasi Pengelola Sistem diperlukan.",
        )
    return session


def require_authenticated_csrf_api(
    request: Request,
    session: dict[str, Any] = Depends(require_authenticated_api),
) -> dict[str, Any]:
    """FastAPI dependency requiring both authenticated session and valid X-CSRF-Token."""
    csrf_header = request.headers.get("X-CSRF-Token")
    if not verify_csrf_token(session.get("csrf"), csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token CSRF tidak valid.",
        )
    return session


def bootstrap_single_user(db: Session, username: str, password: str) -> tuple[User, bool]:
    """Idempotently provision the single pengelola_sistem account without overwriting."""
    clean_username = (username or "").strip()
    if len(clean_username) < 3 or len(clean_username) > 64 or any(c.isspace() for c in clean_username):
        raise ValueError("Username harus 3-64 karakter dan tidak boleh mengandung spasi.")

    existing = db.query(User).order_by(User.id.asc()).first()
    if existing is not None:
        if existing.username == clean_username:
            return existing, False
        raise ValueError(
            "Akun Pengelola Sistem sudah tersedia; prototype hanya mengizinkan satu akun."
        )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    user = User(
        username=clean_username,
        password_hash=hash_password(password),
        role=SINGLE_ROLE,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user, True
