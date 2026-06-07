from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.api_errors import bad_request, forbidden, unauthorized
from app.db.core import get_session
from app.db.models import CandidateSkill, Resume, User as DBUser
from app.security.auth import User as AuthUser
from app.security.auth import get_current_user
from app.users import get_user, get_user_by_id


def get_current_db_user(
    auth_user: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> DBUser:
    user = get_user(db, auth_user.email)
    if not user:
        raise unauthorized("Authenticated user no longer exists")
    return user


def require_candidate_user(user: DBUser = Depends(get_current_db_user)) -> DBUser:
    if user.role != "candidate":
        raise forbidden("Candidate role required")
    return user


def require_extracted_candidate_context(
    user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
) -> DBUser:
    resume = db.query(Resume).filter(Resume.user_id == user.id).first()
    has_extracted_skills = (
        db.query(CandidateSkill.id)
        .filter(CandidateSkill.user_id == user.id)
        .first()
        is not None
    )
    if not resume or resume.parsing_status != "parsed" or not has_extracted_skills:
        raise bad_request(
            "Upload, parse, and extract your CV before using jobs, QCM, or AI interview features. Missing resume or structured_cv."
        )
    return user


def require_admin_user(user: DBUser = Depends(get_current_db_user)) -> DBUser:
    if user.role != "admin":
        raise forbidden("Admin role required")
    return user


def ensure_owner_or_admin(*, owner_user_id: int, current_user: DBUser, db: Session) -> None:
    if current_user.role == "admin" or current_user.id == owner_user_id:
        return

    owner = get_user_by_id(db, owner_user_id)
    owner_email = owner.email if owner else f"user_id:{owner_user_id}"
    raise forbidden(f"Forbidden: owner or admin access required for {owner_email}")
