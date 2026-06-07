from __future__ import annotations

import re
import unicodedata

from sqlalchemy.orm import Session, selectinload

from app.db.models import JobOffer, JobOfferApplyRedirectEvent, JobOfferFavorite, JobOfferSkill, Skill
from app.schemas_job_offer import JobOfferIn


def normalize_job_offer_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = unicodedata.normalize("NFKC", value).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized or None


def get_or_create_skill_by_name(db: Session, skill_name: str) -> Skill:
    normalized_name = normalize_job_offer_text(skill_name)
    if not normalized_name:
        raise ValueError("Skill name cannot be empty")

    skill = db.query(Skill).filter(Skill.name == normalized_name).first()
    if skill:
        return skill

    skill = Skill(name=normalized_name)
    db.add(skill)
    db.flush()
    return skill


def _sync_job_offer_skills(db: Session, job_offer: JobOffer, skills: list[str]) -> None:
    db.query(JobOfferSkill).filter(JobOfferSkill.job_offer_id == job_offer.id).delete(synchronize_session=False)

    seen: set[str] = set()
    for skill_name in skills:
        normalized_name = normalize_job_offer_text(skill_name)
        if not normalized_name:
            continue
        dedupe_key = normalized_name.casefold()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        skill = get_or_create_skill_by_name(db, normalized_name)
        db.add(JobOfferSkill(job_offer_id=job_offer.id, skill_id=skill.id, source="import"))


def _find_existing_job_offer(db: Session, data: JobOfferIn) -> JobOffer | None:
    if data.external_id:
        existing = db.query(JobOffer).filter(JobOffer.external_id == data.external_id).first()
        if existing:
            return existing
    if data.source_url:
        existing = db.query(JobOffer).filter(JobOffer.source_url == data.source_url).first()
        if existing:
            return existing
    return None


def create_or_update_job_offer(db: Session, data: JobOfferIn) -> tuple[JobOffer, bool]:
    job_offer = _find_existing_job_offer(db, data)
    created = job_offer is None

    normalized_title = normalize_job_offer_text(data.title)
    if not normalized_title:
        raise ValueError("Job offer title cannot be empty")

    if job_offer is None:
        job_offer = JobOffer(title=normalized_title)
        db.add(job_offer)
        db.flush()

    job_offer.external_id = normalize_job_offer_text(data.external_id)
    job_offer.title = normalized_title
    job_offer.company_name = normalize_job_offer_text(data.company_name)
    job_offer.location = normalize_job_offer_text(data.location)
    job_offer.description = normalize_job_offer_text(data.description)
    job_offer.normalized_title = normalize_job_offer_text(data.normalized_title)
    job_offer.normalized_domain = normalize_job_offer_text(data.normalized_domain)
    job_offer.experience_level = normalize_job_offer_text(data.experience_level)
    job_offer.employment_type = normalize_job_offer_text(data.employment_type)
    job_offer.source_name = normalize_job_offer_text(data.source_name)
    job_offer.source_url = normalize_job_offer_text(data.source_url)
    job_offer.collected_at = data.collected_at
    job_offer.is_active = True

    db.add(job_offer)
    db.flush()
    _sync_job_offer_skills(db, job_offer, data.skills)
    db.commit()
    db.refresh(job_offer)
    return job_offer, created


def import_job_offers_batch(db: Session, offers: list[JobOfferIn]) -> dict:
    imported_count = 0
    updated_count = 0

    for offer in offers:
        _, created = create_or_update_job_offer(db, offer)
        if created:
            imported_count += 1
        else:
            updated_count += 1

    return {
        "imported_count": imported_count,
        "updated_count": updated_count,
        "total_processed": len(offers),
    }


def list_job_offers(db: Session, *, skip: int = 0, limit: int = 50) -> list[JobOffer]:
    return (
        db.query(JobOffer)
        .options(selectinload(JobOffer.job_offer_skills).selectinload(JobOfferSkill.skill))
        .order_by(JobOffer.created_at.desc(), JobOffer.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_job_offer_by_id(db: Session, job_offer_id: int) -> JobOffer | None:
    return (
        db.query(JobOffer)
        .options(selectinload(JobOffer.job_offer_skills).selectinload(JobOfferSkill.skill))
        .filter(JobOffer.id == job_offer_id)
        .first()
    )


def add_job_offer_favorite(db: Session, *, user_id: int, job_offer_id: int) -> JobOfferFavorite:
    existing = (
        db.query(JobOfferFavorite)
        .filter(JobOfferFavorite.user_id == user_id, JobOfferFavorite.job_offer_id == job_offer_id)
        .first()
    )
    if existing:
        return existing
    favorite = JobOfferFavorite(user_id=user_id, job_offer_id=job_offer_id)
    db.add(favorite)
    db.commit()
    db.refresh(favorite)
    return favorite


def remove_job_offer_favorite(db: Session, *, user_id: int, job_offer_id: int) -> None:
    favorite = (
        db.query(JobOfferFavorite)
        .filter(JobOfferFavorite.user_id == user_id, JobOfferFavorite.job_offer_id == job_offer_id)
        .first()
    )
    if favorite:
        db.delete(favorite)
        db.commit()


def list_favorite_job_offers(db: Session, *, user_id: int) -> list[JobOffer]:
    return (
        db.query(JobOffer)
        .options(selectinload(JobOffer.job_offer_skills).selectinload(JobOfferSkill.skill))
        .join(JobOfferFavorite, JobOfferFavorite.job_offer_id == JobOffer.id)
        .filter(JobOfferFavorite.user_id == user_id)
        .order_by(JobOfferFavorite.created_at.desc(), JobOffer.id.desc())
        .all()
    )


def favorite_job_offer_ids(db: Session, *, user_id: int | None) -> set[int]:
    if user_id is None:
        return set()
    return {
        row[0]
        for row in db.query(JobOfferFavorite.job_offer_id)
        .filter(JobOfferFavorite.user_id == user_id)
        .all()
    }


def serialize_job_offer(job_offer: JobOffer, *, favorite_ids: set[int] | None = None) -> dict:
    favorite_ids = favorite_ids or set()
    return {
        "id": job_offer.id,
        "external_id": job_offer.external_id,
        "title": job_offer.title,
        "company_name": job_offer.company_name,
        "location": job_offer.location,
        "description": job_offer.description,
        "normalized_title": job_offer.normalized_title,
        "normalized_domain": job_offer.normalized_domain,
        "experience_level": job_offer.experience_level,
        "employment_type": job_offer.employment_type,
        "source_name": job_offer.source_name,
        "source_url": job_offer.source_url,
        "is_active": job_offer.is_active,
        "collected_at": job_offer.collected_at,
        "created_at": job_offer.created_at,
        "updated_at": job_offer.updated_at,
        "skills": sorted(
            {
                job_offer_skill.skill.name
                for job_offer_skill in job_offer.job_offer_skills
                if job_offer_skill.skill is not None
            },
            key=str.lower,
        ),
        "is_favorite": job_offer.id in favorite_ids,
    }


def record_apply_redirect_event(
    db: Session,
    *,
    job_offer_id: int,
    user_id: int | None,
    source_url: str,
) -> JobOfferApplyRedirectEvent:
    event = JobOfferApplyRedirectEvent(
        job_offer_id=job_offer_id,
        user_id=user_id,
        source_url=source_url,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event
