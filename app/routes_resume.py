from __future__ import annotations

from pathlib import Path
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.api_errors import bad_request, not_found
from app.cv_extraction import clear_structured_cv_data, get_saved_structured_cv_data
from app.db.core import get_session
from app.db.models import User as DBUser
from app.resume_parsing import parse_resume_for_user, validate_pdf_file
from app.resumes import create_or_replace_resume, get_resume_by_user_id
from app.schemas_resume import (
    ResumeOut,
    ResumeEvaluationOut,
    ResumeParseResponse,
    ResumeTextOut,
    ResumeUploadResponse,
)
from app.security.dependencies import require_candidate_user
from app.security.settings import RESUME_AUTO_PARSE, RESUME_MAX_BYTES, RESUME_UPLOAD_DIR
from app.services.profile_from_cv import ensure_candidate_profile_from_cv

router = APIRouter(tags=["resume"])


def _resume_has_embedded_image(file_path: str) -> bool:
    try:
        reader = PdfReader(file_path)
        return any(getattr(page, "images", None) for page in reader.pages)
    except Exception:
        return False


def _score_status(points: int, max_points: int) -> str:
    if points >= max_points:
        return "passed"
    if points > 0:
        return "partial"
    return "missing"


def _resume_check(
    *,
    key: str,
    label: str,
    points: int,
    max_points: int,
    detail: str,
    recommendation: str,
) -> dict[str, object]:
    return {
        "key": key,
        "label": label,
        "passed": points >= max_points,
        "status": _score_status(points, max_points),
        "points": points,
        "max_points": max_points,
        "detail": detail,
        "recommendation": recommendation,
    }


