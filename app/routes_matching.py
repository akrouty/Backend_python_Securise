from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api_errors import bad_request, not_found
from app.db.core import get_session
from app.db.models import User as DBUser
from app.schemas_matching import CandidateJobMatchOut, MatchingAiScoreOut, MatchingPreviewOut
from app.security.dependencies import require_candidate_user, require_extracted_candidate_context
from app.services.candidate_matching import (
    compute_ai_score_and_persist,
    get_candidate_job_match,
    list_candidate_job_matches,
)
from app.services.ai_readiness import build_ai_matching_payload, build_matching_preview

router = APIRouter(tags=["matching"])


@router.get("/matching/preview/{job_offer_id}", response_model=MatchingPreviewOut)
def get_my_matching_preview(
    job_offer_id: int,
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    result = build_matching_preview(db, user_id=current_user.id, job_offer_id=job_offer_id)
    if "job_offer" in result["missing"]:
        raise not_found("Job offer")
    return result


@router.post("/matching/ai-score/{job_offer_id}", response_model=MatchingAiScoreOut)
def score_my_job_offer_match(
    job_offer_id: int,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    payload, missing = build_ai_matching_payload(db, user_id=current_user.id, job_offer_id=job_offer_id)
    if "job_offer" in missing:
        raise not_found("Job offer")
    if missing or payload is None:
        raise bad_request(f"Candidate or job offer data is incomplete: {', '.join(missing)}")

    result = compute_ai_score_and_persist(db, user_id=current_user.id, job_offer_id=job_offer_id, payload=payload)
    return MatchingAiScoreOut(
        candidate_user_id=current_user.id,
        job_offer_id=job_offer_id,
        ai_model=result.ai_model,
        semantic_score=result.semantic_score,
        matched_skills=result.matched_skills,
        missing_skills=result.missing_skills,
        notes=result.notes,
        integration_status=result.integration_status,
    )


@router.get("/matching/me/jobs", response_model=list[CandidateJobMatchOut])
def list_my_matching_jobs(
    limit: int = Query(default=20, ge=1, le=60),
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    return list_candidate_job_matches(db, user_id=current_user.id, limit=limit)


@router.get("/matching/me/jobs/{job_offer_id}", response_model=CandidateJobMatchOut)
def get_my_matching_job(
    job_offer_id: int,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    result, missing = get_candidate_job_match(db, user_id=current_user.id, job_offer_id=job_offer_id)
    if "job_offer" in missing:
        raise not_found("Job offer")
    if result is None:
        raise bad_request(f"Candidate or job offer data is incomplete: {', '.join(missing)}")
    return result
