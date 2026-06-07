from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import httpx


DEFAULT_CAREER_INSIGHTS_BASE_URL = "http://127.0.0.1:8020"


class CareerInsightsUnavailable(RuntimeError):
    pass


class CareerInsightsError(RuntimeError):
    pass


@dataclass(frozen=True)
class CareerInsightsClient:
    base_url: str = os.getenv("CAREER_INSIGHTS_BASE_URL", DEFAULT_CAREER_INSIGHTS_BASE_URL).rstrip("/")
    timeout_seconds: float = float(os.getenv("CAREER_INSIGHTS_TIMEOUT_SECONDS", "240"))

    async def health(self) -> dict[str, Any]:
        return await self._get("/health")

    async def skill_gap(self, *, jobs: list[dict[str, Any]], cv: dict[str, Any]) -> list[str]:
        data = await self._post("/api/v1/skill-gap", {"jobs": jobs, "cv": cv})
        if not isinstance(data, list):
            raise CareerInsightsError("Career Insights returned an invalid skill-gap response.")
        return [str(item).strip() for item in data if str(item).strip()]

    async def learning_priority(
        self,
        skill_gap: list[str],
        *,
        cv: dict[str, Any] | None = None,
        jobs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        payload: Any = skill_gap
        if cv is not None or jobs is not None:
            payload = {"skill_gap": skill_gap, "cv": cv or {}, "jobs": jobs or []}
        data = await self._post("/api/v1/learning-priority", payload)
        if not isinstance(data, dict):
            raise CareerInsightsError("Career Insights returned an invalid learning-priority response.")
        return data

    async def personalized_digest(self, cv: dict[str, Any], *, max_items: int = 5) -> dict[str, Any]:
        data = await self._post("/api/v1/personalized-digest", {"cv": cv, "max_items": max_items})
        if not isinstance(data, dict):
            raise CareerInsightsError("Career Insights returned an invalid digest response.")
        return data

    async def _get(self, path: str) -> dict[str, Any]:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout_seconds) as client:
            return await self._request(client, "GET", path)

    async def _post(self, path: str, payload: Any) -> Any:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout_seconds) as client:
            return await self._request(client, "POST", path, json=payload)

    async def _request(self, client: httpx.AsyncClient, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise CareerInsightsUnavailable(
                "Career Insights module is unavailable. Start the local career-insights sidecar."
            ) from exc

        if response.status_code >= 500:
            detail = _extract_detail(response)
            raise CareerInsightsUnavailable(detail or "Career Insights failed while processing the request.")
        if response.status_code >= 400:
            detail = _extract_detail(response)
            raise CareerInsightsError(detail or "Career Insights rejected the request.")
        try:
            return response.json()
        except ValueError as exc:
            raise CareerInsightsError("Career Insights returned an invalid JSON response.") from exc


def _extract_detail(response: httpx.Response) -> str | None:
    try:
        data = response.json()
    except ValueError:
        return response.text or None
    detail = data.get("detail") if isinstance(data, dict) else None
    return str(detail) if detail else None


def get_career_insights_client() -> CareerInsightsClient:
    return CareerInsightsClient()
