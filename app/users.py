from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel, ConfigDict, EmailStr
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


class UserRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    email: EmailStr
    role: Role
    account_status: str


def create_user(db: Session, data: UserCreate) -> DBUser:
    existing = db.query(DBUser).filter(DBUser.email == data.email).first()
    if existing:
        raise ValueError("A user with this email already exists")

    new_user = DBUser(
        first_name=data.first_name,
        last_name=data.last_name,
        email=data.email,
        password_hash=password_hasher.hash(data.password),
        role=data.role,
        account_status="active",
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


def verify_user(db: Session, email: str, password: str) -> DBUser | None:
    user = db.query(DBUser).filter(DBUser.email == email).first()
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
    return db.query(DBUser).filter(DBUser.email == email).first()


def get_user_by_id(db: Session, user_id: int) -> DBUser | None:
    return db.query(DBUser).filter(DBUser.id == user_id).first()
