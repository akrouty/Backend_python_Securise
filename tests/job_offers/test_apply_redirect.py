from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_apply_redirect_uses_external_source_url_only():
    admin_email = unique_email("admin-apply")
    candidate_email = unique_email("candidate-apply")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200
    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)

    response = client.post(
        "/job-offers/import",
        json={
            "offers": [
                {
                    "external_id": "apply-source-url",
                    "title": "Backend Developer",
                    "source_url": "https://jobs.example.com/backend-developer",
                }
            ]
        },
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 200
    offer_id = next(
        offer["id"]
        for offer in client.get("/job-offers").json()
        if offer["external_id"] == "apply-source-url"
    )

    redirect = client.get(
        f"/job-offers/{offer_id}/apply",
        headers=auth_headers(candidate_token),
        follow_redirects=False,
    )

    assert redirect.status_code == 307
    assert redirect.headers["location"] == "https://jobs.example.com/backend-developer"
