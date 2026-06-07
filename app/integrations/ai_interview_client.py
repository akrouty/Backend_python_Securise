from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx


DEFAULT_AI_INTERVIEW_BASE_URL = "http://127.0.0.1:8010"


class AiInterviewModuleUnavailable(RuntimeError):
    pass


class AiInterviewModuleError(RuntimeError):
    pass


@dataclass(frozen=True)
class AiInterviewClient:
    base_url: str = os.getenv("AI_INTERVIEW_BASE_URL", DEFAULT_AI_INTERVIEW_BASE_URL).rstrip("/")
    timeout_seconds: float = float(os.getenv("AI_INTERVIEW_TIMEOUT_SECONDS", "180"))

    def websocket_url(self, module_session_id: str) -> str:
        parsed = urlparse(self.base_url)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        return urlunparse((scheme, parsed.netloc, f"/ws/interview/{module_session_id}", "", "", ""))

    async def health(self) -> dict[str, Any]:
        return await self._get("/health")

    async def generate_mcq(
        self,
        *,
        job_title: str,
        candidate_id: str,
        skills: list[str] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "job_title": job_title,
            "candidate_id": candidate_id,
        }
        if skills:
            payload["skills"] = skills
        return await self._post("/mcq/generate", payload)

    async def get_mcq(self, session_id: str) -> dict[str, Any]:
        return await self._get(f"/mcq/{session_id}")

    async def get_interview_transcript(self, session_id: str) -> dict[str, Any]:
        return await self._get(f"/interview/{session_id}/transcript")

    async def get_interview_voices(self) -> dict[str, Any]:
        return await self._get("/interview/voices")

    async def submit_mcq(self, session_id: str, answers: list[dict[str, Any]]) -> dict[str, Any]:
        return await self._post(f"/mcq/{session_id}/submit", {"answers": answers})

    async def start_interview(
        self,
        *,
        job_title: str,
        candidate_id: str,
        consent: bool,
        voice_preset: str,
        voice_speed: float,
        language: str,
        question_count: int,
    ) -> dict[str, Any]:
        return await self._post(
            "/interview/start",
            {
                "job_title": job_title,
                "candidate_id": candidate_id,
                "consent": consent,
                "voice_preset": voice_preset,
                "voice_speed": voice_speed,
                "language": language,
                "question_count": question_count,
            },
        )

    async def end_interview(
        self,
        session_id: str,
        *,
        content_score: float | None = None,
        expected_points: str = "",
    ) -> dict[str, Any]:
        return await self._post(
            f"/interview/{session_id}/end",
            {"content_score": content_score, "expected_points": expected_points},
        )

    async def submit_interview_answer(
        self,
        session_id: str,
        text: str,
        source: str = "browser",
    ) -> dict[str, Any]:
        """Forward a browser-recognized answer to the Interviewer module.

        This is the authoritative "Done speaking" path: it does not depend on
        server-side ASR or on the WebSocket audio pipeline.
        """
        return await self._post(
            f"/interview/{session_id}/answer",
            {"text": text, "source": source},
        )

    async def _get(self, path: str) -> dict[str, Any]:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout_seconds) as client:
            return await self._request(client, "GET", path)

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout_seconds) as client:
            return await self._request(client, "POST", path, json=payload)

    async def _request(self, client: httpx.AsyncClient, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = await client.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise AiInterviewModuleUnavailable(
                "AI interview module is unavailable. Start the local Interviewer backend service."
            ) from exc

        if response.status_code >= 500:
            detail = _extract_detail(response)
            raise AiInterviewModuleUnavailable(
                detail or "AI interview module failed while processing the request."
            )
        if response.status_code >= 400:
            detail = _extract_detail(response)
            raise AiInterviewModuleError(detail or "AI interview module rejected the request.")
        try:
            data = response.json()
        except ValueError as exc:
            raise AiInterviewModuleError("AI interview module returned an invalid response.") from exc
        if not isinstance(data, dict):
            raise AiInterviewModuleError("AI interview module returned an unexpected response.")
        return data


def _extract_detail(response: httpx.Response) -> str | None:
    try:
        data = response.json()
    except ValueError:
        return response.text or None
    detail = data.get("detail") if isinstance(data, dict) else None
    return str(detail) if detail else None


def get_ai_interview_client() -> AiInterviewClient:
    return AiInterviewClient()
