"""Password hashing and JWT encode/decode primitives (no FastAPI wiring here)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def _encode(payload: dict, expires: timedelta) -> str:
    to_encode = payload.copy()
    to_encode["exp"] = datetime.now(timezone.utc) + expires
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: str, role: str) -> str:
    expires = timedelta(minutes=settings.access_token_expire_minutes)
    return _encode({"sub": str(user_id), "role": role, "type": "access"}, expires)


def create_refresh_token(user_id: str) -> str:
    expires = timedelta(days=settings.refresh_token_expire_days)
    return _encode({"sub": str(user_id), "type": "refresh"}, expires)


def decode_token(token: str) -> dict:
    """Decode and validate a token. Raises ``jwt.PyJWTError`` if invalid/expired."""
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
