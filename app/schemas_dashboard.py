from __future__ import annotations

from pydantic import BaseModel


class DashboardCriterionOut(BaseModel):
    key: str
    label: str
    complete: bool
    points: int
    max_points: int
    detail: str
    action: str | None = None
    href: str | None = None


class DashboardStatsOut(BaseModel):
    has_profile: bool
    profile_is_auto_generated: bool = False
    has_resume: bool
    resume_status: str
    resume_status_label: str
    extracted_skills: int
    experience_count: int
    education_count: int
    recommended_jobs: int
    matched_jobs: int
    active_job_offers: int
    qcm_completed: int
    interview_completed: int
    recommendation_progress: int
    recommendation_progress_label: str
    recommendation_progress_detail: str
    next_action: str
    next_action_href: str
    criteria: list[DashboardCriterionOut]
    last_updated_at: str
    source: str = "live"
