from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.candidate_profiles import get_candidate_profile_by_user_id
from app.cv_extraction import get_saved_structured_cv_data
from app.db.models import CandidateProfile, Education, Experience, Resume, Skill, User
from app.resumes import get_resume_by_user_id
from app.schemas_candidate_profile import CandidateProfileCreate


DOMAIN_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Software Engineering", ("python", "java", "javascript", "typescript", "react", "node", "fastapi", "django", "api")),
    ("Data & AI", ("machine learning", "data", "pandas", "numpy", "sql", "analytics", "ai")),
    ("Cloud & DevOps", ("aws", "azure", "docker", "kubernetes", "ci/cd", "linux")),
    ("Product & Design", ("figma", "product", "ux", "ui", "research", "design")),
    ("Mobile Development", ("android", "ios", "swift", "kotlin", "dart", "flutter", "react native")),
)

SENIOR_RE = re.compile(r"\b(senior|lead|principal|manager|head|architect)\b", re.IGNORECASE)
JUNIOR_RE = re.compile(r"\b(intern|internship|junior|trainee|student|assistant)\b", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s<>)\"']+|(?:www\.)[^\s<>)\"']+", re.IGNORECASE)


@dataclass(frozen=True)
class DerivedProfile:
    professional_title: str | None = None
    summary: str | None = None
    target_domain: str | None = None
    target_job_title: str | None = None
    location: str | None = None
    experience_level: str | None = None
    preferences: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None

    def to_create_schema(self) -> CandidateProfileCreate:
        return CandidateProfileCreate(**self.__dict__)


def _clean(value: str | None, *, max_len: int | None = None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip(" -|,;")
    if not cleaned:
        return None
    if max_len and len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


def _skill_names(skills: list[Skill]) -> list[str]:
    return sorted({_clean(skill.name) for skill in skills if _clean(skill.name)}, key=str.lower)


def _best_experience(experiences: list[Experience]) -> Experience | None:
    useful = [
        exp
        for exp in experiences
        if _clean(exp.job_title) or _clean(exp.company_name) or _clean(exp.description)
    ]
    return useful[0] if useful else None


def _infer_domain(skills: list[str], experiences: list[Experience], resume_text: str | None) -> str | None:
    haystack = " ".join(
        [
            *(skills or []),
            *[exp.job_title or "" for exp in experiences],
            resume_text or "",
        ]
    ).lower()
    scores: Counter[str] = Counter()
    for domain, keywords in DOMAIN_KEYWORDS:
        for keyword in keywords:
            if keyword in haystack:
                scores[domain] += 1
    return scores.most_common(1)[0][0] if scores else None


def _infer_experience_level(experiences: list[Experience], resume_text: str | None) -> str | None:
    joined = " ".join([*[exp.job_title or "" for exp in experiences], resume_text or ""])
    if SENIOR_RE.search(joined):
        return "senior"
    if JUNIOR_RE.search(joined):
        return "entry"
    if len(experiences) >= 3:
        return "mid"
    if len(experiences) == 1:
        return "junior"
    return None


def _infer_summary(
    *,
    user: User | None,
    title: str | None,
    domain: str | None,
    skills: list[str],
    experiences: list[Experience],
    educations: list[Education],
) -> str | None:
    pieces: list[str] = []
    name = _clean(" ".join(part for part in [getattr(user, "first_name", None), getattr(user, "last_name", None)] if part))
    if title:
        pieces.append(f"{name + ' is a ' if name else ''}{title}")
    elif name:
        pieces.append(f"{name} has a CV-backed candidate profile")
    if domain:
        pieces.append(f"focused on {domain}")
    if skills:
        pieces.append(f"with skills in {', '.join(skills[:8])}")
    if experiences:
        pieces.append(f"and {len(experiences)} extracted experience item{'s' if len(experiences) != 1 else ''}")
    if educations:
        pieces.append(f"plus {len(educations)} education item{'s' if len(educations) != 1 else ''}")
    if not pieces:
        return None
    sentence = " ".join(pieces).strip()
    if not sentence.endswith("."):
        sentence += "."
    return _clean(sentence, max_len=900)


def _extract_urls(text: str | None) -> dict[str, str | None]:
    found = {"linkedin_url": None, "github_url": None, "portfolio_url": None}
    if not text:
        return found
    for raw_url in URL_RE.findall(text):
        url = raw_url.rstrip(".,;")
        normalized = url if url.startswith(("http://", "https://")) else f"https://{url}"
        lower = normalized.lower()
        if "linkedin.com" in lower and not found["linkedin_url"]:
            found["linkedin_url"] = normalized
        elif "github.com" in lower and not found["github_url"]:
            found["github_url"] = normalized
        elif not found["portfolio_url"] and not any(host in lower for host in ("linkedin.com", "github.com")):
            found["portfolio_url"] = normalized
    return found


def derive_profile_from_cv(db: Session, *, user_id: int) -> DerivedProfile | None:
    user = db.query(User).filter(User.id == user_id).first()
    resume = get_resume_by_user_id(db, user_id)
    cv = get_saved_structured_cv_data(db, user_id)

    skills = _skill_names(cv["skills"])
    experiences: list[Experience] = cv["experiences"]
    educations: list[Education] = cv["educations"]
    resume_text = resume.parsed_text if resume else None

    if not any([skills, experiences, educations, resume_text]):
        return None

    primary_experience = _best_experience(experiences)
    title = _clean(primary_experience.job_title if primary_experience else None, max_len=150)
    domain = _infer_domain(skills, experiences, resume_text)
    experience_level = _infer_experience_level(experiences, resume_text)
    urls = _extract_urls(resume_text)

    summary = _infer_summary(
        user=user,
        title=title,
        domain=domain,
        skills=skills,
        experiences=experiences,
        educations=educations,
    )

    return DerivedProfile(
        professional_title=title,
        summary=summary,
        target_domain=domain,
        target_job_title=title,
        location=None,
        experience_level=experience_level,
        preferences="Auto-generated from uploaded CV. Candidate can edit this profile manually.",
        linkedin_url=urls["linkedin_url"],
        github_url=urls["github_url"],
        portfolio_url=urls["portfolio_url"],
    )


def ensure_candidate_profile_from_cv(db: Session, *, user_id: int) -> CandidateProfile | None:
    derived = derive_profile_from_cv(db, user_id=user_id)
    if derived is None:
        return get_candidate_profile_by_user_id(db, user_id)

    existing = get_candidate_profile_by_user_id(db, user_id)
    payload = derived.to_create_schema().model_dump()

    if existing is None:
        profile = CandidateProfile(user_id=user_id, **payload)
        db.add(profile)
        db.commit()
        db.refresh(profile)
        return profile

    changed = False
    for field, inferred_value in payload.items():
        if inferred_value is None:
            continue
        current_value = getattr(existing, field, None)
        if current_value is None or (isinstance(current_value, str) and not current_value.strip()):
            setattr(existing, field, inferred_value)
            changed = True

    if changed:
        db.add(existing)
        db.commit()
        db.refresh(existing)
    return existing
