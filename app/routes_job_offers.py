from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBearer
from jose import JWTError
from sqlalchemy.orm import Session

from app.api_errors import bad_request, not_found
from app.db.core import get_session
from app.db.models import User as DBUser
from app.integrations.job_search_module import (
    JobSearchModuleError,
    JobSearchNoResults,
    get_job_search_locations,
    search_job_module_offers,
)
from app.job_offers import (
    add_job_offer_favorite,
    favorite_job_offer_ids,
    get_job_offer_by_id,
    import_job_offers_batch,
    list_favorite_job_offers,
    list_job_offers,
    record_apply_redirect_event,
    remove_job_offer_favorite,
    serialize_job_offer,
)
from app.schemas_job_offer import JobOfferBatchIn, JobOfferOut
from app.security.auth import _decode_required
from app.security.dependencies import get_current_db_user, require_admin_user
from app.users import get_user

router = APIRouter(tags=["job-offers"])
optional_bearer = HTTPBearer(auto_error=False)


def optional_current_db_user(
    authorization=Depends(optional_bearer),
    db: Session = Depends(get_session),
) -> DBUser | None:
    if authorization is None:
        return None
    try:
        payload = _decode_required(authorization.credentials.strip().strip('"').strip("'"))
    except JWTError:
        return None
    if payload.get("typ") != "access":
        return None
    email = payload.get("sub")
    if not email:
        return None
    return get_user(db, email)


@router.post("/job-offers/import")
def import_job_offers(
    body: JobOfferBatchIn,
    db: Session = Depends(get_session),
    _admin: DBUser = Depends(require_admin_user),
):
    try:
        return import_job_offers_batch(db, body.offers)
    except ValueError as exc:
        raise bad_request(str(exc))


@router.post("/job-offers/refresh")
def refresh_job_offers_from_search_module(
    query: str = Query(default="Python developer", min_length=1, max_length=120),
    pages: int = Query(default=2, ge=1, le=5),
    country: str | None = Query(default="all", min_length=2, max_length=3),
    db: Session = Depends(get_session),
    _admin: DBUser = Depends(require_admin_user),
):
    try:
        offers = search_job_module_offers(query=query, location=country, results_wanted=pages * 20)
        result = import_job_offers_batch(db, offers)
    except ValueError as exc:
        raise bad_request(str(exc))
    except JobSearchModuleError as exc:
        raise bad_request(str(exc))
    except JobSearchNoResults:
        raise not_found("Jobs")

    return {
        "status": "ok",
        "source": "jobSearch",
        "query": query,
        "pages": pages,
        **result,
    }


@router.post("/job-offers/search")
def search_job_offers_from_search_module(
    query: str = Query(default="Python developer", min_length=1, max_length=120),
    country: str | None = Query(default="all", min_length=2, max_length=3),
    db: Session = Depends(get_session),
    _user: DBUser = Depends(get_current_db_user),
):
    try:
        offers = search_job_module_offers(query=query, location=country, results_wanted=30)
        result = import_job_offers_batch(db, offers)
    except ValueError as exc:
        raise bad_request(str(exc))
    except JobSearchModuleError as exc:
        raise bad_request(str(exc))
    except JobSearchNoResults:
        raise not_found("Jobs")

    return {
        "status": "ok",
        "source": "jobSearch",
        "query": query,
        "pages": 1,
        **result,
    }


@router.get("/job-offers/search-options")
def get_job_offer_search_options():
    job_search_locations = get_job_search_locations()
    locations = [
        {"code": code, "name": str(config["name"])}
        for code, config in job_search_locations.items()
    ]
    return {
        "locations": locations,
        "countries": locations,
        "recommended": ["tn", "fr"],
        "future_note": "Search is separated from matching and can add more locations or platforms later.",
    }


@router.get("/job-offers", response_model=list[JobOfferOut])
def get_job_offers(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: DBUser | None = Depends(optional_current_db_user),
    db: Session = Depends(get_session),
):
    favorite_ids = favorite_job_offer_ids(db, user_id=current_user.id if current_user else None)
    offers = list_job_offers(db, skip=skip, limit=limit)
    return [JobOfferOut(**serialize_job_offer(offer, favorite_ids=favorite_ids)) for offer in offers]


@router.get("/job-offers/favorites", response_model=list[JobOfferOut])
def get_favorite_job_offers(
    current_user: DBUser = Depends(get_current_db_user),
    db: Session = Depends(get_session),
):
    favorite_ids = favorite_job_offer_ids(db, user_id=current_user.id)
    offers = list_favorite_job_offers(db, user_id=current_user.id)
    return [JobOfferOut(**serialize_job_offer(offer, favorite_ids=favorite_ids)) for offer in offers]


@router.get("/job-offers/{job_offer_id}", response_model=JobOfferOut)
def get_job_offer(
    job_offer_id: int,
    current_user: DBUser | None = Depends(optional_current_db_user),
    db: Session = Depends(get_session),
):
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        raise not_found("Job offer")
    favorite_ids = favorite_job_offer_ids(db, user_id=current_user.id if current_user else None)
    return JobOfferOut(**serialize_job_offer(offer, favorite_ids=favorite_ids))


@router.post("/job-offers/{job_offer_id}/favorite", response_model=JobOfferOut)
def save_favorite_job_offer(
    job_offer_id: int,
    current_user: DBUser = Depends(get_current_db_user),
    db: Session = Depends(get_session),
):
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        raise not_found("Job offer")
    add_job_offer_favorite(db, user_id=current_user.id, job_offer_id=job_offer_id)
    return JobOfferOut(**serialize_job_offer(offer, favorite_ids={job_offer_id}))


@router.delete("/job-offers/{job_offer_id}/favorite", status_code=204)
def delete_favorite_job_offer(
    job_offer_id: int,
    current_user: DBUser = Depends(get_current_db_user),
    db: Session = Depends(get_session),
):
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        raise not_found("Job offer")
    remove_job_offer_favorite(db, user_id=current_user.id, job_offer_id=job_offer_id)


@router.get("/job-offers/{job_offer_id}/apply", include_in_schema=False)
def redirect_to_external_job_offer(
    job_offer_id: int,
    current_user: DBUser = Depends(get_current_db_user),
    db: Session = Depends(get_session),
):
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        raise not_found("Job offer")
    if not offer.source_url:
        raise bad_request("Job offer does not have an external apply URL")

    parsed = urlparse(offer.source_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise bad_request("Job offer external apply URL is invalid")

    record_apply_redirect_event(
        db,
        job_offer_id=offer.id,
        user_id=current_user.id,
        source_url=offer.source_url,
    )
    return RedirectResponse(url=offer.source_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
