from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from jose import JWTError
from pydantic import BaseModel, EmailStr, model_validator
from sqlalchemy.orm import Session

from app.db.core import get_session
from app.security.auth import _decode_required, create_access_token, create_refresh_token
from app.security.observability import record_auth_failure
from app.security.passwords import validate_password
from app.security.ratelimit import rate_limit_login_dep
from app.security.session import is_refresh_active, revoke_refresh
from app.security.auth import (
    Role,
)
from app.security.settings import (
    COOKIE_DOMAIN,
    COOKIE_SECURE,
    RATE_LIMIT_LOGIN_MAX,
    RATE_LIMIT_LOGIN_WINDOW,
)
from app.users import UserCreate, create_user, get_user, verify_user

router = APIRouter(tags=["auth"])


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class Login(BaseModel):
    email: EmailStr
    password: str

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_username(cls, data):
        if isinstance(data, dict) and "email" not in data and data.get("username"):
            data = {**data, "email": f"{str(data['username']).strip()}@example.com"}
        return data


def _set_refresh_cookie(resp: Response, refresh_token: str):
    resp.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        domain=COOKIE_DOMAIN,
        path="/",
        max_age=60 * 60 * 24 * 30,
    )


@router.post("/signup", response_model=dict)
def signup(body: UserCreate, db: Session = Depends(get_session)):
    ok, msg = validate_password(body.password, body.email)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)

    try:
        user = create_user(db, body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {
        "ok": True,
        "email": user.email,
        "role": user.role,
    }


@router.post("/login", response_model=Token)
def login(
    body: Login,
    response: Response,
    db: Session = Depends(get_session),
    _rl=Depends(rate_limit_login_dep(RATE_LIMIT_LOGIN_MAX, RATE_LIMIT_LOGIN_WINDOW)),
):
    u = verify_user(db, body.email, body.password)
    if not u:
        record_auth_failure("invalid_credentials")
        raise HTTPException(status_code=401, detail="Invalid credentials")

    access = create_access_token(u.email, u.role)  # type: ignore[arg-type]
    refresh = create_refresh_token(u.email)

    _set_refresh_cookie(response, refresh)

    return {"access_token": access, "token_type": "bearer"}


@router.post("/refresh", response_model=Token)
def refresh(request: Request, db: Session = Depends(get_session)):
    rt = request.cookies.get("refresh_token")
    if not rt:
        raise HTTPException(status_code=401, detail="Missing refresh cookie")

    try:
        payload = _decode_required(rt)
        if payload.get("typ") != "refresh":
            raise HTTPException(status_code=401, detail="Wrong token type")

        jti = payload.get("jti")
        sub = payload.get("sub")

        if not jti or not sub or not is_refresh_active(jti):
            raise HTTPException(status_code=401, detail="Refresh revoked or expired")

    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh")

    revoke_refresh(jti)

    user = get_user(db, sub)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    role: Role = getattr(user, "role", "candidate")

    new_access = create_access_token(sub, role)
    new_refresh = create_refresh_token(sub)

    resp = JSONResponse(
        content={
            "access_token": new_access,
            "token_type": "bearer"
        }
    )
    _set_refresh_cookie(resp, new_refresh)
    return resp


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    rt = request.cookies.get("refresh_token")
    if rt:
        try:
            payload = _decode_required(rt)
            jti = payload.get("jti")
            if jti:
                revoke_refresh(jti)
        except JWTError:
            pass

    response.delete_cookie("refresh_token", domain=COOKIE_DOMAIN, path="/")
    response.status_code = 204
    return response
