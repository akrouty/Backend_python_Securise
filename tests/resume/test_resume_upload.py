from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_invalid_resume_upload_rejects_non_pdf():
    email = unique_email("resume")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)

    response = client.post(
        "/resumes/upload",
        files={"file": ("resume.txt", b"not a pdf", "text/plain")},
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Only PDF files are allowed"
