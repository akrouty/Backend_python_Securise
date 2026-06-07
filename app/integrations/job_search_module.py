from __future__ import annotations

import importlib.util
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

from app.schemas_job_offer import JobOfferIn

PROJECT_ROOT = Path(__file__).resolve().parents[3]
JOB_SEARCH_ROOT = PROJECT_ROOT / "ai_modules" / "jobSearch"
JOB_SEARCH_ENTRYPOINT = JOB_SEARCH_ROOT / "Het_ch3andek_jobs.py"


class JobSearchModuleError(RuntimeError):
    pass


class JobSearchNoResults(RuntimeError):
    pass


def get_job_search_locations() -> dict[str, dict[str, Any]]:
    module = _load_job_search_module()
    return module.get_supported_locations()


def search_job_module_offers(
    *,
    query: str,
    location: str | None = None,
    results_wanted: int = 30,
    platforms: list[str] | None = None,
) -> list[JobOfferIn]:
    search_query = " ".join(query.split()).strip()
    if not search_query:
        raise ValueError("Job search query cannot be empty")

    module = _load_job_search_module()
    try:
        records = module.search_jobs(
            search_term=search_query,
            location=(location or "all").strip().lower(),
            results_wanted=results_wanted,
            platforms=platforms,
        )
    except ValueError:
        raise
    except Exception as exc:
        raise JobSearchModuleError("Job search provider is unavailable") from exc

    offers = [_row_to_offer(record) for record in records]
    offers = _dedupe_offers(offers)
    if not offers:
        raise JobSearchNoResults("No jobs found")
    return offers


def _load_job_search_module() -> ModuleType:
    if not JOB_SEARCH_ENTRYPOINT.exists():
        raise JobSearchModuleError("jobSearch module entrypoint is missing")

    module_name = "_pfa_job_search_entrypoint"
    sys.path.insert(0, str(JOB_SEARCH_ROOT))
    try:
        spec = importlib.util.spec_from_file_location(module_name, JOB_SEARCH_ENTRYPOINT)
        if spec is None or spec.loader is None:
            raise JobSearchModuleError("jobSearch module cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        try:
            sys.path.remove(str(JOB_SEARCH_ROOT))
        except ValueError:
            pass


def _row_to_offer(row: dict[str, Any]) -> JobOfferIn:
    source = _clean(row.get("site")) or "Job platform"
    title = _clean(row.get("title")) or "Untitled role"
    company = _clean(row.get("company") or row.get("company_name"))
    link = _clean(row.get("job_url_direct") or row.get("job_url") or row.get("url"))
    raw_description = _clean(row.get("description") or row.get("job_description"))
    return JobOfferIn(
        external_id=_clean(row.get("id")) or link,
        title=title,
        company_name=company,
        location=_clean(row.get("location")),
        description=_snippet(raw_description),
        normalized_title=title,
        normalized_domain=_clean(row.get("job_type") or row.get("job_level") or source),
        employment_type=_clean(row.get("job_type")),
        source_name=source.title(),
        source_url=link,
        collected_at=_parse_date(row.get("date_posted")),
        skills=[],
    )


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return None
    return re.sub(r"\s+", " ", text)


def _snippet(value: str | None, max_length: int = 900) -> str | None:
    if not value:
        return None
    text = re.sub(r"\s+", " ", value).strip()
    return text if len(text) <= max_length else f"{text[: max_length - 1].rstrip()}..."


def _parse_date(value: Any) -> datetime | None:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return datetime.now(timezone.utc)
        timestamp = value / 1000 if value > 10_000_000_000 else value
        return datetime.fromtimestamp(timestamp, timezone.utc)
    text = _clean(value)
    if not text:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


def _dedupe_offers(offers: list[JobOfferIn]) -> list[JobOfferIn]:
    seen: set[str] = set()
    deduped: list[JobOfferIn] = []
    for offer in offers:
        key = (offer.source_url or offer.external_id or f"{offer.title}:{offer.company_name}").casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(offer)
    return deduped
