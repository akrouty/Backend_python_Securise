from __future__ import annotations

from sqlalchemy.orm import Session

from app.candidate_profiles import get_candidate_profile_by_user_id
from app.cv_extraction import get_saved_structured_cv_data
from app.job_offers import get_job_offer_by_id, serialize_job_offer
from app.resumes import get_resume_by_user_id
from app.schemas_matching import (
    MatchingAiPayload,
    MatchingCandidateEducationPayload,
    MatchingCandidateExperiencePayload,
    MatchingCandidatePayload,
    MatchingJobOfferPayload,
)
from app.services.profile_from_cv import ensure_candidate_profile_from_cv


def _clean_text(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = " ".join(value.split()).strip()
    return cleaned or None


def _is_useful_experience(experience) -> bool:
    return any(
        _clean_text(value)
        for value in [
            experience.job_title,
            experience.company_name,
            experience.description,
        ]
    )


def _is_useful_education(education) -> bool:
    return any(
        _clean_text(value)
        for value in [
            education.degree,
            education.institution,
            education.description,
        ]
    )


def read_candidate_structured_data(db: Session, user_id: int) -> dict:
    ensure_candidate_profile_from_cv(db, user_id=user_id)
    profile = get_candidate_profile_by_user_id(db, user_id)
    resume = get_resume_by_user_id(db, user_id)
    cv_data = get_saved_structured_cv_data(db, user_id)

    return {
        "user_id": user_id,
        "profile": profile,
        "resume": resume,
        "cv": cv_data,
    }


def read_job_offer_structured_data(db: Session, job_offer_id: int) -> dict | None:
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        return None
    return serialize_job_offer(offer)


def build_matching_preview(db: Session, *, user_id: int, job_offer_id: int) -> dict:
    candidate_data = read_candidate_structured_data(db, user_id)
    job_offer = read_job_offer_structured_data(db, job_offer_id)
    if not job_offer:
        return {
            "ready": False,
            "missing": ["job_offer"],
            "candidate": candidate_data,
            "job_offer": None,
            "preview": None,
        }

    missing: list[str] = []
    profile = candidate_data["profile"]
    resume = candidate_data["resume"]
    cv = candidate_data["cv"]

    # Profile is optional if sufficient CV data exists
    useful_experiences = [experience for experience in cv["experiences"] if _is_useful_experience(experience)]
    useful_educations = [education for education in cv["educations"] if _is_useful_education(education)]
    has_cv_data = bool(cv["skills"] or useful_experiences or useful_educations)
    
    if not profile and not has_cv_data:
        missing.append("candidate_profile")
    
    if not resume:
        missing.append("resume")
    elif resume.parsing_status != "parsed" or not (resume.parsed_text or "").strip():
        missing.append("parsed_resume_text")
    
    if not has_cv_data:
        missing.append("structured_cv")
    if not job_offer.get("description") and not job_offer.get("skills"):
        missing.append("job_offer_description_or_skills")

    return {
        "ready": not missing,
        "missing": missing,
        "candidate": candidate_data,
        "job_offer": job_offer,
        "preview": {
            "mode": "placeholder",
            "message": "Matching inputs are assembled. Real AI scoring is not implemented yet.",
        },
    }


def build_ai_matching_payload(db: Session, *, user_id: int, job_offer_id: int) -> tuple[MatchingAiPayload | None, list[str]]:
    candidate_data = read_candidate_structured_data(db, user_id)
    job_offer = read_job_offer_structured_data(db, job_offer_id)
    if not job_offer:
        return None, ["job_offer"]

    missing: list[str] = []
    profile = candidate_data["profile"]
    cv = candidate_data["cv"]
    useful_experiences = [experience for experience in cv["experiences"] if _is_useful_experience(experience)]
    useful_educations = [education for education in cv["educations"] if _is_useful_education(education)]

    # Check if we have sufficient CV data (skills, experiences, or educations)
    has_cv_data = bool(cv["skills"] or useful_experiences or useful_educations)
    
    # Profile is required ONLY if we don't have CV data
    # With CV data, matching can proceed even without manual profile
    if not profile and not has_cv_data:
        missing.append("candidate_profile")
    
    if not has_cv_data:
        missing.append("structured_cv")
    if not job_offer.get("description") and not job_offer.get("skills"):
        missing.append("job_offer_description_or_skills")

    if missing:
        return None, missing

    # Build candidate payload
    # Use profile data if available, otherwise use inferred values from CV
    candidate_payload = MatchingCandidatePayload(
        user_id=user_id,
        target_domain=_clean_text(profile.target_domain if profile else None),
        target_job_title=_clean_text(
            (profile.target_job_title or profile.professional_title) if profile else None
        ) or (
            # Fallback to most recent job title from experiences if no profile
            _clean_text(useful_experiences[0].job_title) if useful_experiences else None
        ),
        experience_level=_clean_text(profile.experience_level if profile else None),
        summary=_clean_text(profile.summary if profile else None),
        skills=sorted({_clean_text(skill.name) for skill in cv["skills"] if _clean_text(skill.name)}, key=str.lower),
        experiences=[
            MatchingCandidateExperiencePayload(
                job_title=_clean_text(experience.job_title),
                company_name=_clean_text(experience.company_name),
                start_date_text=_clean_text(experience.start_date_text),
                end_date_text=_clean_text(experience.end_date_text),
                description=_clean_text(experience.description),
            )
            for experience in useful_experiences
        ],
        educations=[
            MatchingCandidateEducationPayload(
                degree=_clean_text(education.degree),
                institution=_clean_text(education.institution),
                start_date_text=_clean_text(education.start_date_text),
                end_date_text=_clean_text(education.end_date_text),
                description=_clean_text(education.description),
            )
            for education in useful_educations
        ],
    )
    job_payload = MatchingJobOfferPayload(
        id=job_offer["id"],
        title=_clean_text(job_offer["title"]) or job_offer["title"],
        normalized_title=_clean_text(job_offer.get("normalized_title")),
        normalized_domain=_clean_text(job_offer.get("normalized_domain")),
        experience_level=_clean_text(job_offer.get("experience_level")),
        description=_clean_text(job_offer.get("description")),
        skills=sorted({_clean_text(skill) for skill in job_offer.get("skills", []) if _clean_text(skill)}, key=str.lower),
    )
    return MatchingAiPayload(candidate=candidate_payload, job_offer=job_payload), []
