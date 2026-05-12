from __future__ import annotations

from pathlib import Path
from typing import Protocol

from sqlalchemy.orm import Session

from app.db.models import Resume


class _HasFilePath(Protocol):
    file_path: str


def get_resume_by_user_id(db: Session, user_id: int) -> Resume | None:
    return db.query(Resume).filter(Resume.user_id == user_id).first()


def delete_existing_resume_file_if_needed(resume: _HasFilePath | None) -> None:
    if not resume or not resume.file_path:
        return

    path = Path(resume.file_path)
    try:
        if path.exists() and path.is_file():
            path.unlink()
    except OSError:
        pass


def create_or_replace_resume(
    db: Session,
    user_id: int,
    *,
    original_filename: str,
    stored_filename: str,
    file_path: str,
    file_size: int,
    mime_type: str,
) -> Resume:
    resume = get_resume_by_user_id(db, user_id)

    if resume:
        old_file_path = resume.file_path
        resume.original_filename = original_filename
        resume.stored_filename = stored_filename
        resume.file_path = file_path
        resume.file_size = file_size
        resume.mime_type = mime_type
        resume.parsed_text = None
        resume.parsing_status = "pending"

        db.add(resume)
        db.commit()
        db.refresh(resume)

        if old_file_path != file_path:
            class _StoredResumeFile:
                def __init__(self, path: str):
                    self.file_path = path

            delete_existing_resume_file_if_needed(_StoredResumeFile(old_file_path))
        return resume

    resume = Resume(
        user_id=user_id,
        original_filename=original_filename,
        stored_filename=stored_filename,
        file_path=file_path,
        file_size=file_size,
        mime_type=mime_type,
        parsed_text=None,
        parsing_status="pending",
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)
    return resume


def save_resume_parsing_result(
    db: Session,
    resume: Resume,
    *,
    parsed_text: str | None,
    parsing_status: str,
) -> Resume:
    resume.parsed_text = parsed_text
    resume.parsing_status = parsing_status
    db.add(resume)
    db.commit()
    db.refresh(resume)
    return resume
