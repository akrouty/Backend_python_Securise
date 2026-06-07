from app.integrations.cv_analyser import freecv_to_structured_data


def test_freecv_output_maps_to_existing_cv_tables_shape():
    data = freecv_to_structured_data(
        {
            "skills": ["Python", "FastAPI"],
            "work": [
                {
                    "company": "HireNest",
                    "position": "Backend Developer",
                    "startDate": "2025-01",
                    "current": True,
                    "summary": "Built APIs.",
                    "highlights": ["Integrated Adzuna."],
                }
            ],
            "education": [
                {
                    "institution": "EPI",
                    "degree": "Engineering",
                    "field": "Software",
                    "startDate": "2022",
                    "endDate": "2025",
                }
            ],
        }
    )

    assert data["skills"] == ["FastAPI", "Python"]
    assert data["experiences"][0]["job_title"] == "Backend Developer"
    assert data["experiences"][0]["company_name"] == "HireNest"
    assert data["experiences"][0]["end_date_text"] == "present"
    assert "Integrated Adzuna" in data["experiences"][0]["description"]
    assert data["educations"][0]["degree"] == "Engineering Software"
