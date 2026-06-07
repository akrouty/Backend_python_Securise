import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api_errors import bad_request, not_found
from app.cv_extraction import (
    get_parsed_resume_or_raise,
    get_saved_structured_cv_data,
    save_structured_cv_data,
)
from app.db.core import get_session
from app.db.models import User as DBUser
from app.integrations.cv_analyser import CvAnalyserUnavailable, analyse_cv_text
from app.schemas_cv_extraction import CVExtractionResultOut
from app.security.dependencies import require_candidate_user
from app.services.profile_from_cv import ensure_candidate_profile_from_cv

router = APIRouter(tags=["cv-extraction"])
logger = logging.getLogger(__name__)


def _resume_error(exc: ValueError):
    detail = str(exc)
    if detail == "Resume not found":
        raise not_found("Resume")
    raise bad_request(detail)


@router.post("/cv-extraction/me", response_model=CVExtractionResultOut)
def extract_my_cv(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    logger.debug("cv_extraction route=extract user_id=%s", current_user.id)
    try:
        resume = get_parsed_resume_or_raise(db, current_user.id)
    except ValueError as exc:
        _resume_error(exc)

    logger.debug(
        "cv_extraction route=extract resume_user_id=%s parsed_text_length=%s",
        resume.user_id,
        len(resume.parsed_text or ""),
    )
    try:
        data, source = analyse_cv_text(resume.parsed_text or "")
    except CvAnalyserUnavailable as exc:
        raise bad_request(str(exc))
    logger.debug("cv_extraction route=extract source=%s", source)
    logger.debug("cv_extraction route=extract raw_data=%s", data)
    saved = save_structured_cv_data(db, current_user.id, data)
    logger.debug("cv_extraction route=extract saved_data=%s", saved)
    
    ensure_candidate_profile_from_cv(db, user_id=current_user.id)
    
    return CVExtractionResultOut(**saved)


@router.get("/cv-extraction/me", response_model=CVExtractionResultOut)
def get_my_cv_extraction(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    logger.debug("cv_extraction route=get user_id=%s", current_user.id)
    data = get_saved_structured_cv_data(db, current_user.id)
    logger.debug("cv_extraction route=get returned_data=%s", data)
    return CVExtractionResultOut(**data)


@router.post("/cv-extraction/me/rebuild", response_model=CVExtractionResultOut)
def rebuild_my_cv_extraction(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    logger.debug("cv_extraction route=rebuild user_id=%s", current_user.id)
    try:
        resume = get_parsed_resume_or_raise(db, current_user.id)
    except ValueError as exc:
        _resume_error(exc)

    logger.debug(
        "cv_extraction route=rebuild resume_user_id=%s parsed_text_length=%s",
        resume.user_id,
        len(resume.parsed_text or ""),
    )
    try:
        data, source = analyse_cv_text(resume.parsed_text or "")
    except CvAnalyserUnavailable as exc:
        raise bad_request(str(exc))
    logger.debug("cv_extraction route=rebuild source=%s", source)
    logger.debug("cv_extraction route=rebuild raw_data=%s", data)
    saved = save_structured_cv_data(db, current_user.id, data)
    logger.debug("cv_extraction route=rebuild saved_data=%s", saved)
    
    ensure_candidate_profile_from_cv(db, user_id=current_user.id)
    
    return CVExtractionResultOut(**saved)
