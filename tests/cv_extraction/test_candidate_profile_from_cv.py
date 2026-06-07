from fastapi.testclient import TestClient

from app.cv_extraction import save_structured_cv_data
from app.db.core import SessionLocal
from app.main import app
from app.resumes import create_or_replace_resume, save_resume_parsing_result
from app.users import get_user
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_candidate_profile_is_generated_from_saved_cv_data():
    email = unique_email("profile-cv")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)

    with SessionLocal() as db:
        user = get_user(db, email)
        assert user is not None

        resume = create_or_replace_resume(
            db,
            user.id,
            original_filename="resume.pdf",
            stored_filename=f"{user.id}-resume.pdf",
            file_path=f"/tmp/{user.id}-resume.pdf",
            file_size=1024,
            mime_type="application/pdf",
        )
        save_resume_parsing_result(
            db,
            resume,
            parsed_text="Senior React FastAPI engineer https://github.com/test-user",
            parsing_status="parsed",
        )
        save_structured_cv_data(
            db,
            user.id,
            {
                "skills": ["React", "FastAPI", "Docker"],
                "experiences": [
                    {
                        "job_title": "Full Stack Developer",
                        "company_name": "HireNest",
                        "description": "Built React dashboards and FastAPI services.",
                    }
                ],
                "educations": [{"degree": "Software Engineering", "institution": "EPI"}],
            },
        )

    response = client.get("/profile/me", headers=auth_headers(token))

    assert response.status_code == 200
    body = response.json()
    assert body["professional_title"] == "Full Stack Developer"
    assert body["target_job_title"] == "Full Stack Developer"
    assert body["target_domain"] == "Software Engineering"
    assert body["experience_level"] == "senior"
    assert body["github_url"] == "https://github.com/test-user"
    assert "React" in body["summary"]
