from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI

from app.security.headers import security_headers
from app.security.cors import add_cors
from app.security.logging import setup_logging, RequestIDMiddleware
from app.security.settings import APP_ENV, SECRET_KEY, STRICT_SECRETS, BODY_MAX_BYTES
from app.security.crypto import enforce_secret_strength
from app.security.limits import BodySizeLimit
from app.security.integrety import enforce_integrity_from_env
from app.security.observability import metrics_middleware, metrics_endpoint

from app.db.bootstrap import init_db
from app.integrations.ai_interview_sidecar import maybe_start_ai_interview_sidecar
from app.integrations.career_insights_sidecar import maybe_start_career_insights_sidecar

from app.routes_auth import router as auth_router
from app.routes_bac import router as bac_router
from app.routes_candidate_profile import router as candidate_profile_router
from app.routes_cv_extraction import router as cv_extraction_router
from app.routes_dashboard import router as dashboard_router
from app.routes_insights import router as insights_router
from app.routes_job_offers import router as job_offers_router
from app.routes_job_search import router as job_search_router
from app.routes_matching import router as matching_router
from app.routes_qcm import router as qcm_router
from app.routes_interview import router as interview_router
from app.routes_resume import router as resume_router
from app.router_dbg import router as debug_router
from app.routes_ssrf_demo import router as ssrf_router


setup_logging()
enforce_secret_strength(SECRET_KEY, APP_ENV, strict=STRICT_SECRETS)
enforce_integrity_from_env()
init_db()

app = FastAPI(title="OWASP Top 10 Starter")

app.add_middleware(BodySizeLimit, max_body_bytes=BODY_MAX_BYTES)
app.middleware("http")(security_headers)
app.add_middleware(RequestIDMiddleware)
app.middleware("http")(metrics_middleware)

add_cors(app)

app.include_router(auth_router)
app.include_router(bac_router)
app.include_router(candidate_profile_router)
app.include_router(resume_router)
app.include_router(cv_extraction_router)
app.include_router(dashboard_router)
app.include_router(job_search_router)
app.include_router(job_offers_router)
app.include_router(matching_router)
app.include_router(qcm_router)
app.include_router(interview_router)
app.include_router(insights_router)
app.include_router(debug_router)
app.include_router(ssrf_router)


@app.on_event("startup")
def _startup_ai_interview_sidecar():
    maybe_start_ai_interview_sidecar()
    maybe_start_career_insights_sidecar()


@app.get("/health")
def health():
    return {"ok": True, "service": "api", "status": "healthy"}


@app.get("/metrics")
def _metrics():
    return metrics_endpoint()
