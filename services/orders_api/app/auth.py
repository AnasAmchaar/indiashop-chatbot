"""Authentication helpers: email-OTP generation + JWT issuing/verification.

The flow is intentionally simple so it can run without any external provider:

    POST /auth/request-otp   ->   6-digit code (shown in logs + response when OTP_DEV_MODE=true)
    POST /auth/verify-otp    ->   { access_token, email, expires_at }

The access token is a signed JWT with claims: ``sub`` (email), ``name`` and ``exp``.
Callers attach it as ``Authorization: Bearer <token>`` to any endpoint guarded by
``get_current_user``. ``get_optional_user`` is provided for endpoints that tailor
their response when a user is known but do not require auth.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import User

_bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# OTP helpers
# ---------------------------------------------------------------------------

def generate_otp(length: int = 6) -> str:
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_otp(email: str, code: str) -> str:
    """Hash an OTP code pinned to the user's email + the server secret.

    HMAC-SHA256 is fast (so verification stays snappy), deterministic (so we
    can compare the stored hash to the hash of an incoming code) and pinned
    to ``JWT_SECRET`` so a leaked DB cannot be used to brute-force codes
    without also leaking the secret.
    """
    key = settings.jwt_secret.encode("utf-8")
    msg = f"{email.lower().strip()}|{code}".encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def otp_expires_at() -> datetime:
    return datetime.utcnow() + timedelta(seconds=settings.otp_expires_seconds)


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------

def create_access_token(email: str, name: Optional[str] = None) -> tuple[str, datetime]:
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expires_min)
    payload: dict = {
        "sub": email.lower().strip(),
        "exp": int(expires_at.timestamp()),
    }
    if name:
        payload["name"] = name
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_at


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired token: {e}",
        ) from e


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    payload = decode_token(credentials.credentials)
    email = payload.get("sub")
    if not email:
        raise HTTPException(status_code=401, detail="Token has no subject")

    user = db.get(User, email)
    if not user:
        user = User(email=email, name=payload.get("name"))
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def get_optional_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Optional[User]:
    if credentials is None:
        return None
    try:
        payload = decode_token(credentials.credentials)
    except HTTPException:
        return None
    email = payload.get("sub")
    if not email:
        return None
    return db.get(User, email)


def require_self(user: User, email: str) -> None:
    """Raise 403 unless the authenticated user matches the path email.

    Keeps /customers/{email}/orders strictly owner-readable.
    """
    if user.email.lower() != email.lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only read your own resources.",
        )
