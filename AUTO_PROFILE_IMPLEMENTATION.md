# Auto-Profile Generation

This project now creates or completes a candidate profile from uploaded CV data, so matching can work after resume parsing/extraction without forcing the candidate to manually create a profile first.

## Backend Flow

1. Candidate uploads/parses a resume.
2. CV extraction saves skills, experiences, and education.
3. `app/services/profile_from_cv.py` derives a profile from saved CV data.
4. `ensure_candidate_profile_from_cv()` creates a profile or fills only empty fields on an existing profile.
5. Matching readiness calls the same service before checking required data.
6. `GET /profile/me` also calls the same service, so a candidate with saved CV data can fetch the inferred profile directly.

The update is non-destructive: user-provided profile fields are not overwritten by inferred CV values.

## Main Files

- `app/services/profile_from_cv.py`: central derivation and upsert logic.
- `app/routes_cv_extraction.py`: creates/completes the profile after extraction and rebuild.
- `app/routes_resume.py`: creates/completes the profile after parsing.
- `app/routes_candidate_profile.py`: returns the inferred profile if CV data exists.
- `app/services/ai_readiness.py`: self-heals missing profile data before matching checks.
- `app/routes_bac.py`: returns richer `/me` identity data, including `id`, names, `username`, `full_name`, and `role`.

## Validation

- `pytest tests/test_health.py tests/security/test_route_protection.py tests/resume/test_resume_upload.py tests/cv_extraction tests/matching/test_matching_preview.py tests/matching/test_matching_ai_score.py`
- `pnpm run build`
