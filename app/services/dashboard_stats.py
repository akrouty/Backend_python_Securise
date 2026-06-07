from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.candidate_profiles import get_candidate_profile_by_user_id
from app.cv_extraction import get_saved_structured_cv_data
from app.db.models import InterviewSession, JobMatchResult, JobOffer, QcmSession
from app.resumes import get_resume_by_user_id


def build_candidate_dashboard_stats(db: Session, *, user_id: int) -> dict:
    profile = get_candidate_profile_by_user_id(db, user_id)
    resume = get_resume_by_user_id(db, user_id)
    cv = get_saved_structured_cv_data(db, user_id)

    skills_count = len(cv["skills"])
    experience_count = len([item for item in cv["experiences"] if _has_experience_data(item)])
    education_count = len([item for item in cv["educations"] if _has_education_data(item)])
    has_structured_cv = bool(skills_count or experience_count or education_count)
    has_profile = profile is not None
    profile_is_auto_generated = not has_profile and has_structured_cv
    profile_core_ready = bool(
        profile
        and _clean(profile.professional_title)
        and _clean(profile.summary)
        and _clean(profile.experience_level)
    )
    target_ready = bool(
        profile
        and _clean(profile.target_job_title)
        and _clean(profile.target_domain)
    )
    has_resume = resume is not None
    resume_parsed = bool(resume and resume.parsing_status == "parsed" and _clean(resume.parsed_text))
    active_offers = db.query(JobOffer).filter(JobOffer.is_active.is_(True)).count()
    matched_jobs = db.query(JobMatchResult).filter(JobMatchResult.user_id == user_id).count()
    meaningful_matches = min(matched_jobs, 25)
    recommended_jobs = matched_jobs or active_offers
    qcm_completed = (
        db.query(QcmSession)
        .filter(QcmSession.user_id == user_id, QcmSession.score_percent.isnot(None))
        .count()
    )
    interview_completed = (
        db.query(InterviewSession)
        .filter(
            InterviewSession.user_id == user_id,
            InterviewSession.status.in_(["completed", "ended"]),
        )
        .count()
    )

    criteria = [
        _criterion(
            "profile_core",
            "Profile basics",
            profile_core_ready,
            15,
            "Professional title, summary, and experience level are complete.",
            "Complete professional title, summary, and experience level.",
            "/settings",
        ),
        _criterion(
            "target_goal",
            "Target role/domain",
            target_ready,
            15,
            "Target role and target domain are set.",
            "Set both target role and target domain.",
            "/settings",
        ),
        _criterion(
            "resume_uploaded",
            "Resume uploaded",
            has_resume,
            15,
            "Resume file is uploaded.",
            "Upload your resume.",
            "/resume",
        ),
        _criterion(
            "resume_parsed",
            "Resume parsed",
            resume_parsed,
            15,
            "Resume text is parsed and ready.",
            "Parse your uploaded resume.",
            "/resume",
        ),
        _criterion(
            "structured_cv",
            "Structured extraction",
            has_structured_cv,
            15,
            "Skills, experience, or education were extracted.",
            "Run structured CV extraction.",
            "/resume",
        ),
        _criterion(
            "candidate_skills",
            "Candidate skills",
            skills_count > 0,
            10,
            f"{skills_count} skills detected.",
            "Extract skills from your CV.",
            "/resume",
        ),
        _criterion(
            "recommendations_ready",
            "Recommendations ready",
            matched_jobs >= 3,
            10,
            f"{meaningful_matches} personalized matches counted for readiness.",
            "Generate at least 3 personalized job matches.",
            "/jobs",
        ),
        _criterion(
            "evaluation_started",
            "Evaluation progress",
            qcm_completed > 0 and interview_completed > 0,
            5,
            f"{min(qcm_completed, 3)} QCM and {min(interview_completed, 3)} interview completions counted.",
            "Complete both a QCM and an AI interview.",
            "/qcm",
        ),
    ]
    raw_progress = sum(item["points"] for item in criteria if item["complete"])
    progress = raw_progress if profile_core_ready and target_ready else min(raw_progress, 90)
    next_missing = next((item for item in criteria if not item["complete"]), None)

    return {
        "has_profile": has_profile or (has_structured_cv and not profile),
        "profile_is_auto_generated": profile_is_auto_generated,
        "has_resume": has_resume,
        "resume_status": _resume_status(has_resume, resume_parsed, has_structured_cv),
        "resume_status_label": _resume_status_label(has_resume, resume_parsed, has_structured_cv),
        "extracted_skills": skills_count,
        "experience_count": experience_count,
        "education_count": education_count,
        "recommended_jobs": recommended_jobs,
        "matched_jobs": matched_jobs,
        "active_job_offers": active_offers,
        "qcm_completed": qcm_completed,
        "interview_completed": interview_completed,
        "recommendation_progress": min(100, progress),
        "recommendation_progress_label": _progress_label(progress),
        "recommendation_progress_detail": _progress_detail(progress, criteria),
        "next_action": next_missing["action"] if next_missing else "Review your strongest job matches.",
        "next_action_href": next_missing["href"] if next_missing else "/jobs",
        "criteria": criteria,
        "last_updated_at": datetime.now(timezone.utc).isoformat(),
        "source": "live",
    }


def _criterion(
    key: str,
    label: str,
    complete: bool,
    max_points: int,
    complete_detail: str,
    action: str,
    href: str,
) -> dict:
    return {
        "key": key,
        "label": label,
        "complete": complete,
        "points": max_points if complete else 0,
        "max_points": max_points,
        "detail": complete_detail if complete else action,
        "action": None if complete else action,
        "href": None if complete else href,
    }


def _resume_status(has_resume: bool, resume_parsed: bool, has_structured_cv: bool) -> str:
    if not has_resume:
        return "missing"
    if has_structured_cv:
        return "extracted"
    if resume_parsed:
        return "parsed"
    return "uploaded"


def _resume_status_label(has_resume: bool, resume_parsed: bool, has_structured_cv: bool) -> str:
    if not has_resume:
        return "No CV"
    if has_structured_cv:
        return "Extracted"
    if resume_parsed:
        return "Parsed"
    return "Uploaded"


def _progress_label(progress: int) -> str:
    if progress >= 90:
        return "Ready"
    if progress >= 65:
        return "Almost ready"
    if progress >= 35:
        return "In progress"
    return "Needs setup"


def _progress_detail(progress: int, criteria: list[dict]) -> str:
    completed = sum(1 for item in criteria if item["complete"])
    total = len(criteria)
    if progress >= 100:
        return "All recommendation readiness criteria are complete."
    return f"{completed}/{total} readiness criteria complete."


def _has_experience_data(item) -> bool:
    return any(_clean(value) for value in [item.job_title, item.company_name, item.description])


def _has_education_data(item) -> bool:
    return any(_clean(value) for value in [item.degree, item.institution, item.description])


def _clean(value: str | None) -> str | None:
    if not value:
        return None
    text = " ".join(value.split()).strip()
    return text or None
