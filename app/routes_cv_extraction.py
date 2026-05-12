import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.cv_extraction import (
    extract_structured_cv_data,
    get_parsed_resume_or_raise,
    get_saved_structured_cv_data,
    save_structured_cv_data,
)
from app.db.core import get_session
from app.schemas_cv_extraction import CVExtractionResultOut
from app.security.auth import User, get_current_user
from app.users import get_user

router = APIRouter(tags=["cv-extraction"])
logger = logging.getLogger(__name__)


def _get_db_user_or_401(db: Session, auth_user: User):
    user = get_user(db, auth_user.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists",
        )
    return user


@router.post("/cv-extraction/me", response_model=CVExtractionResultOut)
def extract_my_cv(
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    logger.debug("cv_extraction route=extract email=%s user_id=%s", auth_user.email, user.id)
    try:
        resume = get_parsed_resume_or_raise(db, user.id)
    except ValueError as exc:
        detail = str(exc)
        status_code = 404 if detail == "Resume not found" else 400
        raise HTTPException(status_code=status_code, detail=detail)

    logger.debug(
        "cv_extraction route=extract resume_user_id=%s parsed_text_length=%s",
        resume.user_id,
        len(resume.parsed_text or ""),
    )
    data = extract_structured_cv_data(resume.parsed_text or "")
    logger.debug("cv_extraction route=extract raw_data=%s", data)
    saved = save_structured_cv_data(db, user.id, data)
    logger.debug("cv_extraction route=extract saved_data=%s", saved)
    return CVExtractionResultOut(**saved)


@router.get("/cv-extraction/me", response_model=CVExtractionResultOut)
def get_my_cv_extraction(
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    logger.debug("cv_extraction route=get email=%s user_id=%s", auth_user.email, user.id)
    data = get_saved_structured_cv_data(db, user.id)
    logger.debug("cv_extraction route=get returned_data=%s", data)
    return CVExtractionResultOut(**data)


@router.post("/cv-extraction/me/rebuild", response_model=CVExtractionResultOut)
def rebuild_my_cv_extraction(
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    logger.debug("cv_extraction route=rebuild email=%s user_id=%s", auth_user.email, user.id)
    try:
        resume = get_parsed_resume_or_raise(db, user.id)
    except ValueError as exc:
        detail = str(exc)
        status_code = 404 if detail == "Resume not found" else 400
        raise HTTPException(status_code=status_code, detail=detail)

    logger.debug(
        "cv_extraction route=rebuild resume_user_id=%s parsed_text_length=%s",
        resume.user_id,
        len(resume.parsed_text or ""),
    )
    data = extract_structured_cv_data(resume.parsed_text or "")
    logger.debug("cv_extraction route=rebuild raw_data=%s", data)
    saved = save_structured_cv_data(db, user.id, data)
    logger.debug("cv_extraction route=rebuild saved_data=%s", saved)
    return CVExtractionResultOut(**saved)
