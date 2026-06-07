from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def test_candidate_can_save_and_list_favorite_jobs():
    admin_email = unique_email("admin-favorite")
    candidate_email = unique_email("candidate-favorite")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200
    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)

    response = client.post(
        "/job-offers/import",
        json={"offers": [{"external_id": "fav-1", "title": "Data Engineer"}]},
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 200
    offer_id = next(offer["id"] for offer in client.get("/job-offers").json() if offer["external_id"] == "fav-1")

    saved = client.post(f"/job-offers/{offer_id}/favorite", headers=auth_headers(candidate_token))
    assert saved.status_code == 200
    assert saved.json()["is_favorite"] is True

    favorites = client.get("/job-offers/favorites", headers=auth_headers(candidate_token))
    assert favorites.status_code == 200
    assert [offer["id"] for offer in favorites.json()] == [offer_id]

    removed = client.delete(f"/job-offers/{offer_id}/favorite", headers=auth_headers(candidate_token))
    assert removed.status_code == 204
    assert client.get("/job-offers/favorites", headers=auth_headers(candidate_token)).json() == []
