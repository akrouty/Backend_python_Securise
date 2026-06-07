from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.cv_extraction import save_structured_cv_data
from app.db.models import Resume


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid4().hex[:10]}@example.com"


def signup(client: TestClient, email: str, password: str = "Strong#123", role: str = "candidate"):
    return client.post(
        "/signup",
        json={
            "first_name": "Test",
            "last_name": "User",
            "email": email,
            "password": password,
            "role": role,
        },
    )


def login_token(client: TestClient, email: str, password: str = "Strong#123") -> str:
    response = client.post("/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def mark_candidate_cv_ready(
    db: Session,
    user_id: int,
    *,
    skills: list[str] | None = None,
    parsed_text: str | None = None,
) -> None:
    skill_names = skills or ["Python", "FastAPI", "SQL"]
    resume = db.query(Resume).filter(Resume.user_id == user_id).first()
    if not resume:
        resume = Resume(
            user_id=user_id,
            original_filename="test-cv.pdf",
            stored_filename=f"test-cv-{uuid4().hex}.pdf",
            file_path=f"storage/resumes/test-cv-{uuid4().hex}.pdf",
            file_size=128,
            mime_type="application/pdf",
            parsing_status="parsed",
            parsed_text=parsed_text or " ".join(skill_names),
        )
        db.add(resume)
    else:
        resume.parsing_status = "parsed"
        resume.parsed_text = parsed_text or resume.parsed_text or " ".join(skill_names)

    save_structured_cv_data(
        db,
        user_id,
        {
            "skills": skill_names,
            "experiences": [
                {
                    "job_title": "Backend Developer",
                    "company_name": "Example Co",
                    "description": "Built API services with Python.",
                }
            ],
            "educations": [
                {
                    "degree": "Degree in Software Engineering",
                    "institution": "Example Institute",
                }
            ],
        },
    )
