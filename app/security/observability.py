# app/security/observability.py
from __future__ import annotations
import time
from typing import Callable, Awaitable
from fastapi import Request, Response
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
import structlog  

log = structlog.get_logger(__name__)

# ---- Prometheus metrics ----
REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Count of HTTP requests",
    ["method", "path", "status"],
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Request latency in seconds",
    ["method", "path"],
)

AUTH_FAILURES = Counter(
    "auth_failures_total",
    "Failed authentication attempts",
    ["reason"],  # e.g. invalid_credentials, expired_token, tampered_token
)

RATE_LIMIT_HITS = Counter(
    "rate_limit_hits_total",
    "Times a rate limit blocked a request",
    ["bucket"],  # e.g. login, global, ip
)

def record_auth_failure(reason: str) -> None:
    AUTH_FAILURES.labels(reason=reason).inc()

def record_rate_limit(bucket: str) -> None:
    RATE_LIMIT_HITS.labels(bucket=bucket).inc()

# ---- Middleware to time and count requests ----
async def metrics_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]):
    start = time.perf_counter()
    response: Response | None = None
    try:
        response = await call_next(request)
        return response
    finally:
        dur = time.perf_counter() - start
        path = request.url.path
        # Keep path cardinality stable: collapse IDs if needed
        if path.count("/") > 3:
            path = "/".join(path.split("/")[:3] + ["…"])

        REQUEST_LATENCY.labels(method=request.method, path=path).observe(dur)

        forced_status = getattr(request.state, "forced_status", None)
        code = str(forced_status or (response.status_code if response else 500))

        REQUESTS_TOTAL.labels(method=request.method, path=path, status=code).inc()

# ---- /metrics endpoint ----
def metrics_endpoint():
    from fastapi import Response as FastAPIResponse
    return FastAPIResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)
