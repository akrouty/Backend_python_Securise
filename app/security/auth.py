from __future__ import annotations

from datetime import datetime, timedelta, timezone
import base64
from typing import Literal
from uuid import uuid4

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr

from .session import save_refresh
from .settings import (
    ACCESS_MINUTES,
    ALGO,
    JWT_AUDIENCE,
    JWT_ISSUER,
    REFRESH_DAYS,
    SECRET_KEY,
)

Role = Literal["admin", "candidate"]


class AuthenticatedUser(BaseModel):
    email: EmailStr
    role: Role
    first_name: str | None = None
    last_name: str | None = None
    full_name: str | None = None

    @property
    def username(self) -> str:
        return self.email.split("@", 1)[0]


User = AuthenticatedUser
security = HTTPBearer(auto_error=False)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(
    sub: str,
    role: Role,
    minutes: int = ACCESS_MINUTES,
    *,
    first_name: str | None = None,
    last_name: str | None = None,
) -> str:
    now = _now_utc()
    full_name = " ".join(part for part in [first_name, last_name] if part).strip() or None
    payload = {
        "sub": sub,
        "role": role,
        "first_name": first_name,
        "last_name": last_name,
        "full_name": full_name,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=minutes)).timestamp()),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "jti": str(uuid4()),
        "typ": "access",
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGO)


def create_refresh_token(sub: str) -> str:
    now = _now_utc()
    exp_dt = now + timedelta(days=REFRESH_DAYS)
    payload = {
        "sub": sub,
        "iat": int(now.timestamp()),
        "exp": int(exp_dt.timestamp()),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "jti": str(uuid4()),
        "typ": "refresh",
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGO)
    save_refresh(payload["jti"], sub, payload["exp"])
    return token


def _decode_required(token: str):
    _reject_noncanonical_jwt(token)
    return jwt.decode(
        token,
        SECRET_KEY,
        algorithms=[ALGO],
        options={"verify_signature": True, "verify_exp": True},
        audience=JWT_AUDIENCE,
        issuer=JWT_ISSUER,
    )


def _reject_noncanonical_jwt(token: str) -> None:
    parts = token.split(".")
    if len(parts) != 3:
        raise JWTError("invalid token format")
    for part in parts:
        try:
            padding = "=" * (-len(part) % 4)
            raw = base64.urlsafe_b64decode(part + padding)
        except Exception as exc:
            raise JWTError("invalid token encoding") from exc
        canonical = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        if canonical != part:
            raise JWTError("non-canonical token encoding")


def get_current_user(authorization=Depends(security)) -> AuthenticatedUser:
    if authorization is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authenticated",
        )
    token = authorization.credentials.strip().strip('"').strip("'")
    try:
        payload = _decode_required(token)
        if payload.get("typ") != "access":
            raise JWTError("wrong token type")
        email = payload.get("sub")
        role = payload.get("role")
        if not email or not role:
            raise JWTError("missing claims")
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    return AuthenticatedUser(
        email=email,
        role=role,
        first_name=payload.get("first_name"),
        last_name=payload.get("last_name"),
        full_name=payload.get("full_name"),
    )
