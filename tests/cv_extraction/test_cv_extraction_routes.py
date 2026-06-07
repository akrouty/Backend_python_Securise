from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_cv_extraction_missing_resume_returns_404():
    email = unique_email("cv")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)

    response = client.post("/cv-extraction/me", headers=auth_headers(token))

    assert response.status_code == 404
    assert response.json()["detail"] == "Resume not found"
