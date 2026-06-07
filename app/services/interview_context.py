from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import User as DBUser


MAX_ROLE_LENGTH = 72


def candidate_interview_context(db: Session, user: DBUser) -> dict:
    profile = user.candidate_profile
    skills = [
        candidate_skill.skill.name
        for candidate_skill in user.candidate_skills
        if candidate_skill.skill is not None
    ]
    experience_titles = [
        item.job_title
        for item in user.experiences
        if item.job_title
    ]
    target_role = (
        profile.target_job_title
        if profile and profile.target_job_title
        else profile.professional_title
        if profile and profile.professional_title
        else experience_titles[0]
        if experience_titles
        else "Software Engineer"
    )

    return {
        "target_role": target_role,
        "skills": skills,
        "target_domain": profile.target_domain if profile else None,
        "experience_level": profile.experience_level if profile else None,
    }


def build_module_job_title(db: Session, user: DBUser, requested_job_title: str | None) -> str:
    context = candidate_interview_context(db, user)
    requested = _clean_role(requested_job_title)
    fallback = _clean_role(context["target_role"]) or "Software Engineer"
    return requested or fallback


def build_mcq_context(
    db: Session,
    user: DBUser,
    requested_job_title: str | None,
) -> tuple[str, list[str]]:
    context = candidate_interview_context(db, user)
    job_title = build_module_job_title(db, user, requested_job_title)
    skills = [skill for skill in context["skills"] if skill][:8]
    return job_title, skills


def build_interview_job_title(db: Session, user: DBUser, requested_job_title: str | None) -> str:
    job_title, _skills = build_mcq_context(db, user, requested_job_title)
    return job_title


def _clean_role(value: str | None) -> str | None:
    if not value:
        return None
    text = " ".join(value.replace("\n", " ").split()).strip(" -:;,.")
    if not text:
        return None
    lowered = text.lower()
    sentence_markers = [". ", " focused ", " using ", " worked with ", " as a "]
    if len(text) > MAX_ROLE_LENGTH or any(marker in lowered for marker in sentence_markers):
        return None
    return text[:MAX_ROLE_LENGTH].strip()
