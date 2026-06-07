from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.api_errors import conflict, forbidden, not_found
from app.db.models import InterviewSession, User as DBUser
from app.integrations.ai_interview_client import AiInterviewClient
from app.schemas_ai_interview import InterviewSessionOut
from app.services.interview_context import build_interview_job_title


ACTIVE_INTERVIEW_STATUSES = {"created", "starting", "in_progress", "reconnecting", "awaiting_score"}
CLOSED_INTERVIEW_STATUSES = {"completed", "ended", "failed", "cancelled"}


def serialize_interview_session(row: InterviewSession) -> InterviewSessionOut:
    result = _json_dict(row.result_json) if row.result_json else {}
    return InterviewSessionOut(
        id=row.id,
        session_id=row.module_session_id,
        job_title=row.job_title,
        status=row.status,
        language=row.language,
        voice_preset=row.voice_preset,
        voice_speed=float(result.get("voice_speed", 1.0)),
        question_count=row.question_count,
        ws_url=f"/ws/interview/{row.module_session_id}",
        result=result or None,
        final_score=row.final_score,
    )


async def start_interview_session(
    db: Session,
    *,
    user: DBUser,
    job_title: str | None,
    consent: bool,
    voice_preset: str,
    voice_speed: float,
    language: str,
    question_count: int,
    client: AiInterviewClient,
) -> InterviewSessionOut:
    active = (
        db.query(InterviewSession)
        .filter(
            InterviewSession.user_id == user.id,
            InterviewSession.status.in_(ACTIVE_INTERVIEW_STATUSES),
        )
        .first()
    )
    if active:
        raise conflict("You already have an active interview session. End it before starting a new one.")

    module_job_title = build_interview_job_title(db, user, job_title)
    result = await client.start_interview(
        job_title=module_job_title,
        candidate_id=str(user.id),
        consent=consent,
        voice_preset=voice_preset,
        voice_speed=voice_speed,
        language=language,
        question_count=question_count,
    )
    module_session_id = str(result["session_id"])
    row = InterviewSession(
        user_id=user.id,
        module_session_id=module_session_id,
        job_title=module_job_title,
        status="in_progress",
        language=str(result.get("language") or language),
        voice_preset=str(result.get("voice_preset") or voice_preset),
        question_count=int(result.get("question_count") or question_count),
        ws_url=f"/ws/interview/{module_session_id}",
        result_json=json.dumps({"voice_speed": float(result.get("voice_speed") or voice_speed)}),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return serialize_interview_session(row)


def get_owned_interview_session(db: Session, *, user: DBUser, session_id: str) -> InterviewSession:
    row = db.query(InterviewSession).filter(InterviewSession.module_session_id == session_id).first()
    if not row:
        raise not_found("Interview session")
    if row.user_id != user.id and user.role != "admin":
        raise forbidden("Interview session belongs to another user")
    return row


async def submit_interview_answer(
    db: Session,
    *,
    user: DBUser,
    session_id: str,
    text: str,
    source: str,
    client: AiInterviewClient,
) -> dict[str, Any]:
    """Forward a candidate answer to the Interviewer module.

    This is the authoritative "Done speaking" path. The browser's speech
    recognition supplies the final transcript text. Ownership and session
    state are enforced here; the orchestrator only forwards the request.
    """
    row = get_owned_interview_session(db, user=user, session_id=session_id)
    if row.status in CLOSED_INTERVIEW_STATUSES:
        raise conflict("Interview session is closed.")
    return await client.submit_interview_answer(session_id, text=text, source=source)


async def end_interview_session(
    db: Session,
    *,
    user: DBUser,
    session_id: str,
    content_score: float | None,
    expected_points: str,
    client: AiInterviewClient,
) -> dict[str, Any]:
    row = get_owned_interview_session(db, user=user, session_id=session_id)
    if row.status in CLOSED_INTERVIEW_STATUSES:
        return _json_dict(row.result_json) if row.result_json else {
            "session_id": session_id,
            "status": row.status,
            "message": "Interview session is already closed.",
        }
    result = await client.end_interview(
        session_id,
        content_score=content_score,
        expected_points=expected_points,
    )
    existing = _json_dict(row.result_json) if row.result_json else {}
    merged_result = {**existing, **result}
    row.status = "completed"
    row.result_json = json.dumps(merged_result)
    final_score = result.get("final_score") or result.get("overall_score")
    row.final_score = float(final_score) if final_score is not None else None
    db.commit()
    return merged_result


async def force_end_active_interview_sessions(
    db: Session,
    *,
    user: DBUser,
    client: AiInterviewClient,
) -> dict[str, Any]:
    rows = (
        db.query(InterviewSession)
        .filter(
            InterviewSession.user_id == user.id,
            InterviewSession.status.in_(ACTIVE_INTERVIEW_STATUSES),
        )
        .all()
    )
    ended = []
    for row in rows:
        result: dict[str, Any] = {}
        try:
            result = await client.end_interview(row.module_session_id, content_score=None, expected_points="")
        except Exception as exc:
            result = {"warning": str(exc)}
        existing = _json_dict(row.result_json) if row.result_json else {}
        merged = {
            **existing,
            **result,
            "forced_stop": True,
            "session_id": row.module_session_id,
        }
        row.status = "completed"
        row.result_json = json.dumps(merged)
        final_score = result.get("final_score") or result.get("overall_score")
        row.final_score = float(final_score) if final_score is not None else row.final_score
        ended.append(row.module_session_id)
    db.commit()
    return {"ended_count": len(ended), "session_ids": ended}


async def get_interview_transcript_history(
    db: Session,
    *,
    user: DBUser,
    session_id: str,
    client: AiInterviewClient,
) -> dict[str, Any]:
    row = get_owned_interview_session(db, user=user, session_id=session_id)
    data = await client.get_interview_transcript(session_id)
    items = []
    for item in data.get("transcripts") or []:
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        items.append({
            "speaker": "candidate",
            "text": text,
            "turn_index": item.get("segment_index"),
            "timestamp_ms": item.get("start_ms"),
            "final": True,
            "event_type": "feature.transcript",
        })
    if row.result_json:
        result = _json_dict(row.result_json)
        for item in result.get("live_transcript") or []:
            text = str(item.get("text") or "").strip()
            speaker = item.get("speaker")
            if text and speaker in {"ai", "candidate", "system"}:
                items.append({
                    "speaker": speaker,
                    "text": text,
                    "turn_index": item.get("turn_index"),
                    "timestamp_ms": item.get("timestamp_ms"),
                    "final": bool(item.get("final", True)),
                    "event_type": item.get("event_type"),
                })
        for turn in result.get("turns") or []:
            question = str(turn.get("question") or "").strip()
            answer = str(turn.get("answer") or "").strip()
            turn_index = turn.get("turn_index")
            if question:
                items.append({
                    "speaker": "ai",
                    "text": question,
                    "turn_index": turn_index,
                    "final": True,
                    "event_type": "interview.question",
                })
            if answer:
                items.append({
                    "speaker": "candidate",
                    "text": answer,
                    "turn_index": turn_index,
                    "final": True,
                    "event_type": "interview.answer",
                })
    items.sort(key=lambda item: (
        item.get("turn_index") if item.get("turn_index") is not None else 9999,
        0 if item.get("speaker") == "ai" else 1,
    ))
    deduped = []
    seen = set()
    for item in items:
        key = (item.get("speaker"), item.get("turn_index"), item.get("text"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return {"session_id": session_id, "items": deduped}


def list_interview_sessions(db: Session, *, user: DBUser, limit: int = 20) -> list[InterviewSessionOut]:
    query = db.query(InterviewSession)
    if user.role != "admin":
        query = query.filter(InterviewSession.user_id == user.id)
    rows = query.order_by(InterviewSession.created_at.desc(), InterviewSession.id.desc()).limit(limit).all()
    return [serialize_interview_session(row) for row in rows]


def _json_dict(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
