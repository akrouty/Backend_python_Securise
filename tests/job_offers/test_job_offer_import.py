from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_invalid_job_offer_import_json_returns_422():
    admin_email = unique_email("admin-import")
    assert signup(client, admin_email, role="admin").status_code == 200
    admin_token = login_token(client, admin_email)

    response = client.post(
        "/job-offers/import",
        json={"offers": [{"company_name": "No Title Inc"}]},
        headers=auth_headers(admin_token),
    )

    assert response.status_code == 422
