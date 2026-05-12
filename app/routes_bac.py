from fastapi import APIRouter, Depends
from app.security.auth import get_current_user, User

router = APIRouter(tags=["users"])

@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {
        "email": user.email,
        "role": user.role
    }
