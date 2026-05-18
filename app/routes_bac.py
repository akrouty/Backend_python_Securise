from fastapi import APIRouter, Depends
from app.security.auth import get_current_user, User
from app.security.rbac import require_role, owner_or_admin

router = APIRouter(tags=["users"])

@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {
        "email": user.email,
        "role": user.role
    }

@router.get("/admin/stats")
def admin_stats(user: User = Depends(require_role("admin"))):
    return {"ok": True, "role": user.role, "scope": "security-maintenance"}

@router.get("/users/{identifier}")
def get_user_summary(identifier: str, user: User = Depends(get_current_user)):
    owner_email = identifier if "@" in identifier else f"{identifier}@example.com"
    owner_or_admin(owner_email, user)
    return {"email": owner_email, "username": owner_email.split("@", 1)[0]}
