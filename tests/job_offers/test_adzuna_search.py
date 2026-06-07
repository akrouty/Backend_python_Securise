from fastapi.testclient import TestClient

from app.db.core import SessionLocal
from app.main import app
from app.schemas_job_offer import JobOfferIn
from app.users import get_user
from tests.helpers import auth_headers, login_token, mark_candidate_cv_ready, signup, unique_email


client = TestClient(app)


def _candidate_user_id(email: str) -> int:
    with SessionLocal() as db:
        user = get_user(db, email)
        assert user is not None
        return user.id


def _mark_ready(email: str) -> None:
    with SessionLocal() as db:
        mark_candidate_cv_ready(db, _candidate_user_id(email))


def test_candidate_can_search_jobs_with_job_search_module(monkeypatch):
    email = unique_email("job-search")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)

    def fake_fetch(*, query: str, location: str | None = None, results_wanted: int = 30):
        assert query == "React developer"
        assert location == "tn"
        assert results_wanted == 30
        return [
            JobOfferIn(
                external_id="jobsearch-react-1",
                title="React Developer",
                company_name="Tunis Studio",
                source_name="Google",
                source_url="https://www.emploitunisie.com/react-developer",
                skills=["React"],
            )
        ]

    monkeypatch.setattr("app.routes_job_offers.search_job_module_offers", fake_fetch)

    response = client.post(
        "/job-offers/search?query=React+developer&country=tn",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["source"] == "jobSearch"
    assert response.json()["total_processed"] == 1
    offers = client.get("/job-offers").json()
    assert any(offer["external_id"] == "jobsearch-react-1" for offer in offers)


def test_candidate_can_use_new_job_search_route(monkeypatch):
    email = unique_email("job-search-route")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)
    _mark_ready(email)

    def fake_fetch(*, query: str, location: str | None = None, results_wanted: int = 30):
        assert query == "Python developer"
        assert location == "tn"
        assert results_wanted == 10
        return [
            JobOfferIn(
                external_id="jobsearch-python-tn",
                title="Python Developer",
                company_name="Tunis Tech",
                location="Tunis, Tunisia",
                source_name="Linkedin",
                source_url="https://www.linkedin.com/jobs/view/jobsearch-python-tn",
            )
        ]

    monkeypatch.setattr("app.routes_job_search.search_job_module_offers", fake_fetch)

    response = client.post(
        "/job-search/search?query=Python+developer&location=tn&results_wanted=10",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "jobSearch"
    assert payload["location"] == "tn"
    assert payload["total_processed"] == 1
    assert any(result["source_url"] for result in payload["results"])


def test_job_search_route_defaults_to_all_locations(monkeypatch):
    email = unique_email("job-search-all")
    assert signup(client, email).status_code == 200
    token = login_token(client, email)
    _mark_ready(email)

    def fake_fetch(*, query: str, location: str | None = None, results_wanted: int = 30):
        assert query == "Data analyst"
        assert location == "all"
        return [
            JobOfferIn(
                external_id="jobsearch-all-1",
                title="Data Analyst",
                company_name="Global Studio",
                source_name="Google",
                source_url="https://example.com/jobs/data-analyst",
            )
        ]

    monkeypatch.setattr("app.routes_job_search.search_job_module_offers", fake_fetch)

    response = client.post(
        "/job-search/search?query=Data+analyst",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["location"] == "all"
