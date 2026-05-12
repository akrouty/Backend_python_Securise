from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.core import get_session
from app.job_offers import (
    get_job_offer_by_id,
    import_job_offers_batch,
    list_job_offers,
    serialize_job_offer,
)
from app.schemas_job_offer import JobOfferBatchIn, JobOfferOut
from app.security.rbac import require_role

router = APIRouter(tags=["job-offers"])


@router.post("/job-offers/import")
def import_job_offers(
    body: JobOfferBatchIn,
    db: Session = Depends(get_session),
    _admin=Depends(require_role("admin")),
):
    try:
        return import_job_offers_batch(db, body.offers)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/job-offers", response_model=list[JobOfferOut])
def get_job_offers(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_session),
):
    offers = list_job_offers(db, skip=skip, limit=limit)
    return [JobOfferOut(**serialize_job_offer(offer)) for offer in offers]


@router.get("/job-offers/{job_offer_id}", response_model=JobOfferOut)
def get_job_offer(
    job_offer_id: int,
    db: Session = Depends(get_session),
):
    offer = get_job_offer_by_id(db, job_offer_id)
    if not offer:
        raise HTTPException(status_code=404, detail="Job offer not found")
    return JobOfferOut(**serialize_job_offer(offer))
