from __future__ import annotations

import json
from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from app.db.models import JobMatchResult
from app.integrations.job_matching_ai import JobMatchingAiResult, score_job_match
from app.job_offers import favorite_job_offer_ids, get_job_offer_by_id, list_job_offers, serialize_job_offer
from app.schemas_matching import MatchingAiPayload
from app.services.ai_readiness import build_ai_matching_payload, read_candidate_structured_data


def compatibility_label(score: float | None, *, matched_skills: list[str], missing_skills: list[str]) -> str:
    if score is not None:
        if score >= 0.80:
            return "very_good"
        if score >= 0.65:
            return "good"
        if score >= 0.45:
            return "medium"
        return "low"

    total_skills = len(matched_skills) + len(missing_skills)
    coverage = len(matched_skills) / total_skills if total_skills else 0.0
    if coverage >= 0.80:
        return "very_good"
    if coverage >= 0.55:
        return "good"
    if coverage >= 0.30:
        return "medium"
    return "low"


def recommendation_text(label: str, missing_skills: list[str]) -> str:
    if label == "very_good":
        return "Strong match. This offer is a high-priority application target."
    if label == "good":
        return "Good match. Apply and address the remaining skill gaps in your application."
    if label == "medium":
        if missing_skills:
            return f"Possible match. Improve or highlight {', '.join(missing_skills[:3])} to become more competitive."
        return "Possible match. Review the offer details before applying."
    if missing_skills:
        return f"Low match for now. Focus on {', '.join(missing_skills[:3])} before prioritizing this role."
    return "Low match for now. Keep this as a secondary option."


def get_or_compute_match_result(db: Session, *, user_id: int, job_offer_id: int) -> tuple[dict | None, list[str]]:
    existing = (
        db.query(JobMatchResult)
        .filter(JobMatchResult.user_id == user_id, JobMatchResult.job_offer_id == job_offer_id)
        .first()
    )
    if existing:
        offer = get_job_offer_by_id(db, job_offer_id)
        if not offer:
            return None, ["job_offer"]
        return _serialize_match_result(existing, serialize_job_offer(offer)), []

    payload, missing = build_ai_matching_payload(db, user_id=user_id, job_offer_id=job_offer_id)
    if missing or payload is None:
        return None, missing

    ai_result = score_job_match(payload)
    persisted = persist_match_result(db, user_id=user_id, job_offer_id=job_offer_id, ai_result=ai_result)
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        return None, ["job_offer"]
    return _serialize_match_result(persisted, serialize_job_offer(offer)), []


def compute_ai_score_and_persist(
    db: Session,
    *,
    user_id: int,
    job_offer_id: int,
    payload: MatchingAiPayload,
) -> JobMatchingAiResult:
    ai_result = score_job_match(payload)
    persist_match_result(db, user_id=user_id, job_offer_id=job_offer_id, ai_result=ai_result)
    return ai_result


def persist_match_result(
    db: Session,
    *,
    user_id: int,
    job_offer_id: int,
    ai_result: JobMatchingAiResult,
) -> JobMatchResult:
    label = compatibility_label(
        ai_result.semantic_score,
        matched_skills=ai_result.matched_skills,
        missing_skills=ai_result.missing_skills,
    )
    result = (
        db.query(JobMatchResult)
        .filter(JobMatchResult.user_id == user_id, JobMatchResult.job_offer_id == job_offer_id)
        .first()
    )
    if result is None:
        result = JobMatchResult(user_id=user_id, job_offer_id=job_offer_id)
        db.add(result)

    result.ai_model = ai_result.ai_model
    result.semantic_score = ai_result.semantic_score
    result.matched_skills_json = json.dumps(ai_result.matched_skills)
    result.missing_skills_json = json.dumps(ai_result.missing_skills)
    result.compatibility_label = label
    result.integration_status = ai_result.integration_status
    result.notes_json = json.dumps(ai_result.notes)
    db.commit()
    db.refresh(result)
    return result


def list_candidate_job_matches(db: Session, *, user_id: int, limit: int = 20) -> list[dict]:
    matches: list[dict] = []
    favorite_ids = favorite_job_offer_ids(db, user_id=user_id)
    offers = list_job_offers(db, skip=0, limit=limit)
    offer_ids = [offer.id for offer in offers]
    existing_results = (
        db.query(JobMatchResult)
        .filter(JobMatchResult.user_id == user_id, JobMatchResult.job_offer_id.in_(offer_ids))
        .all()
        if offer_ids
        else []
    )
    results_by_offer_id = {result.job_offer_id: result for result in existing_results}

    for offer in offers:
        offer_data = serialize_job_offer(offer)
        existing = results_by_offer_id.get(offer.id)
        if existing:
            result = _serialize_match_result(existing, offer_data)
        else:
            result = _candidate_offer_fallback(offer_data, ["not_scored"])
        result["is_favorite"] = result["job_offer_id"] in favorite_ids
        matches.append(result)

    matches.sort(
        key=lambda item: (
            item["semantic_score"] is not None,
            item["semantic_score"] or 0.0,
            len(item["matched_skills"]),
        ),
        reverse=True,
    )
    return matches


