from fastapi.testclient import TestClient

from app.cv_extraction import save_structured_cv_data
from app.db.core import SessionLocal
from app.main import app
from app.resumes import create_or_replace_resume, save_resume_parsing_result
from app.users import get_user
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_resume_evaluation_and_delete_clear_candidate_data(tmp_path):
    email = unique_email("resume-life")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)

    file_path = tmp_path / "resume.pdf"
    file_path.write_bytes(b"%PDF-1.4\n")
    with SessionLocal() as db:
        user = get_user(db, email)
        assert user is not None
        resume = create_or_replace_resume(
            db,
            user.id,
            original_filename="resume.pdf",
            stored_filename="resume-life.pdf",
            file_path=str(file_path),
            file_size=16,
            mime_type="application/pdf",
        )
        save_resume_parsing_result(
            db,
            resume,
            parsed_text="Profile test@example.com Skills Python Experience Backend Developer Education EPI",
            parsing_status="parsed",
        )
        save_structured_cv_data(
            db,
            user.id,
            {
                "skills": ["Python"],
                "experiences": [{"job_title": "Backend Developer"}],
                "educations": [{"degree": "Engineering", "institution": "EPI"}],
            },
        )

    evaluation = client.get("/resumes/me/evaluation", headers=auth_headers(token))
    assert evaluation.status_code == 200
    payload = evaluation.json()
    assert 35 <= payload["score"] <= 90
    assert payload["score"] < 80
    assert payload["checks"]
    assert any(check["key"] == "profile_image" and not check["passed"] for check in payload["checks"])

    deleted = client.delete("/resumes/me", headers=auth_headers(token))
    assert deleted.status_code == 204
    assert client.get("/resumes/me", headers=auth_headers(token)).status_code == 404
    extraction = client.get("/cv-extraction/me", headers=auth_headers(token)).json()
    assert extraction["skills"] == []
    assert extraction["experiences"] == []
    assert extraction["educations"] == []
