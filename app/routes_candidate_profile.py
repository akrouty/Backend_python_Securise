from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api_errors import bad_request, conflict, not_found
from app.candidate_profiles import (
    create_candidate_profile,
    get_candidate_profile_by_user_id,
    update_candidate_profile,
)
from app.db.core import get_session
from app.db.models import User as DBUser
from app.schemas_candidate_profile import (
    CandidateProfileCreate,
    CandidateProfileOut,
    CandidateProfileUpdate,
)
from app.security.dependencies import require_candidate_user
from app.services.profile_from_cv import ensure_candidate_profile_from_cv

router = APIRouter(tags=["candidate-profile"])


@router.get("/profile/me", response_model=CandidateProfileOut)
def read_my_candidate_profile(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    profile = ensure_candidate_profile_from_cv(db, user_id=current_user.id)
    if not profile:
        raise not_found("Candidate profile")
    return profile


@router.post("/profile/me", response_model=CandidateProfileOut, status_code=status.HTTP_201_CREATED)
def create_my_candidate_profile(
    body: CandidateProfileCreate,
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    try:
        return create_candidate_profile(db, current_user.id, body)
    except ValueError as exc:
        if "already exists" in str(exc):
            raise conflict(str(exc))
        raise bad_request(str(exc))


@router.put("/profile/me", response_model=CandidateProfileOut)
def update_my_candidate_profile(
    body: CandidateProfileUpdate,
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    profile = get_candidate_profile_by_user_id(db, current_user.id)
    if not profile:
        raise not_found("Candidate profile")
    return update_candidate_profile(db, profile, body)
