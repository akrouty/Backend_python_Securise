from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient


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
