from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_me_returns_backend_first_and_last_name():
    email = unique_email("identity")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)

    response = client.get("/me", headers=auth_headers(token))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == email
    assert body["first_name"] == "Test"
    assert body["last_name"] == "User"
    assert body["full_name"] == "Test User"
    assert body["username"] == email.split("@", 1)[0]
