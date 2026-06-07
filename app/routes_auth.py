from secrets import token_urlsafe

from argon2 import PasswordHasher
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from jose import JWTError
from pydantic import BaseModel, EmailStr, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api_errors import bad_request, conflict
from app.db.core import get_session
from app.db.models import User as DBUser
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
    GOOGLE_CLIENT_ID,
    RATE_LIMIT_LOGIN_MAX,
    RATE_LIMIT_LOGIN_WINDOW,
)
from app.users import UserCreate, create_user, get_user, verify_user

router = APIRouter(tags=["auth"])
password_hasher = PasswordHasher()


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


class GoogleLogin(BaseModel):
    credential: str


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


def _name_parts_from_google(payload: dict) -> tuple[str, str]:
    given = str(payload.get("given_name") or "").strip()
    family = str(payload.get("family_name") or "").strip()
    name = str(payload.get("name") or "").strip()

    if given:
        return given, family or "User"

    parts = name.split()
    if not parts:
        return "Candidate", "User"
    return parts[0], " ".join(parts[1:]) or "User"


def _get_or_create_google_user(db: Session, payload: dict) -> DBUser:
    email = str(payload.get("email") or "").strip().lower()
    email_verified = bool(payload.get("email_verified"))
    if not email or not email_verified:
        raise HTTPException(status_code=401, detail="Google account email is not verified")

    existing = db.query(DBUser).filter(func.lower(DBUser.email) == email).first()
    if existing:
        return existing

    first_name, last_name = _name_parts_from_google(payload)
    user = DBUser(
        first_name=first_name[:100] or "Candidate",
        last_name=last_name[:100] or "User",
        email=email,
        password_hash=password_hasher.hash(token_urlsafe(48)),
        role="candidate",
        account_status="active",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _token_response_for_user(user: DBUser, response: Response) -> dict:
    access = create_access_token(
        user.email,
        user.role,  # type: ignore[arg-type]
        first_name=user.first_name,
        last_name=user.last_name,
    )
    refresh = create_refresh_token(user.email)
    _set_refresh_cookie(response, refresh)
    return {"access_token": access, "token_type": "bearer"}


@router.post("/signup", response_model=dict)
def signup(body: UserCreate, db: Session = Depends(get_session)):
    ok, msg = validate_password(body.password, body.email)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)

    try:
        user = create_user(db, body)
    except ValueError as e:
        if "already exists" in str(e):
            raise conflict(str(e))
        raise bad_request(str(e))

    return {
        "ok": True,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "full_name": f"{user.first_name} {user.last_name}".strip(),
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

    return _token_response_for_user(u, response)


@router.post("/auth/google", response_model=Token)
def google_login(
    body: GoogleLogin,
    response: Response,
    db: Session = Depends(get_session),
):
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=503, detail="Google login is not configured")

    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token

        payload = google_id_token.verify_oauth2_token(
            body.credential,
            google_requests.Request(),
            GOOGLE_CLIENT_ID,
        )
    except ModuleNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="Google login dependency is missing. Install google-auth in the backend virtual environment.",
        )
    except ValueError:
        record_auth_failure("invalid_google_token")
        raise HTTPException(status_code=401, detail="Invalid Google token")

    user = _get_or_create_google_user(db, payload)
    return _token_response_for_user(user, response)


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

    new_access = create_access_token(
        sub,
        role,
        first_name=user.first_name,
        last_name=user.last_name,
    )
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
