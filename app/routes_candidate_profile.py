from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.candidate_profiles import (
    create_candidate_profile,
    get_candidate_profile_by_user_id,
    update_candidate_profile,
)
from app.db.core import get_session
from app.schemas_candidate_profile import (
    CandidateProfileCreate,
    CandidateProfileOut,
    CandidateProfileUpdate,
)
from app.security.auth import User, get_current_user
from app.users import get_user

router = APIRouter(tags=["candidate-profile"])


def _get_db_user_or_401(db: Session, auth_user: User):
    user = get_user(db, auth_user.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists",
        )
    return user


@router.get("/profile/me", response_model=CandidateProfileOut)
def read_my_candidate_profile(
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    profile = get_candidate_profile_by_user_id(db, user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Candidate profile not found")
    return profile


@router.post("/profile/me", response_model=CandidateProfileOut, status_code=status.HTTP_201_CREATED)
def create_my_candidate_profile(
    body: CandidateProfileCreate,
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    try:
        return create_candidate_profile(db, user.id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/profile/me", response_model=CandidateProfileOut)
def update_my_candidate_profile(
    body: CandidateProfileUpdate,
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    profile = get_candidate_profile_by_user_id(db, user.id)
    if not profile:
        raise HTTPException(status_code=404, detail="Candidate profile not found")
    return update_candidate_profile(db, profile, body)
