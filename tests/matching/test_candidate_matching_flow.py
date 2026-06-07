from fastapi.testclient import TestClient

from app.cv_extraction import save_structured_cv_data
from app.db.core import SessionLocal
from app.integrations.job_matching_ai import JobMatchingAiResult
from app.main import app
from app.users import get_user
from tests.helpers import auth_headers, login_token, signup, unique_email


client = TestClient(app)


def _candidate_user_id(email: str) -> int:
    with SessionLocal() as db:
        user = get_user(db, email)
        assert user is not None
        return user.id


def _create_profile(token: str) -> None:
    response = client.post(
        "/profile/me",
        json={
            "professional_title": "Backend Developer",
            "target_domain": "Software Engineering",
            "target_job_title": "Backend Developer",
            "experience_level": "Junior",
            "summary": "Backend developer focused on APIs and databases.",
        },
        headers=auth_headers(token),
    )
    assert response.status_code == 201


def _save_cv(user_id: int) -> None:
    with SessionLocal() as db:
        save_structured_cv_data(
            db,
            user_id,
            {
                "skills": ["Python", "FastAPI", "SQL"],
                "experiences": [
                    {
                        "job_title": "Backend Developer",
                        "company_name": "Example Co",
                        "description": "Built API services with Python.",
                    }
                ],
                "educations": [
                    {
                        "degree": "Degree in Software Engineering",
                        "institution": "Example Institute",
                    }
                ],
            },
        )


def _import_offers(admin_token: str) -> tuple[int, int]:
    response = client.post(
        "/job-offers/import",
        json={
            "offers": [
                {
                    "external_id": "candidate-flow-good",
                    "title": "Backend Python Developer",
                    "company_name": "API Corp",
                    "location": "Remote",
                    "normalized_title": "Backend Developer",
                    "normalized_domain": "Software Engineering",
                    "description": "Build APIs with Python, FastAPI, SQL, and Docker.",
                    "source_url": "https://example.com/backend",
                    "skills": ["Python", "FastAPI", "SQL", "Docker"],
                },
                {
                    "external_id": "candidate-flow-low",
                    "title": "Frontend React Developer",
                    "company_name": "Web Corp",
                    "location": "Tunis",
                    "normalized_title": "Frontend Developer",
                    "normalized_domain": "Web Development",
                    "description": "Build React interfaces with CSS and TypeScript.",
                    "source_url": "https://example.com/frontend",
                    "skills": ["React", "CSS", "TypeScript"],
                },
            ]
        },
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 200

    offers = client.get("/job-offers").json()
    good_id = next(offer["id"] for offer in offers if offer["external_id"] == "candidate-flow-good")
    low_id = next(offer["id"] for offer in offers if offer["external_id"] == "candidate-flow-low")
    return good_id, low_id


def _fake_score(payload):
    if "Backend" in payload.job_offer.title:
        return JobMatchingAiResult(
            ai_model="fake-model",
            semantic_score=0.88,
            matched_skills=["FastAPI", "Python", "SQL"],
            missing_skills=["Docker"],
            notes=["fake high score"],
            integration_status="ready",
        )
    return JobMatchingAiResult(
        ai_model="fake-model",
        semantic_score=0.31,
        matched_skills=[],
        missing_skills=["CSS", "React", "TypeScript"],
        notes=["fake low score"],
        integration_status="ready",
    )


def test_candidate_matching_jobs_are_sorted_and_include_recommendations(monkeypatch):
    monkeypatch.setattr("app.services.candidate_matching.score_job_match", _fake_score)

    admin_email = unique_email("admin-candidate-flow")
    candidate_email = unique_email("candidate-flow")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)
    _create_profile(candidate_token)
    _save_cv(_candidate_user_id(candidate_email))
    good_id, low_id = _import_offers(admin_token)

    response = client.get("/matching/me/jobs", headers=auth_headers(candidate_token))

    assert response.status_code == 200
    body = response.json()
    ids = [item["job_offer_id"] for item in body[:2]]
    assert ids == [good_id, low_id]
    assert body[0]["semantic_score"] == 0.88
    assert body[0]["compatibility_label"] == "very_good"
    assert body[0]["matched_skills"] == ["FastAPI", "Python", "SQL"]
    assert body[0]["missing_skills"] == ["Docker"]
    assert body[0]["recommendation"]
    assert body[0]["source_url"] == "https://example.com/backend"


def test_candidate_matching_detail_is_owned_by_current_candidate(monkeypatch):
    monkeypatch.setattr("app.services.candidate_matching.score_job_match", _fake_score)

    admin_email = unique_email("admin-candidate-owner")
    first_email = unique_email("candidate-owner-one")
    second_email = unique_email("candidate-owner-two")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, first_email).status_code == 200
    assert signup(client, second_email).status_code == 200

    admin_token = login_token(client, admin_email)
    first_token = login_token(client, first_email)
    second_token = login_token(client, second_email)
    _create_profile(first_token)
    _create_profile(second_token)
    _save_cv(_candidate_user_id(first_email))
    good_id, _low_id = _import_offers(admin_token)

    first_response = client.get(f"/matching/me/jobs/{good_id}", headers=auth_headers(first_token))
    second_response = client.get(f"/matching/me/jobs/{good_id}", headers=auth_headers(second_token))

    assert first_response.status_code == 200
    assert first_response.json()["semantic_score"] == 0.88
    assert second_response.status_code == 400
    assert "structured_cv" in second_response.json()["detail"]


def test_candidate_insights_use_candidate_matches(monkeypatch):
    monkeypatch.setattr("app.services.candidate_matching.score_job_match", _fake_score)

    admin_email = unique_email("admin-insights")
    candidate_email = unique_email("candidate-insights")
    assert signup(client, admin_email, role="admin").status_code == 200
    assert signup(client, candidate_email).status_code == 200

    admin_token = login_token(client, admin_email)
    candidate_token = login_token(client, candidate_email)
    _create_profile(candidate_token)
    _save_cv(_candidate_user_id(candidate_email))
    _import_offers(admin_token)

    skills_gap = client.get("/insights/me/skills-gap", headers=auth_headers(candidate_token))
    recommendations = client.get("/insights/me/recommendations", headers=auth_headers(candidate_token))
    top_domains = client.get("/insights/me/top-domains", headers=auth_headers(candidate_token))

    assert skills_gap.status_code == 200
    assert {"skill": "Docker", "count": 1} in skills_gap.json()["top_missing_skills"]
    assert recommendations.status_code == 200
    assert recommendations.json()["best_job_matches"][0]["compatibility_label"] == "very_good"
    assert top_domains.status_code == 200
    assert top_domains.json()["top_domains"][0]["name"] == "Software Engineering"


def test_candidate_matching_routes_require_candidate_auth():
    assert client.get("/matching/me/jobs").status_code in {401, 403}
    assert client.get("/insights/me/skills-gap").status_code in {401, 403}
