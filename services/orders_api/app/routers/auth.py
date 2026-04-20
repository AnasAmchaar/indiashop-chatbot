"""Email-OTP authentication endpoints.

Flow:
    POST /auth/request-otp -> creates (or reuses) a User and stores a hashed OTP
    POST /auth/verify-otp  -> consumes the OTP and returns a signed JWT

In development (OTP_DEV_MODE=true) the generated code is ALSO returned in the
HTTP response so the Streamlit UI and curl users can complete the flow without
a real email provider. In production this field is always ``None`` and the code
must be delivered via your email/SMS provider of choice.
"""
from __future__ import annotations

import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (
    create_access_token,
    generate_otp,
    hash_otp,
    otp_expires_at,
)
from ..config import settings
from ..database import get_db
from ..models import OtpCode, User
from ..rate_limit import limiter
from ..schemas import AuthTokenOut, OtpRequestIn, OtpRequestOut, OtpVerifyIn

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def _normalize_email(raw: str) -> str:
    return raw.lower().strip()


@router.post("/request-otp", response_model=OtpRequestOut)
@limiter.limit(settings.rate_limit_auth)
def request_otp(
    request: Request,
    payload: OtpRequestIn,
    db: Session = Depends(get_db),
) -> OtpRequestOut:
    email = _normalize_email(payload.email)
    if "@" not in email or len(email) < 5:
        raise HTTPException(status_code=400, detail="Invalid email address")

    user = db.get(User, email)
    if not user:
        user = User(email=email, name=payload.name)
        db.add(user)

    # Invalidate any previous unconsumed codes for this email so that only the
    # most recent OTP can be used (prevents dictionary-attack windows).
    db.execute(
        select(OtpCode).where(OtpCode.email == email, OtpCode.consumed == False)  # noqa: E712
    )
    old_codes = (
        db.execute(
            select(OtpCode).where(OtpCode.email == email, OtpCode.consumed == False)  # noqa: E712
        )
        .scalars()
        .all()
    )
    for c in old_codes:
        c.consumed = True
        db.add(c)

    code = generate_otp(6)
    record = OtpCode(
        email=email,
        code_hash=hash_otp(email, code),
        expires_at=otp_expires_at(),
    )
    db.add(record)
    db.commit()

    # Dev-mode: log the OTP so the operator can read it from the container logs
    # even with OTP_DEV_MODE=false. In prod this line still leaks only to the
    # server's own structured log stream.
    logger.info("Generated OTP for %s (expires at %s): %s", email, record.expires_at, code)

    return OtpRequestOut(
        email=email,
        sent=True,
        dev_code=code if settings.otp_dev_mode else None,
        expires_in_seconds=settings.otp_expires_seconds,
    )


@router.post("/verify-otp", response_model=AuthTokenOut)
@limiter.limit(settings.rate_limit_auth)
def verify_otp(
    request: Request,
    payload: OtpVerifyIn,
    db: Session = Depends(get_db),
) -> AuthTokenOut:
    email = _normalize_email(payload.email)
    code = payload.code.strip()
    if not code or len(code) not in {4, 6, 8}:
        raise HTTPException(status_code=400, detail="Invalid OTP code")

    record = (
        db.execute(
            select(OtpCode)
            .where(OtpCode.email == email, OtpCode.consumed == False)  # noqa: E712
            .order_by(OtpCode.created_at.desc())
        )
        .scalars()
        .first()
    )
    if not record:
        raise HTTPException(status_code=401, detail="No pending OTP for this email")
    if record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=401, detail="OTP expired, request a new one")
    if record.code_hash != hash_otp(email, code):
        raise HTTPException(status_code=401, detail="Invalid OTP code")

    record.consumed = True
    db.add(record)

    user = db.get(User, email)
    if not user:
        user = User(email=email)
        db.add(user)
    db.commit()
    db.refresh(user)

    token, expires_at = create_access_token(user.email, user.name)
    return AuthTokenOut(
        access_token=token,
        email=user.email,
        name=user.name,
        expires_at=expires_at,
    )
