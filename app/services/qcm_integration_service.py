from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.api_errors import forbidden, not_found
from app.db.models import QcmSession, User as DBUser
from app.integrations.ai_interview_client import AiInterviewClient
from app.schemas_ai_interview import QcmSessionOut
from app.services.interview_context import build_mcq_context


def serialize_qcm_session(row: QcmSession) -> QcmSessionOut:
    return QcmSessionOut(
        id=row.id,
        session_id=row.module_session_id,
        job_title=row.job_title,
        status=row.status,
        questions=_json_list(row.questions_json),
        answers=_json_list(row.answers_json) if row.answers_json else None,
        result=_json_dict(row.result_json) if row.result_json else None,
        score_percent=row.score_percent,
    )


async def generate_qcm_session(
    db: Session,
    *,
    user: DBUser,
    job_title: str | None,
    client: AiInterviewClient,
) -> QcmSessionOut:
    module_job_title, skills = build_mcq_context(db, user, job_title)
    result = await client.generate_mcq(
        job_title=module_job_title,
        candidate_id=str(user.id),
        skills=skills or None,
    )
    module_session_id = str(result["session_id"])
    questions = [_normalize_question(question) for question in (result.get("questions") or [])]

    row = QcmSession(
        user_id=user.id,
        module_session_id=module_session_id,
        job_title=module_job_title,
        status="generated",
        questions_json=json.dumps(questions),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize_qcm_session(row)


def get_owned_qcm_session(db: Session, *, user: DBUser, session_id: str) -> QcmSession:
    row = db.query(QcmSession).filter(QcmSession.module_session_id == session_id).first()
    if not row:
        raise not_found("QCM session")
    if row.user_id != user.id and user.role != "admin":
        raise forbidden("QCM session belongs to another user")
    return row


async def refresh_qcm_session(
    db: Session,
    *,
    user: DBUser,
    session_id: str,
    client: AiInterviewClient,
) -> QcmSessionOut:
    row = get_owned_qcm_session(db, user=user, session_id=session_id)
    data = await client.get_mcq(session_id)
    row.questions_json = json.dumps([
        _normalize_question(question)
        for question in (data.get("questions") or [])
    ])
    if data.get("answers") is not None:
        row.answers_json = json.dumps(data.get("answers") or [])
    if data.get("score") is not None:
        row.score_percent = float(data["score"])
    if data.get("skill_map") is not None:
        row.result_json = json.dumps({"skill_map": data["skill_map"], "score_percent": data.get("score")})
    db.commit()
    db.refresh(row)
    return serialize_qcm_session(row)


async def submit_qcm_session(
    db: Session,
    *,
    user: DBUser,
    session_id: str,
    answers: list[dict[str, Any]],
    client: AiInterviewClient,
) -> dict[str, Any]:
    row = get_owned_qcm_session(db, user=user, session_id=session_id)
    result = await client.submit_mcq(session_id, answers)
    row.status = "completed"
    row.answers_json = json.dumps(answers)
    row.result_json = json.dumps(result)
    row.score_percent = float(result.get("score_percent") or 0)
    db.commit()
    return result


def list_qcm_sessions(db: Session, *, user: DBUser, limit: int = 20) -> list[QcmSessionOut]:
    query = db.query(QcmSession)
    if user.role != "admin":
        query = query.filter(QcmSession.user_id == user.id)
    rows = query.order_by(QcmSession.created_at.desc(), QcmSession.id.desc()).limit(limit).all()
    return [serialize_qcm_session(row) for row in rows]


def _json_list(value: str | None) -> list[dict[str, Any]]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _json_dict(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _normalize_question(question: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(question)
    if "question" not in normalized and "question_text" in normalized:
        normalized["question"] = normalized["question_text"]
    return normalized
