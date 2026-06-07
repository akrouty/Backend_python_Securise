from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api_errors import bad_request
from app.db.core import get_session
from app.db.models import User as DBUser
from app.integrations.ai_interview_client import (
    AiInterviewModuleError,
    AiInterviewModuleUnavailable,
    get_ai_interview_client,
)
from app.schemas_ai_interview import QcmGenerateIn, QcmSessionOut, QcmSubmitIn, QcmSubmitOut
from app.security.dependencies import require_extracted_candidate_context
from app.services.qcm_integration_service import (
    generate_qcm_session,
    get_owned_qcm_session,
    list_qcm_sessions,
    refresh_qcm_session,
    serialize_qcm_session,
    submit_qcm_session,
)

router = APIRouter(tags=["qcm"])


@router.get("/qcm", response_model=list[QcmSessionOut])
def list_my_qcm_sessions(
    limit: int = Query(default=20, ge=1, le=50),
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    return list_qcm_sessions(db, user=current_user, limit=limit)


@router.post("/qcm/generate", response_model=QcmSessionOut)
async def generate_my_qcm(
    body: QcmGenerateIn,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    try:
        return await generate_qcm_session(
            db,
            user=current_user,
            job_title=body.job_title,
            client=get_ai_interview_client(),
        )
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.get("/qcm/{session_id}", response_model=QcmSessionOut)
async def get_my_qcm(
    session_id: str,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    try:
        return await refresh_qcm_session(
            db,
            user=current_user,
            session_id=session_id,
            client=get_ai_interview_client(),
        )
    except AiInterviewModuleUnavailable:
        return serialize_qcm_session(get_owned_qcm_session(db, user=current_user, session_id=session_id))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))


@router.post("/qcm/{session_id}/submit", response_model=QcmSubmitOut)
async def submit_my_qcm(
    session_id: str,
    body: QcmSubmitIn,
    current_user: DBUser = Depends(require_extracted_candidate_context),
    db: Session = Depends(get_session),
):
    try:
        result = await submit_qcm_session(
            db,
            user=current_user,
            session_id=session_id,
            answers=[answer.model_dump() for answer in body.answers],
            client=get_ai_interview_client(),
        )
        return QcmSubmitOut(**result)
    except AiInterviewModuleUnavailable as exc:
        raise bad_request(str(exc))
    except AiInterviewModuleError as exc:
        raise bad_request(str(exc))
