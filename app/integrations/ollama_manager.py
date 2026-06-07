from __future__ import annotations

import json
import os
import shutil
import subprocess  # nosec B404
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OLLAMA_API_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_MODEL = "llama3.2:3b"
_SERVE_PROCESS: subprocess.Popen | None = None
_PULL_PROCESS: subprocess.Popen | None = None


def ensure_ollama_ready() -> dict:
    api_url = os.getenv("OLLAMA_API_URL", DEFAULT_OLLAMA_API_URL)
    base_url = _base_url_from_api_url(api_url)
    model = os.getenv("OLLAMA_MODEL", DEFAULT_MODEL)
    executable = find_ollama_executable()

    status = {
        "installed": bool(executable),
        "executable": executable,
        "base_url": base_url,
        "model": model,
        "reachable": _is_reachable(base_url),
        "model_installed": False,
        "serve_started": False,
        "pull_started": False,
    }

    if not executable:
        return status

    if not status["reachable"] and _truthy(os.getenv("OLLAMA_AUTO_START", "true")):
        status["serve_started"] = _start_ollama_serve(executable)
        for _ in range(24):
            if _is_reachable(base_url):
                status["reachable"] = True
                break
            time.sleep(0.25)

    if status["reachable"]:
        status["model_installed"] = _model_is_installed(base_url, model)
        if not status["model_installed"] and _truthy(os.getenv("OLLAMA_AUTO_PULL", "true")):
            status["pull_started"] = _start_ollama_pull(executable, model)

    return status


def find_ollama_executable() -> str | None:
    path = shutil.which("ollama")
    if path:
        return path

    candidates = [
        Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
        Path(os.getenv("PROGRAMFILES", "")) / "Ollama" / "ollama.exe",
        Path(os.getenv("PROGRAMFILES(X86)", "")) / "Ollama" / "ollama.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _start_ollama_serve(executable: str) -> bool:
    global _SERVE_PROCESS
    if _SERVE_PROCESS is not None and _SERVE_PROCESS.poll() is None:
        return True

    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    stdout = (log_dir / "ollama-serve.out.log").open("a", encoding="utf-8")
    stderr = (log_dir / "ollama-serve.err.log").open("a", encoding="utf-8")
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    _SERVE_PROCESS = subprocess.Popen(  # nosec B603
        [executable, "serve"],
        cwd=str(PROJECT_ROOT),
        stdout=stdout,
        stderr=stderr,
        creationflags=creationflags,
    )
    return True


def _start_ollama_pull(executable: str, model: str) -> bool:
    global _PULL_PROCESS
    if _PULL_PROCESS is not None and _PULL_PROCESS.poll() is None:
        return True

    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    stdout = (log_dir / "ollama-pull.out.log").open("a", encoding="utf-8")
    stderr = (log_dir / "ollama-pull.err.log").open("a", encoding="utf-8")
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    _PULL_PROCESS = subprocess.Popen(  # nosec B603
        [executable, "pull", model],
        cwd=str(PROJECT_ROOT),
        stdout=stdout,
        stderr=stderr,
        creationflags=creationflags,
    )
    return True


def _is_reachable(base_url: str) -> bool:
    try:
        with urlopen(f"{base_url}/api/tags", timeout=1.5) as response:  # nosec B310
            return 200 <= response.status < 300
    except (OSError, URLError):
        return False


def _model_is_installed(base_url: str, model: str) -> bool:
    try:
        request = Request(f"{base_url}/api/tags")
        with urlopen(request, timeout=2.5) as response:  # nosec B310
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, json.JSONDecodeError):
        return False

    models = payload.get("models") if isinstance(payload, dict) else []
    if not isinstance(models, list):
        return False
    names = {str(item.get("name") or item.get("model") or "") for item in models if isinstance(item, dict)}
    return model in names or any(name.startswith(f"{model}:") for name in names)


def _base_url_from_api_url(api_url: str) -> str:
    marker = "/api/"
    return api_url.split(marker, 1)[0].rstrip("/") if marker in api_url else api_url.rstrip("/")


def _truthy(value: str | None) -> bool:
    return str(value or "").lower() in {"1", "true", "yes", "on"}
