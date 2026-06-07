from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel, ConfigDict, EmailStr, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import User as DBUser

Role = Literal["admin", "candidate"]
password_hasher = PasswordHasher()


class UserCreate(BaseModel):
    first_name: str
    last_name: str
    email: EmailStr
    password: str
    role: Role = "candidate"

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_username(cls, data):
        if isinstance(data, dict) and "email" not in data and data.get("username"):
            username = str(data["username"]).strip()
            data = {
                **data,
                "first_name": data.get("first_name") or username,
                "last_name": data.get("last_name") or "User",
                "email": f"{username}@example.com",
            }
        return data


class UserRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    email: EmailStr
    role: Role
    account_status: str


def create_user(db: Session, data: UserCreate) -> DBUser:
    email = str(data.email).strip().lower()
    existing = db.query(DBUser).filter(func.lower(DBUser.email) == email).first()
    if existing:
        raise ValueError("A user with this email already exists")

    new_user = DBUser(
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=email,
        password_hash=password_hasher.hash(data.password),
        role=data.role,
        account_status="active",
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


def verify_user(db: Session, email: str, password: str) -> DBUser | None:
    user = db.query(DBUser).filter(func.lower(DBUser.email) == email.strip().lower()).first()
    if not user:
        return None

    try:
        password_hasher.verify(user.password_hash, password)
    except VerifyMismatchError:
        return None
    except Exception:
        return None

    return user


def get_user(db: Session, email: str) -> DBUser | None:
    normalized_email = email.strip().lower()
    user = db.query(DBUser).filter(func.lower(DBUser.email) == normalized_email).first()
    if user:
        return user
    if "@" not in normalized_email:
        legacy_email = f"{normalized_email}@example.com"
        return db.query(DBUser).filter(func.lower(DBUser.email) == legacy_email).first()
    return None


def get_user_by_id(db: Session, user_id: int) -> DBUser | None:
    return db.query(DBUser).filter(DBUser.id == user_id).first()
