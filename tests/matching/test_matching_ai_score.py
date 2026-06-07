from fastapi.testclient import TestClient

from app.cv_extraction import save_structured_cv_data
from app.db.core import SessionLocal
from app.main import app
from app.users import get_user
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def _create_job_offer(admin_token: str, *, external_id: str = "ai-score-job") -> int:
    response = client.post(
        "/job-offers/import",
        json={
            "offers": [
                {
                    "external_id": external_id,
                    "title": "Backend Python Developer",
                    "normalized_title": "Backend Developer",
                    "normalized_domain": "Software Engineering",
                    "experience_level": "Junior",
                    "description": "Build FastAPI services with PostgreSQL and REST APIs.",
                    "skills": ["Python", "FastAPI", "PostgreSQL"],
                }
            ]
        },
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 200

    offers = client.get("/job-offers").json()
    return next(offer["id"] for offer in offers if offer["external_id"] == external_id)


def _candidate_user_id(email: str) -> int:
    with SessionLocal() as db:
        user = get_user(db, email)
        assert user is not None
        return user.id


def _save_candidate_cv(user_id: int) -> None:
    with SessionLocal() as db:
        save_structured_cv_data(
            db,
            user_id,
            {
                "skills": ["Python", "FastAPI"],
                "experiences": [
                    {
                        "job_title": "Python Developer",
                        "company_name": "Example Co",
                        "start_date_text": "2024",
                        "end_date_text": "Present",
                        "description": "Built REST APIs with Python and SQL databases.",
                    }
                ],
                "educations": [
                    {
                        "degree": "Bachelor in Computer Science",
                        "institution": "Example University",
                        "start_date_text": "2020",
                        "end_date_text": "2023",
                        "description": "Software engineering fundamentals.",
                    }
                ],
            },
        )


def test_ai_score_requires_authentication():
    response = client.post("/matching/ai-score/1")

    assert response.status_code in {401, 403}


def test_ai_score_returns_not_found_for_unknown_job_offer():
    candidate_email = unique_email("candidate-ai-not-found")
    assert signup(client, candidate_email).status_code == 200
    candidate_token = login_token(client, candidate_email)

    response = client.post("/matching/ai-score/999999", headers=auth_headers(candidate_token))

    assert response.status_code == 404


def test_ai_score_reports_missing_candidate_structured_data():
    admin_email = unique_email("admin-ai-missing")
    candidate_email = unique_email("candidate-ai-missing")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)
    offer_id = _create_job_offer(admin_token, external_id="ai-score-missing")

    client.post(
        "/profile/me",
        json={
            "professional_title": "Python Developer",
            "target_domain": "Software Engineering",
            "target_job_title": "Backend Developer",
            "experience_level": "Junior",
            "summary": "Backend developer focused on APIs.",
        },
        headers=auth_headers(candidate_token),
    )

    response = client.post(f"/matching/ai-score/{offer_id}", headers=auth_headers(candidate_token))

    assert response.status_code == 400
    assert "structured_cv" in response.json()["detail"]


def test_ai_score_returns_clean_not_ready_status_when_model_dependency_is_missing(monkeypatch):
    def _raise_missing_dependency(_model_name: str):
        raise ModuleNotFoundError("No module named 'sentence_transformers'")

    monkeypatch.setattr("app.integrations.job_matching_ai._load_sentence_transformer", _raise_missing_dependency)

    admin_email = unique_email("admin-ai-ready")
    candidate_email = unique_email("candidate-ai-ready")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)
    candidate_user_id = _candidate_user_id(candidate_email)
    offer_id = _create_job_offer(admin_token, external_id="ai-score-ready")

    profile_response = client.post(
        "/profile/me",
        json={
            "professional_title": "Python Developer",
            "target_domain": "Software Engineering",
            "target_job_title": "Backend Developer",
            "experience_level": "Junior",
            "summary": "Backend developer focused on APIs.",
        },
        headers=auth_headers(candidate_token),
    )
    assert profile_response.status_code == 201
    _save_candidate_cv(candidate_user_id)

    response = client.post(f"/matching/ai-score/{offer_id}", headers=auth_headers(candidate_token))

    assert response.status_code == 200
    body = response.json()
    assert body["candidate_user_id"] == candidate_user_id
    assert body["job_offer_id"] == offer_id
    assert body["ai_model"] == "all-mpnet-base-v2"
    assert body["semantic_score"] is None
    assert body["matched_skills"] == ["FastAPI", "Python"]
    assert body["missing_skills"] == ["PostgreSQL"]
    assert body["integration_status"] == "not_ready"


def test_ai_score_returns_semantic_score_when_model_is_callable(monkeypatch):
    class FakeVector:
        def reshape(self, *_shape):
            return self

    class FakeModel:
        def encode(self, _text: str, convert_to_numpy: bool = True):
            return FakeVector()

    def _fake_cosine_similarity(_candidate_vector, _job_vector):
        return [[0.81234]]

    monkeypatch.setattr("app.integrations.job_matching_ai._load_sentence_transformer", lambda _model_name: FakeModel())
    monkeypatch.setattr("app.integrations.job_matching_ai._load_cosine_similarity", lambda: _fake_cosine_similarity)

    admin_email = unique_email("admin-ai-success")
    candidate_email = unique_email("candidate-ai-success")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)
    candidate_user_id = _candidate_user_id(candidate_email)
    offer_id = _create_job_offer(admin_token, external_id="ai-score-success")

    profile_response = client.post(
        "/profile/me",
        json={
            "professional_title": "Python Developer",
            "target_domain": "Software Engineering",
            "target_job_title": "Backend Developer",
            "experience_level": "Junior",
            "summary": "Backend developer focused on APIs.",
        },
        headers=auth_headers(candidate_token),
    )
    assert profile_response.status_code == 201
    _save_candidate_cv(candidate_user_id)

    response = client.post(f"/matching/ai-score/{offer_id}", headers=auth_headers(candidate_token))

    assert response.status_code == 200
    body = response.json()
    assert body["candidate_user_id"] == candidate_user_id
    assert body["job_offer_id"] == offer_id
    assert body["semantic_score"] == 0.8123
    assert body["integration_status"] == "ready"


def test_ai_score_does_not_use_another_candidates_structured_data(monkeypatch):
    monkeypatch.setattr(
        "app.integrations.job_matching_ai._load_sentence_transformer",
        lambda _model_name: (_ for _ in ()).throw(AssertionError("AI adapter should not be called")),
    )

    admin_email = unique_email("admin-ai-owner")
    first_candidate_email = unique_email("candidate-ai-owner-one")
    second_candidate_email = unique_email("candidate-ai-owner-two")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, first_candidate_email).status_code == 200
    assert signup(client, second_candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    first_candidate_token = login_token(client, first_candidate_email)
    second_candidate_token = login_token(client, second_candidate_email)
    first_candidate_user_id = _candidate_user_id(first_candidate_email)
    offer_id = _create_job_offer(admin_token, external_id="ai-score-owner")

    for token in [first_candidate_token, second_candidate_token]:
        profile_response = client.post(
            "/profile/me",
            json={
                "professional_title": "Python Developer",
                "target_domain": "Software Engineering",
                "target_job_title": "Backend Developer",
                "experience_level": "Junior",
                "summary": "Backend developer focused on APIs.",
            },
            headers=auth_headers(token),
        )
        assert profile_response.status_code == 201

    _save_candidate_cv(first_candidate_user_id)

    response = client.post(f"/matching/ai-score/{offer_id}", headers=auth_headers(second_candidate_token))

    assert response.status_code == 400
    assert "structured_cv" in response.json()["detail"]
