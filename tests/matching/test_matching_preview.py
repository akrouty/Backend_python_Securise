from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_matching_preview_reports_missing_candidate_data():
    admin_email = unique_email("admin-match")
    candidate_email = unique_email("candidate-match")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)

    import_response = client.post(
        "/job-offers/import",
        json={"offers": [{"external_id": "match-missing", "title": "Python Developer", "skills": ["Python"]}]},
        headers=auth_headers(admin_token),
    )
    assert import_response.status_code == 200

    offers = client.get("/job-offers").json()
    offer_id = next(offer["id"] for offer in offers if offer["external_id"] == "match-missing")

    response = client.get(f"/matching/preview/{offer_id}", headers=auth_headers(candidate_token))

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert "candidate_profile" in body["missing"]
    assert "resume" in body["missing"]
    assert "structured_cv" in body["missing"]
