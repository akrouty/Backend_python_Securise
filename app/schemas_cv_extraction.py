from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class SkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class ExperienceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_title: str | None
    company_name: str | None
    start_date_text: str | None
    end_date_text: str | None
    description: str | None


class EducationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    degree: str | None
    institution: str | None
    start_date_text: str | None
    end_date_text: str | None
    description: str | None


class CVExtractionResultOut(BaseModel):
    user_id: int
    skills: list[SkillOut]
    experiences: list[ExperienceOut]
    educations: list[EducationOut]
