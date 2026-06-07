from __future__ import annotations

from pydantic import BaseModel

from app.schemas_candidate_profile import CandidateProfileOut
from app.schemas_cv_extraction import CVExtractionResultOut
from app.schemas_job_offer import JobOfferOut
from app.schemas_resume import ResumeOut


class CandidateMatchingDataOut(BaseModel):
    user_id: int
    profile: CandidateProfileOut | None
    resume: ResumeOut | None
    cv: CVExtractionResultOut


class MatchingPreviewMessageOut(BaseModel):
    mode: str
    message: str


class MatchingPreviewOut(BaseModel):
    ready: bool
    missing: list[str]
    candidate: CandidateMatchingDataOut
    job_offer: JobOfferOut | None
    preview: MatchingPreviewMessageOut | None


class MatchingCandidateExperiencePayload(BaseModel):
    job_title: str | None = None
    company_name: str | None = None
    start_date_text: str | None = None
    end_date_text: str | None = None
    description: str | None = None


class MatchingCandidateEducationPayload(BaseModel):
    degree: str | None = None
    institution: str | None = None
    start_date_text: str | None = None
    end_date_text: str | None = None
    description: str | None = None


class MatchingCandidatePayload(BaseModel):
    user_id: int
    target_domain: str | None = None
    target_job_title: str | None = None
    experience_level: str | None = None
    summary: str | None = None
    skills: list[str]
    experiences: list[MatchingCandidateExperiencePayload]
    educations: list[MatchingCandidateEducationPayload]


class MatchingJobOfferPayload(BaseModel):
    id: int
    title: str
    normalized_title: str | None = None
    normalized_domain: str | None = None
    experience_level: str | None = None
    description: str | None = None
    skills: list[str]


class MatchingAiPayload(BaseModel):
    candidate: MatchingCandidatePayload
    job_offer: MatchingJobOfferPayload


class MatchingAiScoreOut(BaseModel):
    candidate_user_id: int
    job_offer_id: int
    ai_model: str
    semantic_score: float | None
    matched_skills: list[str]
    missing_skills: list[str]
    notes: list[str]
    integration_status: str


class CandidateJobMatchOut(BaseModel):
    job_offer_id: int
    title: str
    company_name: str | None
    location: str | None
    normalized_title: str | None = None
    normalized_domain: str | None = None
    semantic_score: float | None
    matched_skills: list[str]
    missing_skills: list[str]
    compatibility_label: str
    recommendation: str
    source_url: str | None
    integration_status: str
    is_favorite: bool = False


class SkillInsightItemOut(BaseModel):
    skill: str
    count: int


class SkillsGapInsightOut(BaseModel):
    candidate_user_id: int
    top_missing_skills: list[SkillInsightItemOut]
    strong_skills: list[SkillInsightItemOut]
    recommendation: str


class CandidateRecommendationsOut(BaseModel):
    candidate_user_id: int
    best_job_matches: list[CandidateJobMatchOut]
    upskill_targets: list[SkillInsightItemOut]
    next_action: str


class TopDomainInsightItemOut(BaseModel):
    name: str
    average_score: float
    job_count: int


class TopDomainsInsightOut(BaseModel):
    candidate_user_id: int
    top_domains: list[TopDomainInsightItemOut]
    top_titles: list[TopDomainInsightItemOut]
