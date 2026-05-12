from __future__ import annotations

from datetime import datetime, timedelta, timezone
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


User = AuthenticatedUser
security = HTTPBearer()


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(sub: str, role: Role, minutes: int = ACCESS_MINUTES) -> str:
    now = _now_utc()
    payload = {
        "sub": sub,
        "role": role,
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
    return jwt.decode(
        token,
        SECRET_KEY,
        algorithms=[ALGO],
        options={"verify_signature": True, "verify_exp": True},
        audience=JWT_AUDIENCE,
        issuer=JWT_ISSUER,
    )


def get_current_user(authorization=Depends(security)) -> AuthenticatedUser:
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
    return AuthenticatedUser(email=email, role=role)
