from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from jose import JWTError
from sqlalchemy.orm import Session

from app.api_errors import bad_request
from app.db.core import SessionLocal, get_session
from app.db.models import User as DBUser
from app.integrations.ai_interview_client import (
    AiInterviewModuleError,
    AiInterviewModuleUnavailable,
    get_ai_interview_client,
)
from app.schemas_ai_interview import (
    AiInterviewHealthOut,
    InterviewAnswerIn,
    InterviewEndIn,
    InterviewSessionOut,
    InterviewStartIn,
    InterviewTranscriptOut,
)
from app.security.auth import _decode_required
from app.security.dependencies import require_extracted_candidate_context
from app.services.interview_integration_service import (
    ACTIVE_INTERVIEW_STATUSES,
    CLOSED_INTERVIEW_STATUSES,
    end_interview_session,
    force_end_active_interview_sessions,
    get_interview_transcript_history,
    get_owned_interview_session,
    list_interview_sessions,
    serialize_interview_session,
    start_interview_session,
    submit_interview_answer,
)
from app.users import get_user

router = APIRouter(tags=["interview"])


@router.get("/interview/health", response_model=AiInterviewHealthOut)
async def ai_interview_health():
    client = get_ai_interview_client()
    try:
        detail = await client.health()
        return AiInterviewHealthOut(available=True, base_url=client.base_url, detail=detail)
    except Exception as exc:
        return AiInterviewHealthOut(available=False, base_url=client.base_url, detail=str(exc))


