from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class JobOfferIn(BaseModel):
    external_id: str | None = None
    title: str
    company_name: str | None = None
    location: str | None = None
    description: str | None = None
    normalized_title: str | None = None
    normalized_domain: str | None = None
    experience_level: str | None = None
    employment_type: str | None = None
    source_name: str | None = None
    source_url: str | None = None
    collected_at: datetime | None = None
    skills: list[str] = Field(default_factory=list)


class JobOfferBatchIn(BaseModel):
    offers: list[JobOfferIn]


class JobOfferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_id: str | None
    title: str
    company_name: str | None
    location: str | None
    description: str | None
    normalized_title: str | None
    normalized_domain: str | None
    experience_level: str | None
    employment_type: str | None
    source_name: str | None
    source_url: str | None
    is_active: bool
    collected_at: datetime | None
    created_at: datetime
    updated_at: datetime | None
    skills: list[str]
    is_favorite: bool = False
