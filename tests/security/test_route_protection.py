from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_admin_only_job_import_and_stats():
    admin_email = unique_email("admin")
    candidate_email = unique_email("candidate")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)

    assert client.get("/admin/stats", headers=auth_headers(admin_token)).status_code == 200
    assert client.get("/admin/stats", headers=auth_headers(candidate_token)).status_code == 403

    payload = {"offers": [{"title": "Backend Developer", "skills": ["Python"]}]}
    assert client.post("/job-offers/import", json=payload, headers=auth_headers(candidate_token)).status_code == 403
    assert client.post("/job-offers/import", json=payload, headers=auth_headers(admin_token)).status_code == 200
    assert client.post("/job-offers/refresh", headers=auth_headers(candidate_token)).status_code == 403


def test_candidate_only_profile_routes_reject_admin():
    admin_email = unique_email("admin-profile")
    assert signup(client, admin_email, role="admin").status_code == 200
    admin_token = login_token(client, admin_email)

    response = client.get("/profile/me", headers=auth_headers(admin_token))

    assert response.status_code == 403
    assert response.json()["detail"] == "Candidate role required"