@router.get("/interview/voices")
async def ai_interview_voices(
    _current_user: DBUser = Depends(require_extracted_candidate_context),
):
    client = get_ai_interview_client()
    try:
        return await client.get_interview_voices()
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.get("/interview", response_model=list[InterviewSessionOut])
def list_my_interviews(
    limit: int = Query(default=20, ge=1, le=50),
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    return list_interview_sessions(db, user=current_user, limit=limit)


@router.post("/interview/start", response_model=InterviewSessionOut)
async def start_my_interview(
    body: InterviewStartIn,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    try:
        return await start_interview_session(
            db,
            user=current_user,
            job_title=body.job_title,
            consent=body.consent,
            voice_preset=body.voice_preset,
            voice_speed=body.voice_speed,
            language=body.language,
            question_count=body.question_count,
            client=get_ai_interview_client(),
        )
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.post("/interview/active/force-end")
async def force_end_my_active_interviews(
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    try:
        return await force_end_active_interview_sessions(
            db,
            user=current_user,
            client=get_ai_interview_client(),
        )
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.get("/interview/{session_id}", response_model=InterviewSessionOut)
def get_my_interview(
    session_id: str,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    return serialize_interview_session(get_owned_interview_session(db, user=current_user, session_id=session_id))


@router.post("/interview/{session_id}/answer")
async def submit_my_interview_answer(
    session_id: str,
    body: InterviewAnswerIn,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    """
    Submit a candidate answer (text) for the current question.

    This is the authoritative "Done speaking" path. The browser's speech
    recognition supplies the final transcript text, which is forwarded to
    the Interviewer module. The session must be active and owned by the
    caller.
    """
    try:
        return await submit_interview_answer(
            db,
            user=current_user,
            session_id=session_id,
            text=body.text,
            source=body.source,
            client=get_ai_interview_client(),
        )
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.post("/interview/{session_id}/end")
async def end_my_interview(
    session_id: str,
    body: InterviewEndIn,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    try:
        return await end_interview_session(
            db,
            user=current_user,
            session_id=session_id,
            content_score=body.content_score,
            expected_points=body.expected_points,
            client=get_ai_interview_client(),
        )
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.get("/interview/{session_id}/result")
def get_my_interview_result(
    session_id: str,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    row = get_owned_interview_session(db, user=current_user, session_id=session_id)
    return serialize_interview_session(row).result or {}


@router.get("/interview/{session_id}/transcript", response_model=InterviewTranscriptOut)
async def get_my_interview_transcript(
    session_id: str,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    try:
        return await get_interview_transcript_history(
            db,
            user=current_user,
            session_id=session_id,
            client=get_ai_interview_client(),
        )
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.websocket("/ws/interview/{session_id}")
async def interview_websocket_gateway(websocket: WebSocket, session_id: str):
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user = _user_from_token(token)
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    with SessionLocal() as db:
        try:
            row = get_owned_interview_session(db, user=user, session_id=session_id)
        except Exception:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        if row.status in CLOSED_INTERVIEW_STATUSES:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

    await websocket.accept()
    try:
        import websockets
    except ImportError:
        await websocket.send_json({
            "type": "error",
            "message": "WebSocket proxy dependency is missing. Install websockets in the backend environment.",
        })
        await websocket.close()
        return

    client = get_ai_interview_client()
    try:
        async with websockets.connect(client.websocket_url(session_id), max_size=8 * 1024 * 1024) as upstream:
            tasks = [
                asyncio.create_task(_client_to_upstream(websocket, upstream, session_id, user.id)),
                asyncio.create_task(_upstream_to_client(websocket, upstream, session_id, user.id)),
            ]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in pending:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            for task in done:
                exc = task.exception()
                if exc:
                    raise exc
    except WebSocketDisconnect:
        return
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        if _is_normal_ws_close(exc):
            return
        try:
            await websocket.send_json({
                "type": "error",
                "message": "Realtime interview connection was interrupted.",
            })
        except RuntimeError:
            return


def _user_from_token(token: str) -> DBUser | None:
    try:
        payload = _decode_required(token.strip().strip('"').strip("'"))
        if payload.get("typ") != "access":
            return None
        email = payload.get("sub")
        if not email:
            return None
    except JWTError:
        return None

    with SessionLocal() as db:
        user = get_user(db, email)
        if not user:
            return None
        db.expunge(user)
        return user


async def _client_to_upstream(websocket: WebSocket, upstream: Any, session_id: str, user_id: int) -> None:
    start_forwarded = False
    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                await upstream.close()
                return
            if "text" in msg and msg["text"] is not None:
                if not _session_accepts_stream(session_id, user_id):
                    await websocket.send_json({"type": "error", "message": "Interview session is closed."})
                    await upstream.close()
                    return
                try:
                    payload = json.loads(msg["text"])
                except ValueError:
                    payload = {}
                mtype = payload.get("type")
                if mtype == "control.start":
                    if start_forwarded:
                        await websocket.send_json({"type": "control.ack", "session_id": session_id, "duplicate": True})
                        continue
                    start_forwarded = True
                elif mtype in {"audio.chunk", "video.frame", "control.listen", "control.answer_done", "control.resume", "control.end"}:
                    pass
                elif mtype:
                    await websocket.send_json({"type": "error", "message": "Unsupported interview websocket action."})
                    continue
                await upstream.send(msg["text"])
            elif "bytes" in msg and msg["bytes"] is not None:
                if len(msg["bytes"]) > 8 * 1024 * 1024:
                    await websocket.send_json({"type": "error", "message": "Realtime payload is too large."})
                    continue
                if not _session_accepts_stream(session_id, user_id):
                    await upstream.close()
                    return
                await upstream.send(msg["bytes"])
    except WebSocketDisconnect:
        with contextlib.suppress(Exception):
            await upstream.close()
    except Exception as exc:
        if _is_normal_ws_close(exc):
            return
        raise


async def _upstream_to_client(websocket: WebSocket, upstream: Any, session_id: str, user_id: int) -> None:
    try:
        async for message in upstream:
            if isinstance(message, bytes):
                await websocket.send_bytes(message)
            else:
                _record_interview_event(session_id, user_id, message)
                await websocket.send_text(message)
    except WebSocketDisconnect:
        return
    except RuntimeError as exc:
        if "disconnect" in str(exc).lower() or "close" in str(exc).lower():
            return
        raise
    except Exception as exc:
        if _is_normal_ws_close(exc):
            return
        raise


def _is_normal_ws_close(exc: BaseException) -> bool:
    name = exc.__class__.__name__.lower()
    text = str(exc).lower()
    return (
        "connectionclosedok" in name
        or "connectionclosed" in name and ("1000" in text or "1001" in text)
        or "received 1000" in text
        or "sent 1000" in text
    )


def _session_accepts_stream(session_id: str, user_id: int) -> bool:
    with SessionLocal() as db:
        row = db.query(DBUser).filter(DBUser.id == user_id).first()
        if not row:
            return False
        try:
            session = get_owned_interview_session(db, user=row, session_id=session_id)
        except Exception:
            return False
        return session.status in ACTIVE_INTERVIEW_STATUSES


def _record_interview_event(session_id: str, user_id: int, message: str) -> None:
    try:
        event = json.loads(message)
    except ValueError:
        return
    if not isinstance(event, dict):
        return

    etype = str(event.get("type") or "")
    if etype not in {"interview.question", "interview.answer", "feature.transcript", "interview.complete", "error"}:
        return

    with SessionLocal() as db:
        user = db.query(DBUser).filter(DBUser.id == user_id).first()
        if not user:
            return
        try:
            row = get_owned_interview_session(db, user=user, session_id=session_id)
        except Exception:
            return

        existing = {}
        if row.result_json:
            try:
                existing = json.loads(row.result_json)
            except ValueError:
                existing = {}

        live = existing.get("live_transcript") if isinstance(existing.get("live_transcript"), list) else []
        if etype == "interview.question":
            text = str(event.get("text") or event.get("question") or "").strip()
            if text:
                live.append({
                    "speaker": "ai",
                    "text": text,
                    "turn_index": event.get("turn_index"),
                    "event_type": etype,
                    "final": True,
                })
        elif etype in {"interview.answer", "feature.transcript"}:
            text = str(event.get("answer") or event.get("transcript") or "").strip()
            if text:
                item = {
                    "speaker": "candidate",
                    "text": text,
                    "turn_index": event.get("turn_index"),
                    "event_type": etype,
                    "final": etype == "interview.answer",
                }
                if etype in {"feature.transcript", "interview.answer"}:
                    live = [
                        old for old in live
                        if not (
                            old.get("speaker") == "candidate"
                            and old.get("turn_index") == event.get("turn_index")
                            and old.get("event_type") == "feature.transcript"
                            and not old.get("final")
                        )
                    ]
                live.append(item)
        elif etype == "interview.complete":
            row.status = "awaiting_score"
            existing["turns"] = event.get("turns") or existing.get("turns") or []
        elif etype == "error":
            existing["last_error"] = event.get("message") or "Realtime interview error."

        if live:
            existing["live_transcript"] = live[-80:]
        row.result_json = json.dumps(existing)
        db.commit()
