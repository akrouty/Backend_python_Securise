from __future__ import annotations

from fastapi import APIRouter, Depends, Query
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
    favorite_job_offer_ids,
    get_job_offer_by_id,
    import_job_offers_batch,
    list_job_offers,
    serialize_job_offer,
)
from app.schemas_job_offer import JobOfferOut
from app.security.dependencies import require_extracted_candidate_context

router = APIRouter(prefix="/job-search", tags=["job-search"])


@router.post("/search")
def search_jobs(
    query: str = Query(default="Python developer", min_length=1, max_length=120),
    location: str = Query(default="all", min_length=2, max_length=3),
    results_wanted: int = Query(default=20, ge=1, le=60),
    db: Session = Depends(get_session),
    current_user: DBUser = Depends(require_extracted_candidate_context),
):
    try:
        offers = search_job_module_offers(
            query=query,
            location=location,
            results_wanted=results_wanted,
        )
        result = import_job_offers_batch(db, offers)
    except ValueError as exc:
        raise bad_request(str(exc))
    except JobSearchNoResults:
        raise not_found("Jobs")
    except JobSearchModuleError as exc:
        raise bad_request(str(exc))

    favorite_ids = favorite_job_offer_ids(db, user_id=current_user.id)
    saved_offers = list_job_offers(db, skip=0, limit=results_wanted)
    return {
        "status": "ok",
        "source": "jobSearch",
        "query": query,
        "location": location,
        "pages": 1,
        "results_wanted": results_wanted,
        **result,
        "results": [serialize_job_offer(offer, favorite_ids=favorite_ids) for offer in saved_offers],
    }


@router.get("/results", response_model=list[JobOfferOut])
def get_job_search_results(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
    current_user: DBUser = Depends(require_extracted_candidate_context),
):
    favorite_ids = favorite_job_offer_ids(db, user_id=current_user.id)
    offers = list_job_offers(db, skip=skip, limit=limit)
    return [JobOfferOut(**serialize_job_offer(offer, favorite_ids=favorite_ids)) for offer in offers]


@router.get("/results/{job_offer_id}", response_model=JobOfferOut)
def get_job_search_result(
    job_offer_id: int,
    db: Session = Depends(get_session),
    current_user: DBUser = Depends(require_extracted_candidate_context),
):
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        raise not_found("Job offer")
    favorite_ids = favorite_job_offer_ids(db, user_id=current_user.id)
    return JobOfferOut(**serialize_job_offer(offer, favorite_ids=favorite_ids))


@router.get("/options")
def get_job_search_options():
    job_search_locations = get_job_search_locations()
    locations = [
        {"code": code, "name": config["name"]}
        for code, config in job_search_locations.items()
    ]
    platforms = sorted(
        {
            platform
            for config in job_search_locations.values()
            for platform in config["sites"]
        }
    )
    return {
        "locations": locations,
        "countries": locations,
        "platforms": platforms,
        "recommended": ["tn", "fr"],
        "future_note": "Search is separated from matching and can add more locations or platforms later.",
    }
