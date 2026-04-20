"""Shared SlowAPI limiter so decorators can live in router modules.

A single module-level ``limiter`` is imported both by ``main.py`` (to register
the middleware and the 429 handler) and by the auth router (to apply a tighter
limit to every OTP endpoint).
"""
from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from .config import settings

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[settings.rate_limit_default],
)
