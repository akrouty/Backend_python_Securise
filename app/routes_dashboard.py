from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.core import get_session
from app.db.models import User as DBUser
from app.schemas_dashboard import DashboardStatsOut
from app.security.dependencies import require_candidate_user
from app.services.dashboard_stats import build_candidate_dashboard_stats


router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/me", response_model=DashboardStatsOut)
def get_my_dashboard_stats(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    return build_candidate_dashboard_stats(db, user_id=current_user.id)
