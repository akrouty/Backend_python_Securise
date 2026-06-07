from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api_errors import forbidden, not_found
from app.db.core import get_session
from app.db.models import User as DBUser
from app.security.auth import get_current_user, User
from app.security.dependencies import require_admin_user
from app.users import get_user

router = APIRouter(tags=["users"])


def _name_parts_from_username(username: str) -> tuple[str, str]:
    parts = [part.capitalize() for part in username.replace(".", " ").replace("_", " ").replace("-", " ").split() if part]
    if not parts:
        return "Candidate", "User"
    if len(parts) == 1:
        return parts[0], "User"
    return parts[0], " ".join(parts[1:])

@router.get("/me")
def me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    db_user = get_user(db, current_user.email)

    if not db_user:
        username = current_user.email.split("@", 1)[0]
        first_name = current_user.first_name
        last_name = current_user.last_name
        if not first_name or not last_name:
            fallback_first, fallback_last = _name_parts_from_username(username)
            first_name = first_name or fallback_first
            last_name = last_name or fallback_last
        full_name = current_user.full_name or f"{first_name} {last_name}".strip()
        return {
            "email": current_user.email,
            "first_name": first_name,
            "last_name": last_name,
            "username": username,
            "full_name": full_name,
            "role": current_user.role,
        }

    username = db_user.email.split("@", 1)[0]
    full_name = " ".join(part for part in [db_user.first_name, db_user.last_name] if part).strip()
    return {
        "id": db_user.id,
        "email": db_user.email,
        "first_name": db_user.first_name,
        "last_name": db_user.last_name,
        "username": username,
        "full_name": full_name or username,
        "role": db_user.role,
    }

@router.get("/admin/stats")
def admin_stats(user: DBUser = Depends(require_admin_user)):
    return {"ok": True, "role": user.role, "scope": "security-maintenance"}

@router.get("/users/{identifier}")
def get_user_summary(
    identifier: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    owner_email = identifier if "@" in identifier else f"{identifier}@example.com"
    target = get_user(db, owner_email)
    if not target:
        raise not_found("User")
    if user.role != "admin" and user.email != target.email:
        raise forbidden()
    return {"email": target.email, "username": target.email.split("@", 1)[0]}
