from __future__ import annotations

import asyncio
from datetime import datetime
from time import monotonic
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from app.integrations.career_insights_client import CareerInsightsClient
from app.job_offers import list_job_offers, serialize_job_offer
from app.services.ai_readiness import read_candidate_structured_data


_CACHE_TTL_SECONDS = 10 * 60
_CACHE: dict[int, tuple[float, dict[str, Any]]] = {}
_REFRESHING: set[int] = set()


async def build_ai_career_insights(
    db: Session,
    *,
    user_id: int,
    client: CareerInsightsClient,
    background_tasks: BackgroundTasks | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    candidate = read_candidate_structured_data(db, user_id)
    cv = _candidate_to_freecv(candidate)
    jobs = [
        _offer_to_career_job(serialize_job_offer(offer))
        for offer in list_job_offers(db, skip=0, limit=limit)
    ]

    missing_inputs: list[str] = []
    if not cv.get("skills") and not cv.get("work") and not cv.get("education"):
        missing_inputs.append("structured_cv")
    if not jobs:
        missing_inputs.append("job_offers")

    health = await _fast_health(client)

    if missing_inputs:
        return {
            "available": health is not None,
            "status": "missing_input",
            "missing_inputs": missing_inputs,
            "module": _module_metadata(health, jobs, cv),
            "jobs": jobs,
            "cv": cv,
            "skill_gap": [],
            "learning_priority": None,
            "personalized_digest": None,
        }

    cached = _read_cache(user_id)
    if cached:
        if background_tasks and _cache_is_stale(user_id):
            _schedule_refresh(background_tasks, user_id, client, jobs, cv, health)
        return cached

    quick = _quick_report(user_id=user_id, jobs=jobs, cv=cv, health=health)
    _write_cache(user_id, quick)
    if background_tasks:
        _schedule_refresh(background_tasks, user_id, client, jobs, cv, health)
    else:
        await _refresh_ai_career_insights(user_id, client, jobs, cv, health)
    return quick


async def _refresh_ai_career_insights(
    user_id: int,
    client: CareerInsightsClient,
    jobs: list[dict[str, Any]],
    cv: dict[str, Any],
    health: dict[str, Any] | None,
) -> None:
    if user_id in _REFRESHING:
        return
    _REFRESHING.add(user_id)
    try:
        skill_gap_task = asyncio.create_task(client.skill_gap(jobs=jobs, cv=cv))
        digest_task = asyncio.create_task(client.personalized_digest(cv, max_items=5))
        try:
            skill_gap = await asyncio.wait_for(skill_gap_task, timeout=30)
        except Exception:
            skill_gap = _fallback_skill_gap(jobs, cv)
        try:
            digest = await asyncio.wait_for(digest_task, timeout=20)
        except Exception:
            digest = _fallback_digest(cv)
        try:
            learning_priority = await asyncio.wait_for(
                client.learning_priority(skill_gap, cv=cv, jobs=jobs),
                timeout=40,
            )
        except Exception:
            learning_priority = _fallback_learning_priority(skill_gap)

        _write_cache(user_id, {
            "available": True,
            "status": "ok",
            "missing_inputs": [],
            "module": _module_metadata(health, jobs, cv),
            "health": health,
            "jobs": jobs,
            "cv": cv,
            "skill_gap": skill_gap,
            "learning_priority": learning_priority,
            "personalized_digest": digest,
        })
    finally:
        _REFRESHING.discard(user_id)


def _quick_report(
    *,
    user_id: int,
    jobs: list[dict[str, Any]],
    cv: dict[str, Any],
    health: dict[str, Any] | None,
) -> dict[str, Any]:
    skill_gap = _fallback_skill_gap(jobs, cv)
    return {
        "available": health is not None,
        "status": "refreshing",
        "missing_inputs": [],
        "module": _module_metadata(health, jobs, cv),
        "health": health,
        "jobs": jobs,
        "cv": cv,
        "skill_gap": skill_gap,
        "learning_priority": _fallback_learning_priority(skill_gap),
        "personalized_digest": _fallback_digest(cv),
        "refreshing": user_id in _REFRESHING,
    }


def _schedule_refresh(
    background_tasks: BackgroundTasks,
    user_id: int,
    client: CareerInsightsClient,
    jobs: list[dict[str, Any]],
    cv: dict[str, Any],
    health: dict[str, Any] | None,
) -> None:
    if user_id in _REFRESHING:
        return
    background_tasks.add_task(_refresh_ai_career_insights, user_id, client, jobs, cv, health)


async def _fast_health(client: CareerInsightsClient) -> dict[str, Any] | None:
    try:
        return await asyncio.wait_for(client.health(), timeout=1.5)
    except Exception:
        return None


def _read_cache(user_id: int) -> dict[str, Any] | None:
    entry = _CACHE.get(user_id)
    if not entry:
        return None
    _created_at, value = entry
    return {**value, "cached": True, "refreshing": user_id in _REFRESHING}


def _cache_is_stale(user_id: int) -> bool:
    entry = _CACHE.get(user_id)
    return bool(entry and monotonic() - entry[0] > _CACHE_TTL_SECONDS)


def _write_cache(user_id: int, value: dict[str, Any]) -> None:
    _CACHE[user_id] = (monotonic(), value)


def _fallback_skill_gap(jobs: list[dict[str, Any]], cv: dict[str, Any]) -> list[str]:
    known = {str(skill).casefold() for skill in cv.get("skills") or []}
    keywords = [
        "React", "Next.js", "Angular", "Vue", "Node.js", "NestJS", "PostgreSQL",
        "Python", "FastAPI", "Django", ".NET", "Ruby on Rails", "AWS", "Azure",
        "Docker", "Kubernetes", "Tableau", "UI", "TypeScript",
    ]
    text = " ".join(str(job.get("title") or "") for job in jobs).casefold()
    return [skill for skill in keywords if skill.casefold() in text and skill.casefold() not in known][:8]


def _fallback_learning_priority(skill_gap: list[str]) -> dict[str, Any]:
    priorities = [
        {
            "rank": index + 1,
            "skill": skill,
            "priority_reason": "Detected from target job titles while the full AI plan refreshes.",
            "estimated_weeks": 2,
            "learning_path": {
                "approach": "project",
                "steps": [
                    f"Review the fundamentals of {skill}.",
                    f"Build a small portfolio feature using {skill}.",
                ],
                "recommended_resources": [],
            },
            "portfolio_project": {
                "title": f"{skill} portfolio mini-project",
                "description": f"Create a focused project that demonstrates practical {skill} usage.",
                "tech_stack": [skill],
                "features": ["Clear README", "Working demo", "Code quality notes"],
                "cv_impact": f"Shows practical readiness for roles requiring {skill}.",
            },
        }
        for index, skill in enumerate(skill_gap[:3])
    ]
    return {
        "headline": "Learning plan is refreshing",
        "cv_strength_tips": ["Keep your target role and recent projects explicit in the CV."],
        "priorities": priorities,
    }


def _fallback_digest(cv: dict[str, Any]) -> dict[str, Any]:
    label = ((cv.get("basics") or {}).get("label") or "your target role")
    skills = ", ".join((cv.get("skills") or [])[:4])
    snapshot = f"Profile is being refreshed for {label}."
    if skills:
        snapshot += f" Current highlighted skills: {skills}."
    return {
        "generated_for": f"Career Briefing for {label}",
        "profile_snapshot": snapshot,
        "digest_items": [{"summary": snapshot}],
    }


def _module_metadata(health: dict[str, Any] | None, jobs: list[dict[str, Any]], cv: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": "career-insights",
        "display_name": "Career Insights API",
        "runtime": "local-ollama",
        "model_name": (health or {}).get("ollama_model") or "llama3.2:3b",
        "ollama_base_url": (health or {}).get("ollama_base_url") or "http://127.0.0.1:11434",
        "quota_model": "local",
        "quota_note": "No cloud quota or API key. Limited by local Ollama latency, RAM/VRAM, and configured token budgets.",
        "token_budgets": {
            "skill_gap": 512,
            "learning_priority": 2048,
            "personalized_digest": 512,
        },
        "endpoints": [
            {"name": "Skill Gap", "method": "POST", "path": "/api/v1/skill-gap"},
            {"name": "Learning Priority", "method": "POST", "path": "/api/v1/learning-priority"},
            {"name": "Personalized Digest", "method": "POST", "path": "/api/v1/personalized-digest"},
        ],
        "input_counts": {
            "jobs": len(jobs),
            "cv_skills": len(cv.get("skills") or []),
            "cv_work": len(cv.get("work") or []),
            "cv_education": len(cv.get("education") or []),
        },
    }


def _candidate_to_freecv(candidate: dict[str, Any]) -> dict[str, Any]:
    profile = candidate.get("profile")
    resume = candidate.get("resume")
    cv = candidate.get("cv") or {}
    skills = sorted(
        {
            _clean(getattr(skill, "name", None))
            for skill in cv.get("skills", [])
            if _clean(getattr(skill, "name", None))
        },
        key=str.lower,
    )
    work = []
    for experience in cv.get("experiences", []):
        if not any([
            _clean(getattr(experience, "job_title", None)),
            _clean(getattr(experience, "company_name", None)),
            _clean(getattr(experience, "description", None)),
        ]):
            continue
        work.append({
            "company": _clean(getattr(experience, "company_name", None)),
            "position": _clean(getattr(experience, "job_title", None)),
            "location": None,
            "startDate": _clean(getattr(experience, "start_date_text", None)),
            "endDate": _clean(getattr(experience, "end_date_text", None)),
            "current": False,
            "summary": _clean(getattr(experience, "description", None)),
            "highlights": [],
        })

    education = []
    for item in cv.get("educations", []):
        if not any([
            _clean(getattr(item, "degree", None)),
            _clean(getattr(item, "institution", None)),
            _clean(getattr(item, "description", None)),
        ]):
            continue
        education.append({
            "institution": _clean(getattr(item, "institution", None)),
            "degree": _clean(getattr(item, "degree", None)),
            "field": None,
            "startDate": _clean(getattr(item, "start_date_text", None)),
            "endDate": _clean(getattr(item, "end_date_text", None)),
            "score": None,
            "summary": _clean(getattr(item, "description", None)),
            "highlights": [],
        })

    return {
        "$schema": "https://freecv.org/schema/cv/v1.json",
        "basics": {
            "name": _clean(getattr(profile, "professional_title", None)) or "HireNest candidate",
            "label": _clean(
                getattr(profile, "target_job_title", None)
                or getattr(profile, "professional_title", None)
            ),
            "email": None,
            "phone": None,
            "image": None,
            "summary": _clean(getattr(profile, "summary", None) or getattr(resume, "parsed_text", None)),
            "location": _clean(getattr(profile, "location", None)),
            "url": None,
            "profiles": [],
        },
        "work": work,
        "education": education,
        "skills": skills,
        "languages": [],
        "projects": [],
        "certificates": [],
        "references": [],
        "publications": [],
        "awards": [],
        "interests": [],
        "volunteer": [],
        "meta": {
            "version": "1.2",
            "generator": "hirenest",
        },
    }


def _offer_to_career_job(offer: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(offer.get("external_id") or f"hirenest-{offer['id']}"),
        "site": _clean(offer.get("source_name")) or "hirenest",
        "title": _clean(offer.get("title")) or "Untitled role",
        "company": _clean(offer.get("company_name")) or "Unknown company",
        "location": _clean(offer.get("location")) or "Not specified",
        "date_posted": _date_ms(offer.get("collected_at") or offer.get("created_at")),
        "job_url": _clean(offer.get("source_url")) or f"hirenest://job-offers/{offer['id']}",
        "is_remote": _is_remote(offer),
        "min_amount": None,
        "max_amount": None,
        "currency": None,
    }


def _date_ms(value: Any) -> int:
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    if isinstance(value, str):
        try:
            return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)
        except ValueError:
            pass
    return int(datetime.utcnow().timestamp() * 1000)


def _is_remote(offer: dict[str, Any]) -> bool:
    text = " ".join(
        str(offer.get(key) or "")
        for key in ["location", "employment_type", "description", "normalized_domain"]
    ).lower()
    return "remote" in text or "télétravail" in text or "teletravail" in text


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split()).strip()
    return text or None
