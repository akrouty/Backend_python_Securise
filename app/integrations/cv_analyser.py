from __future__ import annotations

import json
from typing import Any

import requests

from app.cv_extraction import extract_structured_cv_data
from app.security import settings

SYSTEM_PROMPT = """You are a precise CV/resume parser. Extract ONLY information explicitly present in the CV text.
Rules:
- Do not invent missing data.
- Return valid JSON only.
- skills must be a flat list of strings.
- work and education must be ordered most recent first."""

FREECV_PROMPT = """Return one JSON object with this structure:
{
  "basics": {"name": "", "label": "", "email": "", "phone": "", "location": "", "summary": "", "url": "", "profiles": []},
  "work": [{"company": "", "position": "", "location": "", "startDate": "", "endDate": "", "current": false, "summary": "", "highlights": []}],
  "education": [{"institution": "", "degree": "", "field": "", "startDate": "", "endDate": "", "summary": "", "highlights": []}],
  "skills": [],
  "languages": [],
  "certificates": [],
  "projects": []
}"""


class CvAnalyserUnavailable(RuntimeError):
    pass


def analyse_cv_text(text: str) -> tuple[dict, str]:
    mode = settings.CV_ANALYSER_MODE
    if mode not in {"auto", "llm", "regex"}:
        mode = "auto"

    if mode in {"auto", "llm"}:
        try:
            return _extract_with_ollama(text), "cv_analyser"
        except Exception as exc:
            if mode == "llm":
                raise CvAnalyserUnavailable(str(exc)) from exc

    return extract_structured_cv_data(text), "regex_fallback"


def _extract_with_ollama(text: str) -> dict:
    if not text.strip():
        return {"skills": [], "experiences": [], "educations": []}

    body = {
        "model": settings.OLLAMA_MODEL,
        "format": "json",
        "stream": False,
        "keep_alive": "30m",
        "options": {
            "num_gpu": settings.OLLAMA_NUM_GPU,
            "num_ctx": settings.OLLAMA_NUM_CTX,
            "num_thread": 4,
        },
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"{FREECV_PROMPT}\n\nCV TEXT:\n---\n{text[:12000]}\n---",
            },
        ],
    }
    try:
        response = requests.post(settings.OLLAMA_API_URL, json=body, timeout=300)
    except requests.RequestException as exc:
        raise CvAnalyserUnavailable("Ollama is not reachable") from exc

    if response.status_code == 404 or "not found" in response.text.lower():
        raise CvAnalyserUnavailable(f"Ollama model '{settings.OLLAMA_MODEL}' is not installed")
    if response.status_code != 200:
        raise CvAnalyserUnavailable(f"Ollama returned {response.status_code}")

    content = response.json().get("message", {}).get("content", "")
    if not content:
        raise CvAnalyserUnavailable("Ollama returned an empty CV analysis")

    try:
        freecv = json.loads(content)
    except json.JSONDecodeError:
        cleaned = content.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
        freecv = json.loads(cleaned)

    return freecv_to_structured_data(freecv)


def freecv_to_structured_data(freecv: dict[str, Any]) -> dict:
    skills = _skills_from_freecv(freecv.get("skills"))
    experiences = []
    for item in _list(freecv.get("work")):
        highlights = _list(item.get("highlights"))
        description_parts = [item.get("summary"), *highlights]
        experiences.append(
            {
                "job_title": _clean(item.get("position")),
                "company_name": _clean(item.get("company")),
                "start_date_text": _clean(item.get("startDate")),
                "end_date_text": _clean(item.get("endDate")) or ("present" if item.get("current") else None),
                "description": _clean(" ".join(str(part) for part in description_parts if part)),
            }
        )

    educations = []
    for item in _list(freecv.get("education")):
        degree = _clean(" ".join(str(part) for part in [item.get("degree"), item.get("field")] if part))
        highlights = _list(item.get("highlights"))
        description_parts = [item.get("summary"), *highlights]
        educations.append(
            {
                "degree": degree,
                "institution": _clean(item.get("institution")),
                "start_date_text": _clean(item.get("startDate")),
                "end_date_text": _clean(item.get("endDate")),
                "description": _clean(" ".join(str(part) for part in description_parts if part)),
            }
        )

    return {
        "skills": skills,
        "experiences": experiences,
        "educations": educations,
    }


def _skills_from_freecv(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    found: list[str] = []
    for item in value:
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, dict):
            found.extend(str(keyword) for keyword in _list(item.get("keywords")))
            if item.get("name"):
                found.append(str(item["name"]))
    return sorted({_clean(skill) for skill in found if _clean(skill)}, key=str.lower)


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(str(value).split()).strip()
    return cleaned or None
