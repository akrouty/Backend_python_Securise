from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CandidateProfileBase(BaseModel):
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


class CandidateProfileCreate(CandidateProfileBase):
    pass


class CandidateProfileUpdate(CandidateProfileBase):
    pass


class CandidateProfileOut(CandidateProfileBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime | None
