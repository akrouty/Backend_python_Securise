from __future__ import annotations

import os
import subprocess  # nosec B404
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from app.integrations.ollama_manager import ensure_ollama_ready


PROJECT_ROOT = Path(__file__).resolve().parents[3]
CAREER_INSIGHTS_ROOT = PROJECT_ROOT / "ai_modules" / "career-insights"
DEFAULT_BASE_URL = "http://127.0.0.1:8020"
_PROCESS: subprocess.Popen | None = None


def maybe_start_career_insights_sidecar() -> None:
    if os.getenv("CAREER_INSIGHTS_AUTO_START", "true").lower() not in {"1", "true", "yes", "on"}:
        return

    ensure_ollama_ready()

    base_url = os.getenv("CAREER_INSIGHTS_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    if _is_healthy(base_url):
        return
    if not CAREER_INSIGHTS_ROOT.exists():
        return

    _start_sidecar(base_url)


def _start_sidecar(base_url: str) -> None:
    global _PROCESS
    if _PROCESS is not None and _PROCESS.poll() is None:
        return

    host, port = _host_port_from_url(base_url)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(CAREER_INSIGHTS_ROOT)
    env.setdefault("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    env.setdefault("OLLAMA_MODEL", "llama3.2:3b")
    env.setdefault("OLLAMA_TIMEOUT_SECONDS", "240")

    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    stdout = (log_dir / "career-insights-sidecar.out.log").open("a", encoding="utf-8")
    stderr = (log_dir / "career-insights-sidecar.err.log").open("a", encoding="utf-8")
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

    _PROCESS = subprocess.Popen(  # nosec B603
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            host,
            "--port",
            str(port),
        ],
        cwd=str(CAREER_INSIGHTS_ROOT),
        env=env,
        stdout=stdout,
        stderr=stderr,
        creationflags=creationflags,
    )

    for _ in range(24):
        if _is_healthy(base_url):
            return
        if _PROCESS.poll() is not None:
            return
        time.sleep(0.25)


def _is_healthy(base_url: str) -> bool:
    try:
        with urlopen(f"{base_url}/health", timeout=1.5) as response:  # nosec B310
            return 200 <= response.status < 300
    except (OSError, URLError):
        return False


def _host_port_from_url(base_url: str) -> tuple[str, int]:
    from urllib.parse import urlparse

    parsed = urlparse(base_url)
    return parsed.hostname or "127.0.0.1", parsed.port or 8020