@router.post("/resumes/upload", response_model=ResumeUploadResponse)
async def upload_resume(
    file: UploadFile = File(...),
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    body = await file.read()
    if not body:
        raise bad_request("Resume file is empty")
    if len(body) > RESUME_MAX_BYTES:
        raise bad_request("Resume file exceeds the size limit")

    try:
        validate_pdf_file(body, file.filename or "resume.pdf", file.content_type or "")
    except ValueError as exc:
        await file.close()
        raise bad_request(str(exc))

    upload_dir = Path(RESUME_UPLOAD_DIR).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    stored_filename = f"{uuid4()}.pdf"
    stored_path = upload_dir / stored_filename

    try:
        stored_path.write_bytes(body)
        resume = create_or_replace_resume(
            db,
            current_user.id,
            original_filename=file.filename or "resume.pdf",
            stored_filename=stored_filename,
            file_path=str(stored_path.resolve()),
            file_size=len(body),
            mime_type=file.content_type or "application/pdf",
        )
        clear_structured_cv_data(db, current_user.id)
        if RESUME_AUTO_PARSE:
            try:
                resume = parse_resume_for_user(db, current_user.id)
                ensure_candidate_profile_from_cv(db, user_id=current_user.id)
            except ValueError:
                resume = get_resume_by_user_id(db, current_user.id) or resume
    except Exception:
        if stored_path.exists():
            stored_path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    return resume


@router.get("/resumes/me", response_model=ResumeOut)
def read_my_resume(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    resume = get_resume_by_user_id(db, current_user.id)
    if not resume:
        raise not_found("Resume")
    return resume


@router.delete("/resumes/me", status_code=204)
def delete_my_resume(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    resume = get_resume_by_user_id(db, current_user.id)
    if not resume:
        raise not_found("Resume")

    resume_path = Path(resume.file_path)
    db.delete(resume)
    db.commit()
    clear_structured_cv_data(db, current_user.id)
    try:
        if resume_path.exists() and resume_path.is_file():
            resume_path.unlink()
    except OSError:
        pass


@router.get("/resumes/me/file", include_in_schema=False)
def read_my_resume_file(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    resume = get_resume_by_user_id(db, current_user.id)
    if not resume:
        raise not_found("Resume")
    path = Path(resume.file_path)
    if not path.exists() or not path.is_file():
        raise not_found("Resume file")
    return FileResponse(
        path=str(path),
        media_type=resume.mime_type or "application/pdf",
        filename=resume.original_filename,
    )


@router.get("/resumes/me/evaluation", response_model=ResumeEvaluationOut)
def evaluate_my_resume(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    resume = get_resume_by_user_id(db, current_user.id)
    if not resume:
        raise not_found("Resume")
    cv = get_saved_structured_cv_data(db, current_user.id)
    text = resume.parsed_text or ""
    lowered_text = text.lower()
    has_profile_image = _resume_has_embedded_image(resume.file_path)
    has_email = "@" in text
    has_phone = bool(re.search(r"(?:\+?\d[\s().-]*){8,}", text))
    has_links = bool("linkedin" in lowered_text or "github" in lowered_text or "portfolio" in lowered_text)
    has_summary = bool(
        "summary" in lowered_text
        or "profile" in lowered_text
        or "objective" in lowered_text
        or len(text) > 450
    )
    has_metrics = bool(re.search(r"\b\d+%|\b\d+\s*(?:k|m|users|clients|projects|teams|apps|apis)\b", lowered_text))
    has_action_language = any(
        word in lowered_text
        for word in ("built", "created", "improved", "optimized", "led", "managed", "developed", "designed")
    )
    skills_count = len(cv["skills"])
    experience_count = len(cv["experiences"])
    education_count = len(cv["educations"])

    parsing_points = 8 if resume.parsing_status == "parsed" else 0
    contact_points = (7 if has_email else 0) + (5 if has_phone else 0)
    links_points = 6 if has_links else 0
    image_points = 4 if has_profile_image else 0
    summary_points = 10 if has_summary else 0
    skills_points = 14 if skills_count >= 12 else 10 if skills_count >= 6 else 6 if skills_count > 0 else 0
    experience_points = 18 if experience_count >= 3 else 13 if experience_count == 2 else 8 if experience_count == 1 else 0
    education_points = 10 if education_count >= 1 else 0
    impact_points = (4 if has_metrics else 0) + (4 if has_action_language else 0)
    readability_points = 8 if len(text) >= 1200 else 6 if len(text) >= 600 else 3 if len(text) >= 250 else 0

    checks = [
        _resume_check(
            key="parsing",
            label="Text extraction",
            points=parsing_points,
            max_points=8,
            detail="Readable resume text was extracted." if parsing_points else "Resume text is not fully parsed yet.",
            recommendation="Run analysis again if the PDF contains selectable text.",
        ),
        _resume_check(
            key="profile_image",
            label="Profile image",
            points=image_points,
            max_points=4,
            detail="An embedded portrait or image was detected." if has_profile_image else "No embedded portrait image detected.",
            recommendation="A portrait is optional for ATS, but if your target market expects one, add a clean professional image.",
        ),
        _resume_check(
            key="contact",
            label="Contact details",
            points=contact_points,
            max_points=12,
            detail=f"{'Email found' if has_email else 'Email missing'}; {'phone found' if has_phone else 'phone missing'}.",
            recommendation="Add a professional email and phone number near the top of the resume.",
        ),
        _resume_check(
            key="professional_links",
            label="Professional links",
            points=links_points,
            max_points=6,
            detail="LinkedIn, GitHub, or portfolio link found." if has_links else "No LinkedIn, GitHub, or portfolio link found.",
            recommendation="Add links that prove your work: LinkedIn, GitHub, portfolio, or deployed projects.",
        ),
        _resume_check(
            key="summary",
            label="Career summary",
            points=summary_points,
            max_points=10,
            detail="A profile or summary signal is present." if has_summary else "No clear career summary detected.",
            recommendation="Add a 2-3 line summary with target role, domain, strengths, and seniority.",
        ),
        _resume_check(
            key="skills",
            label="Skills data",
            points=skills_points,
            max_points=14,
            detail=f"{skills_count} structured skills detected.",
            recommendation="Group skills by category and keep the most relevant technologies visible.",
        ),
        _resume_check(
            key="experience",
            label="Experience data",
            points=experience_points,
            max_points=18,
            detail=f"{experience_count} experience entries detected.",
            recommendation="Add recent roles with scope, responsibilities, stack, and measurable results.",
        ),
        _resume_check(
            key="education",
            label="Education data",
            points=education_points,
            max_points=10,
            detail=f"{education_count} education entries detected.",
            recommendation="Add degrees, certifications, bootcamps, or relevant training.",
        ),
        _resume_check(
            key="impact",
            label="Impact evidence",
            points=impact_points,
            max_points=8,
            detail=(
                "Metrics and action language detected."
                if impact_points == 8
                else "Some impact signals detected." if impact_points else "No measurable impact evidence detected."
            ),
            recommendation="Use numbers, outcomes, and action verbs to show business or technical impact.",
        ),
        _resume_check(
            key="readability",
            label="Readable depth",
            points=readability_points,
            max_points=8,
            detail=f"{len(text)} parsed characters available for analysis.",
            recommendation="Keep the resume detailed enough for matching, usually one to two focused pages.",
        ),
    ]
    present = [check["label"] for check in checks if check["status"] == "passed"]
    missing = [check["label"] for check in checks if check["status"] == "missing"]
    raw_score = round(sum(int(check["points"]) for check in checks) / sum(int(check["max_points"]) for check in checks) * 100)
    score = min(raw_score, 90)
    if not has_profile_image:
        score = min(score, 86)
    if not has_links:
        score = min(score, 84)
    if not has_email or not has_phone:
        score = min(score, 82)
    if resume.parsing_status != "parsed":
        score = min(score, 35)

    return ResumeEvaluationOut(
        score=score,
        present_sections=present,
        missing_sections=missing,
        checks=checks,
        structure_status="strong" if score >= 78 else "partial" if score >= 50 else "needs_work",
        recommendation=(
            "The resume is strong, but still has improvement room before it should be considered excellent."
            if score >= 78
            else "Improve the low-scoring sections so matching can use richer and more trustworthy candidate data."
        ),
    )


@router.post("/resumes/parse/me", response_model=ResumeParseResponse)
def parse_my_resume(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    resume = get_resume_by_user_id(db, current_user.id)
    if not resume:
        raise not_found("Resume")

    try:
        parsed_resume = parse_resume_for_user(db, current_user.id)
    except ValueError as exc:
        raise bad_request(str(exc))

    ensure_candidate_profile_from_cv(db, user_id=current_user.id)

    return ResumeParseResponse(
        ok=True,
        parsing_status=parsed_resume.parsing_status,
        extracted_text_length=len(parsed_resume.parsed_text or ""),
    )


@router.get("/resumes/me/text", response_model=ResumeTextOut)
def read_my_resume_text(
    current_user: DBUser = Depends(require_candidate_user),
    db: Session = Depends(get_session),
):
    resume = get_resume_by_user_id(db, current_user.id)
    if not resume:
        raise not_found("Resume")

    return ResumeTextOut(
        user_id=current_user.id,
        parsing_status=resume.parsing_status,
        parsed_text=resume.parsed_text,
    )
