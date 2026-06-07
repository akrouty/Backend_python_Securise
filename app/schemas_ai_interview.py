from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class QcmGenerateIn(BaseModel):
    job_title: str | None = Field(default=None, max_length=120)


class QcmAnswerIn(BaseModel):
    question_id: int
    selected: str = Field(min_length=1, max_length=1)


class QcmSubmitIn(BaseModel):
    answers: list[QcmAnswerIn]


class QcmSessionOut(BaseModel):
    id: int
    session_id: str
    job_title: str
    status: str
    questions: list[dict[str, Any]]
    answers: list[dict[str, Any]] | None = None
    result: dict[str, Any] | None = None
    score_percent: float | None = None


class QcmSubmitOut(BaseModel):
    session_id: str
    score_percent: float
    correct_count: int
    total: int
    per_question: list[dict[str, Any]]
    skill_map: dict[str, Any]


class InterviewStartIn(BaseModel):
    job_title: str | None = Field(default=None, max_length=120)
    consent: bool = False
    voice_preset: str = Field(default="Jasper", max_length=50)
    voice_speed: float = Field(default=1.0, ge=0.75, le=1.25)
    language: Literal["en", "fr"] = "en"
    question_count: int = Field(default=8, ge=3, le=12)


class InterviewEndIn(BaseModel):
    content_score: float | None = Field(default=None, ge=0, le=100)
    expected_points: str = Field(default="", max_length=2000)


class InterviewAnswerIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    source: str = Field(default="browser", max_length=40)


class InterviewSessionOut(BaseModel):
    id: int
    session_id: str
    job_title: str
    status: str
    language: str
    voice_preset: str
    voice_speed: float | None = None
    question_count: int
    ws_url: str
    result: dict[str, Any] | None = None
    final_score: float | None = None


class InterviewTranscriptItem(BaseModel):
    speaker: Literal["ai", "candidate", "system"] = "candidate"
    text: str
    turn_index: int | None = None
    timestamp_ms: int | None = None
    final: bool = True
    event_type: str | None = None


class InterviewTranscriptOut(BaseModel):
    session_id: str
    items: list[InterviewTranscriptItem]


class AiInterviewHealthOut(BaseModel):
    available: bool
    base_url: str
    detail: dict[str, Any] | str | None = None
