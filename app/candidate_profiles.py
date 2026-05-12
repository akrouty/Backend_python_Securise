from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import CandidateProfile
from app.schemas_candidate_profile import CandidateProfileCreate, CandidateProfileUpdate


def get_candidate_profile_by_user_id(db: Session, user_id: int) -> CandidateProfile | None:
    return db.query(CandidateProfile).filter(CandidateProfile.user_id == user_id).first()


def create_candidate_profile(
    db: Session,
    user_id: int,
    data: CandidateProfileCreate,
) -> CandidateProfile:
    existing = get_candidate_profile_by_user_id(db, user_id)
    if existing:
        raise ValueError("Candidate profile already exists")

    profile = CandidateProfile(user_id=user_id, **data.model_dump())
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def update_candidate_profile(
    db: Session,
    profile: CandidateProfile,
    data: CandidateProfileUpdate,
) -> CandidateProfile:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)

    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile
