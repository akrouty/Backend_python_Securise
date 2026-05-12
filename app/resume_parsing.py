from __future__ import annotations

from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy.orm import Session

from app.resumes import get_resume_by_user_id, save_resume_parsing_result

PDF_MIME_TYPES = {"application/pdf"}


def validate_pdf_file(file_bytes: bytes, filename: str, mime_type: str) -> None:
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files are allowed")
    if mime_type not in PDF_MIME_TYPES:
        raise ValueError("Invalid MIME type for resume upload")
    if not file_bytes.startswith(b"%PDF-"):
        raise ValueError("Uploaded file is missing a valid PDF header")

    try:
        reader = PdfReader(BytesIO(file_bytes))
        _ = len(reader.pages)
    except (PdfReadError, Exception) as exc:
        raise ValueError("Uploaded file is not a valid readable PDF") from exc


def extract_text_from_pdf(file_path: str) -> str:
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise ValueError("Stored resume file was not found")

    try:
        reader = PdfReader(str(path))
        page_texts = []
        for page in reader.pages:
            page_texts.append(page.extract_text() or "")
    except (PdfReadError, Exception) as exc:
        raise ValueError("Could not extract text from the stored PDF") from exc

    return "\n".join(page_texts).strip()


def parse_resume_for_user(db: Session, user_id: int):
    resume = get_resume_by_user_id(db, user_id)
    if not resume:
        raise ValueError("Resume not found")

    try:
        extracted_text = extract_text_from_pdf(resume.file_path)
        resume = save_resume_parsing_result(
            db,
            resume,
            parsed_text=extracted_text,
            parsing_status="parsed",
        )
        return resume
    except ValueError as exc:
        save_resume_parsing_result(
            db,
            resume,
            parsed_text=None,
            parsing_status="failed",
        )
        raise exc
