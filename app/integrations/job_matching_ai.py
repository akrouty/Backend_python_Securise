from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from app.schemas_matching import MatchingAiPayload
from app.security import settings


@dataclass(frozen=True)
class JobMatchingAiResult:
    ai_model: str
    semantic_score: float | None
    matched_skills: list[str]
    missing_skills: list[str]
    notes: list[str]
    integration_status: str


class JobMatchingAiAdapter:
    """Adapter around the external job-api semantic matching approach."""

    def __init__(
        self,
        *,
        enabled: bool,
        model_name: str,
        threshold: float,
        mode: str,
    ) -> None:
        self.enabled = enabled
        self.model_name = model_name
        self.threshold = threshold
        self.mode = mode

    def score(self, payload: MatchingAiPayload) -> JobMatchingAiResult:
        matched_skills, missing_skills = self._compare_skills(
            payload.candidate.skills,
            payload.job_offer.skills,
        )

        if not self.enabled:
            return JobMatchingAiResult(
                ai_model=self.model_name,
                semantic_score=None,
                matched_skills=matched_skills,
                missing_skills=missing_skills,
                notes=["Semantic matching is disabled by configuration."],
                integration_status="disabled",
            )

        try:
            model = _load_sentence_transformer(self.model_name)
            cosine_similarity = _load_cosine_similarity()
        except Exception as exc:
            return JobMatchingAiResult(
                ai_model=self.model_name,
                semantic_score=None,
                matched_skills=matched_skills,
                missing_skills=missing_skills,
                notes=[
                    "Semantic matching adapter is ready, but required AI dependencies or model files are not available.",
                    f"{type(exc).__name__}: {exc}",
                ],
                integration_status="not_ready",
            )

        candidate_text = self._candidate_to_text(payload)
        job_text = self._job_to_text(payload)
        if not candidate_text or not job_text:
            return JobMatchingAiResult(
                ai_model=self.model_name,
                semantic_score=None,
                matched_skills=matched_skills,
                missing_skills=missing_skills,
                notes=["Candidate or job offer text is insufficient for semantic scoring."],
                integration_status="insufficient_input",
            )

        try:
            candidate_vector = model.encode(candidate_text, convert_to_numpy=True)
            job_vector = model.encode(job_text, convert_to_numpy=True)
            score = float(
                cosine_similarity(
                    candidate_vector.reshape(1, -1),
                    job_vector.reshape(1, -1),
                )[0][0]
            )
        except Exception as exc:
            return JobMatchingAiResult(
                ai_model=self.model_name,
                semantic_score=None,
                matched_skills=matched_skills,
                missing_skills=missing_skills,
                notes=[f"Semantic scoring failed during model inference: {type(exc).__name__}: {exc}"],
                integration_status="error",
            )

        notes = [
            f"Semantic score computed with {self.mode}.",
            f"Configured acceptance threshold is {self.threshold:.2f}.",
        ]
        if score < self.threshold:
            notes.append("Score is below the configured semantic matching threshold.")

        return JobMatchingAiResult(
            ai_model=self.model_name,
            semantic_score=round(score, 4),
            matched_skills=matched_skills,
            missing_skills=missing_skills,
            notes=notes,
            integration_status="ready",
        )

    def _candidate_to_text(self, payload: MatchingAiPayload) -> str:
        candidate = payload.candidate
        experiences = " ".join(
            " ".join(
                part
                for part in [
                    experience.job_title,
                    experience.company_name,
                    experience.description,
                ]
                if part
            )
            for experience in candidate.experiences
        )
        educations = " ".join(
            " ".join(
                part
                for part in [
                    education.degree,
                    education.institution,
                    education.description,
                ]
                if part
            )
            for education in candidate.educations
        )
        parts = [
            f"Target job title: {candidate.target_job_title or ''}.",
            f"Target domain: {candidate.target_domain or ''}.",
            f"Experience level: {candidate.experience_level or ''}.",
            f"Skills: {', '.join(candidate.skills)}.",
            f"Summary: {candidate.summary or ''}.",
            f"Experience: {experiences}.",
            f"Education: {educations}.",
        ]
        return _compact_text(" ".join(parts))

    def _job_to_text(self, payload: MatchingAiPayload) -> str:
        job_offer = payload.job_offer
        parts = [
            f"Job title: {job_offer.normalized_title or job_offer.title}.",
            f"Domain: {job_offer.normalized_domain or ''}.",
            f"Experience level: {job_offer.experience_level or ''}.",
            f"Skills: {', '.join(job_offer.skills)}.",
            f"Description: {job_offer.description or ''}.",
        ]
        return _compact_text(" ".join(parts))

    def _compare_skills(self, candidate_skills: list[str], job_skills: list[str]) -> tuple[list[str], list[str]]:
        candidate_lookup = {_skill_key(skill): skill for skill in candidate_skills if _skill_key(skill)}
        matched: list[str] = []
        missing: list[str] = []

        for skill in job_skills:
            key = _skill_key(skill)
            if not key:
                continue
            if key in candidate_lookup:
                matched.append(skill)
            else:
                missing.append(skill)

        return sorted(set(matched), key=str.lower), sorted(set(missing), key=str.lower)


def score_job_match(payload: MatchingAiPayload) -> JobMatchingAiResult:
    return _get_adapter().score(payload)


def _get_adapter() -> JobMatchingAiAdapter:
    return JobMatchingAiAdapter(
        enabled=settings.SEMANTIC_MATCHING_ENABLED,
        model_name=settings.SEMANTIC_MATCHING_MODEL,
        threshold=settings.SEMANTIC_MATCHING_THRESHOLD,
        mode=settings.SEMANTIC_MATCHING_MODE,
    )


@lru_cache(maxsize=4)
def _load_sentence_transformer(model_name: str) -> Any:
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


@lru_cache(maxsize=1)
def _load_cosine_similarity() -> Any:
    from sklearn.metrics.pairwise import cosine_similarity

    return cosine_similarity


def _compact_text(value: str) -> str:
    return " ".join(value.split()).strip()


def _skill_key(value: str) -> str:
    return " ".join(value.casefold().split())