def get_candidate_job_match(db: Session, *, user_id: int, job_offer_id: int) -> tuple[dict | None, list[str]]:
    result, missing = get_or_compute_match_result(db, user_id=user_id, job_offer_id=job_offer_id)
    if result is not None:
        result["is_favorite"] = job_offer_id in favorite_job_offer_ids(db, user_id=user_id)
    return result, missing


def build_skills_gap_insight(db: Session, *, user_id: int) -> dict:
    matches = list_candidate_job_matches(db, user_id=user_id, limit=200)
    missing_counter: Counter[str] = Counter()
    matched_counter: Counter[str] = Counter()

    for match in matches:
        missing_counter.update(match["missing_skills"])
        matched_counter.update(match["matched_skills"])

    return {
        "candidate_user_id": user_id,
        "top_missing_skills": [
            {"skill": skill, "count": count}
            for skill, count in missing_counter.most_common(10)
        ],
        "strong_skills": [
            {"skill": skill, "count": count}
            for skill, count in matched_counter.most_common(10)
        ],
        "recommendation": _skills_gap_recommendation(missing_counter),
    }


def build_candidate_recommendations(db: Session, *, user_id: int) -> dict:
    matches = list_candidate_job_matches(db, user_id=user_id, limit=100)
    best_matches = [match for match in matches if match["compatibility_label"] in {"good", "very_good"}][:5]
    upskill_targets = Counter()
    for match in matches[:20]:
        upskill_targets.update(match["missing_skills"])

    return {
        "candidate_user_id": user_id,
        "best_job_matches": best_matches,
        "upskill_targets": [
            {"skill": skill, "count": count}
            for skill, count in upskill_targets.most_common(5)
        ],
        "next_action": _next_action(best_matches, upskill_targets),
    }


def build_top_domains_insight(db: Session, *, user_id: int) -> dict:
    matches = list_candidate_job_matches(db, user_id=user_id, limit=200)
    domain_scores: dict[str, list[float]] = defaultdict(list)
    title_scores: dict[str, list[float]] = defaultdict(list)

    for match in matches:
        score = match["semantic_score"]
        if score is None:
            score = len(match["matched_skills"]) / max(1, len(match["matched_skills"]) + len(match["missing_skills"]))
        if match.get("normalized_domain"):
            domain_scores[match["normalized_domain"]].append(score)
        if match.get("normalized_title") or match.get("title"):
            title_scores[match.get("normalized_title") or match["title"]].append(score)

    return {
        "candidate_user_id": user_id,
        "top_domains": _average_ranked(domain_scores),
        "top_titles": _average_ranked(title_scores),
    }


def _serialize_match_result(result: JobMatchResult, offer: dict) -> dict:
    matched_skills = _read_json_list(result.matched_skills_json)
    missing_skills = _read_json_list(result.missing_skills_json)
    label = result.compatibility_label
    return {
        "job_offer_id": result.job_offer_id,
        "title": offer["title"],
        "company_name": offer.get("company_name"),
        "location": offer.get("location"),
        "normalized_title": offer.get("normalized_title"),
        "normalized_domain": offer.get("normalized_domain"),
        "semantic_score": result.semantic_score,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "compatibility_label": label,
        "recommendation": recommendation_text(label, missing_skills),
        "source_url": offer.get("source_url"),
        "integration_status": result.integration_status,
        "is_favorite": offer.get("is_favorite", False),
    }


def _candidate_offer_fallback(offer: dict, missing: list[str]) -> dict:
    recommendation = (
        "Not scored yet. Request AI scoring to generate a personalized match."
        if missing == ["not_scored"]
        else f"Complete missing data first: {', '.join(missing)}."
    )
    return {
        "job_offer_id": offer["id"],
        "title": offer["title"],
        "company_name": offer.get("company_name"),
        "location": offer.get("location"),
        "normalized_title": offer.get("normalized_title"),
        "normalized_domain": offer.get("normalized_domain"),
        "semantic_score": None,
        "matched_skills": [],
        "missing_skills": offer.get("skills", []),
        "compatibility_label": "low",
        "recommendation": recommendation,
        "source_url": offer.get("source_url"),
        "integration_status": "missing_input",
        "is_favorite": offer.get("is_favorite", False),
    }


def _read_json_list(value: str) -> list[str]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if str(item).strip()]


def _skills_gap_recommendation(missing_counter: Counter[str]) -> str:
    common = [skill for skill, _count in missing_counter.most_common(3)]
    if not common:
        return "No major recurring skill gaps were found from the imported offers."
    return f"Prioritize learning or showcasing: {', '.join(common)}."


def _next_action(best_matches: list[dict], upskill_targets: Counter[str]) -> str:
    if best_matches:
        return "Start with the strongest matches and tailor your resume around their required skills."
    if upskill_targets:
        return f"Improve the recurring gaps first: {', '.join(skill for skill, _ in upskill_targets.most_common(3))}."
    return "Import more job offers or complete your profile and CV extraction to unlock better recommendations."


def _average_ranked(items: dict[str, list[float]]) -> list[dict]:
    ranked = [
        {"name": name, "average_score": round(sum(scores) / len(scores), 4), "job_count": len(scores)}
        for name, scores in items.items()
        if scores
    ]
    ranked.sort(key=lambda item: (item["average_score"], item["job_count"]), reverse=True)
    return ranked[:10]
