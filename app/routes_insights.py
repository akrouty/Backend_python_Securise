from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from app.db.core import get_session
from app.db.models import User as DBUser
from app.integrations.career_insights_client import (
    CareerInsightsError,
    CareerInsightsUnavailable,
    get_career_insights_client,
)
from app.schemas_matching import CandidateRecommendationsOut, SkillsGapInsightOut, TopDomainsInsightOut
from app.security.dependencies import require_candidate_user
from app.services.candidate_matching import (
    build_candidate_recommendations,
    build_skills_gap_insight,
    build_top_domains_insight,
)
from app.services.career_insights_service import build_ai_career_insights

router = APIRouter(tags=["candidate-insights"])


@router.get("/insights/me/skills-gap", response_model=SkillsGapInsightOut)
def get_my_skills_gap(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    return build_skills_gap_insight(db, user_id=current_user.id)


@router.get("/insights/me/recommendations", response_model=CandidateRecommendationsOut)
def get_my_recommendations(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    return build_candidate_recommendations(db, user_id=current_user.id)


@router.get("/insights/me/career-insights")
async def get_my_ai_career_insights(
    background_tasks: BackgroundTasks,
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
) -> dict[str, Any]:
    try:
        return await build_ai_career_insights(
            db,
            user_id=current_user.id,
            client=get_career_insights_client(),
            background_tasks=background_tasks,
        )
    except (CareerInsightsUnavailable, CareerInsightsError) as exc:
        return {
            "available": False,
            "status": "unavailable",
            "missing_inputs": [],
            "error": str(exc),
            "skill_gap": [],
            "learning_priority": None,
            "personalized_digest": None,
            "jobs": [],
        }


@router.get("/insights/me/top-domains", response_model=TopDomainsInsightOut)
def get_my_top_domains(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    return build_top_domains_insight(db, user_id=current_user.id)
