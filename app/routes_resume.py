from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.db.core import get_session
from app.resume_parsing import parse_resume_for_user, validate_pdf_file
from app.resumes import create_or_replace_resume, get_resume_by_user_id
from app.schemas_resume import (
    ResumeOut,
    ResumeParseResponse,
    ResumeTextOut,
    ResumeUploadResponse,
)
from app.security.auth import User, get_current_user
from app.security.settings import RESUME_AUTO_PARSE, RESUME_MAX_BYTES, RESUME_UPLOAD_DIR
from app.users import get_user

router = APIRouter(tags=["resume"])


def _get_db_user_or_401(db: Session, auth_user: User):
    user = get_user(db, auth_user.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists",
        )
    return user


@router.post("/resumes/upload", response_model=ResumeUploadResponse)
async def upload_resume(
    file: UploadFile = File(...),
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)

    body = await file.read()
    if not body:
        raise HTTPException(status_code=400, detail="Resume file is empty")
    if len(body) > RESUME_MAX_BYTES:
        raise HTTPException(status_code=400, detail="Resume file exceeds the size limit")

    try:
        validate_pdf_file(body, file.filename or "resume.pdf", file.content_type or "")
    except ValueError as exc:
        await file.close()
        raise HTTPException(status_code=400, detail=str(exc))

    upload_dir = Path(RESUME_UPLOAD_DIR).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    stored_filename = f"{uuid4()}.pdf"
    stored_path = upload_dir / stored_filename

    try:
        stored_path.write_bytes(body)
        resume = create_or_replace_resume(
            db,
            user.id,
            original_filename=file.filename or "resume.pdf",
            stored_filename=stored_filename,
            file_path=str(stored_path.resolve()),
            file_size=len(body),
            mime_type=file.content_type or "application/pdf",
        )
        if RESUME_AUTO_PARSE:
            try:
                resume = parse_resume_for_user(db, user.id)
            except ValueError:
                resume = get_resume_by_user_id(db, user.id) or resume
    except Exception:
        if stored_path.exists():
            stored_path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    return resume


@router.get("/resumes/me", response_model=ResumeOut)
def read_my_resume(
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    resume = get_resume_by_user_id(db, user.id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    return resume


@router.post("/resumes/parse/me", response_model=ResumeParseResponse)
def parse_my_resume(
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    resume = get_resume_by_user_id(db, user.id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    try:
        parsed_resume = parse_resume_for_user(db, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return ResumeParseResponse(
        ok=True,
        parsing_status=parsed_resume.parsing_status,
        extracted_text_length=len(parsed_resume.parsed_text or ""),
    )


@router.get("/resumes/me/text", response_model=ResumeTextOut)
def read_my_resume_text(
    auth_user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    user = _get_db_user_or_401(db, auth_user)
    resume = get_resume_by_user_id(db, user.id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    return ResumeTextOut(
        user_id=user.id,
        parsing_status=resume.parsing_status,
        parsed_text=resume.parsed_text,
    )
