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
INTERVIEWER_BACKEND_ROOT = PROJECT_ROOT / "ai_modules" / "Interviewer" / "Interviewer" / "backend"
DEFAULT_BASE_URL = "http://127.0.0.1:8010"
_PROCESS: subprocess.Popen | None = None


def maybe_start_ai_interview_sidecar() -> None:
    if os.getenv("AI_INTERVIEW_AUTO_START", "true").lower() not in {"1", "true", "yes", "on"}:
        return

    ensure_ollama_ready()

    base_url = os.getenv("AI_INTERVIEW_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    if _is_healthy(base_url):
        return

    if not INTERVIEWER_BACKEND_ROOT.exists():
        return

    _start_sidecar(base_url)


def _start_sidecar(base_url: str) -> None:
    global _PROCESS
    if _PROCESS is not None and _PROCESS.poll() is None:
        return

    host, port = _host_port_from_url(base_url)
    env = os.environ.copy()
    data_dir = INTERVIEWER_BACKEND_ROOT.parent / "data"
    data_dir.mkdir(exist_ok=True)
    env["PYTHONPATH"] = str(INTERVIEWER_BACKEND_ROOT)
    env["DATABASE_URL"] = f"sqlite:///{data_dir / 'hirenest.db'}"
    env.setdefault("LLM_ENGINE", "ollama")
    env.setdefault("OLLAMA_API_URL", "http://127.0.0.1:11434/api/chat")
    env.setdefault("OLLAMA_MODEL", "llama3.2:3b")
    env.setdefault("MOCK_LLM", "false")
    env.setdefault("MOCK_ASR", "false")
    env.setdefault("ASR_ENGINE", "auto")
    env.setdefault("FASTER_WHISPER_MODEL", "base.en")
    env.setdefault("FASTER_WHISPER_DEVICE", "cuda")
    env.setdefault("FASTER_WHISPER_COMPUTE", "int8")
    env.setdefault("TTS_ENGINE", "browser")

    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    stdout_path = log_dir / "ai-interview-sidecar.out.log"
    stderr_path = log_dir / "ai-interview-sidecar.err.log"
    stdout = stdout_path.open("a", encoding="utf-8")
    stderr = stderr_path.open("a", encoding="utf-8")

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
        cwd=str(INTERVIEWER_BACKEND_ROOT),
        env=env,
        stdout=stdout,
        stderr=stderr,
        creationflags=creationflags,
    )

    for _ in range(20):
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
    return parsed.hostname or "127.0.0.1", parsed.port or 8010
