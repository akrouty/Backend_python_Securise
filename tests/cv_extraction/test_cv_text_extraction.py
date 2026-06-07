from app.cv_extraction import extract_educations_from_text, extract_experiences_from_text


def test_education_extraction_handles_inline_date_headers():
    text = """
    EDUCATION
    2016 - 2020 MEng Computer Science, University of York
    2009 - 2016: Egerton Grammar School
    """

    educations = extract_educations_from_text(text)

    assert educations[0]["start_date_text"] == "2016"
    assert educations[0]["end_date_text"] == "2020"
    assert educations[0]["degree"] == "MEng Computer Science"
    assert educations[0]["institution"] == "University of York"
    assert educations[1]["start_date_text"] == "2009"
    assert educations[1]["end_date_text"] == "2016"
    assert educations[1]["degree"] is None
    assert educations[1]["institution"] == "Egerton Grammar School"


def test_education_extraction_handles_degree_institution_and_numeric_dates():
    text = """
    FORMATION
    Degree in Software Engineering - EPI, Sahloul (09/2024 - 07/2027)
    Degree in Computer Science & Multimedia - ISITCOM, Hammem Sousse (09/2022 - 07/2024)

    ABOUT ME
    I like clean architecture and football.
    """

    educations = extract_educations_from_text(text)

    assert len(educations) == 2
    assert educations[0]["start_date_text"] == "09/2024"
    assert educations[0]["end_date_text"] == "07/2027"
    assert educations[0]["degree"] == "Degree in Software Engineering"
    assert educations[0]["institution"] == "EPI, Sahloul"
    assert educations[1]["start_date_text"] == "09/2022"
    assert educations[1]["end_date_text"] == "07/2024"
    assert educations[1]["degree"] == "Degree in Computer Science & Multimedia"
    assert educations[1]["institution"] == "ISITCOM, Hammem Sousse"
    assert all("football" not in str(education) for education in educations)


def test_experience_extraction_handles_inline_date_headers():
    text = """
    EXPERIENCE
    Oct 2018 - present: Student Ambassador, Computer Science department, University of York
    June - Sept 2018: Tutor, Study Support Centre
    2015 - 2017: Sales Assistant, Boots, Gateshead
    """

    experiences = extract_experiences_from_text(text)

    assert experiences[0]["start_date_text"] == "Oct 2018"
    assert experiences[0]["end_date_text"] == "present"
    assert experiences[0]["job_title"] == "Student Ambassador"
    assert experiences[0]["company_name"] == "Computer Science department, University of York"
    assert experiences[1]["start_date_text"] == "June"
    assert experiences[1]["end_date_text"] == "Sept 2018"
    assert experiences[1]["job_title"] == "Tutor"
    assert experiences[1]["company_name"] == "Study Support Centre"
    assert experiences[2]["job_title"] == "Sales Assistant"
    assert experiences[2]["company_name"] == "Boots, Gateshead"


def test_experience_extraction_handles_company_role_headers_and_bullets():
    text = """
    EXPERIENCE
    Xmall - Mobile Developer / Full-Stack Developer (PFE)
    - Built a Flutter mobile application.
    - Integrated REST APIs.

    EasyBank - Backend Developer / Video Editor
    * Built FastAPI endpoints.
    * Edited product demo videos.
    """

    experiences = extract_experiences_from_text(text)

    assert len(experiences) == 2
    assert experiences[0]["company_name"] == "Xmall"
    assert experiences[0]["job_title"] == "Mobile Developer / Full-Stack Developer (PFE)"
    assert "Built a Flutter mobile application" in experiences[0]["description"]
    assert experiences[1]["company_name"] == "EasyBank"
    assert experiences[1]["job_title"] == "Backend Developer / Video Editor"
    assert "Built FastAPI endpoints" in experiences[1]["description"]
