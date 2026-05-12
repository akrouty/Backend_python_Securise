from __future__ import annotations

import logging
import re
import unicodedata

from sqlalchemy.orm import Session

from app.db.models import CandidateSkill, Education, Experience, Resume, Skill

logger = logging.getLogger(__name__)

SKILL_KEYWORDS = {
    "python": "Python",
    "java": "Java",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "sql": "SQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "sqlite": "SQLite",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "react": "React",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "nestjs": "NestJS",
    "symfony": "Symfony",
    "html": "HTML",
    "css": "CSS",
    "docker": "Docker",
    "git": "Git",
    "github": "GitHub",
    "jira": "Jira",
    "linux": "Linux",
    "rest api": "REST API",
    "api": "API Design",
    "aws": "AWS",
    "azure": "Azure",
    "firebase": "Firebase",
    "swift": "Swift",
    "dart": "Dart",
    "kotlin": "Kotlin",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "machine learning": "Machine Learning",
    "data analysis": "Data Analysis",
    "photoshop": "Photoshop",
    "illustrator": "Illustrator",
    "figma": "Figma",
    "scrum": "Scrum",
    "agile": "Agile",
    "communication": "Communication",
    "leadership": "Leadership",
    "problem solving": "Problem Solving",
    "teamwork": "Teamwork",
}

SECTION_ALIASES = {
    "skills": (
        "skills",
        "technical skills",
        "core skills",
        "professional skills",
        "competencies",
        "competences",
        "competences techniques",
        "competences techniques et outils",
        "competences professionnelles",
        "competences cles",
        "competences cles et outils",
        "competences techniques et professionnelles",
        "outils",
        "tools",
        "technologies",
        "stack technique",
        "technical stack",
    ),
    "languages": (
        "languages",
        "language",
        "langues",
        "langue",
    ),
    "experiences": (
        "experience",
        "experiences",
        "professional experience",
        "professional experiences",
        "work experience",
        "work experiences",
        "employment",
        "employment history",
        "work history",
        "career history",
        "experience professionnelle",
        "experiences professionnelles",
        "experience professionnel",
        "experiences professionnel",
    ),
    "educations": (
        "education",
        "academic background",
        "studies",
        "education training",
        "education and training",
        "education & training",
        "formation",
        "formations",
        "formation academique",
        "formations academiques",
        "academic history",
    ),
}

MONTH_PATTERN = (
    r"(?:jan|january|janv|janvier|feb|february|fev|fevr|fevrier|mar|march|mars|"
    r"apr|april|avr|avril|may|mai|jun|june|juin|jul|july|juil|juillet|"
    r"aug|august|aou|aout|sep|sept|september|oct|october|nov|november|"
    r"dec|december|decembre)"
)
DATE_RANGE_RE = re.compile(
    rf"(?P<start>(?:{MONTH_PATTERN})[\s\-/,]*\d{{4}}|\d{{4}})"
    rf"\s*(?:-|\u2013|to|jusqu'?a|au)\s*"
    rf"(?P<end>present|current|now|today|maintenant|aujourd hui|en cours|(?:{MONTH_PATTERN})[\s\-/,]*\d{{4}}|\d{{4}})",
    re.IGNORECASE,
)
DEGREE_KEYWORDS = (
    "bachelor",
    "master",
    "phd",
    "doctor",
    "engineer",
    "ingenieur",
    "licence",
    "license",
    "b.sc",
    "m.sc",
    "mba",
    "diploma",
    "certificate",
    "certification",
)


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(char for char in normalized if not unicodedata.combining(char))


def _canonicalize_for_matching(text: str) -> str:
    lowered = _strip_accents(unicodedata.normalize("NFKC", text)).lower()
    lowered = lowered.replace("&", " and ")
    lowered = re.sub(r"[\u2022\u00b7]", " ", lowered)
    lowered = re.sub(r"[^a-z0-9\s/+-]", " ", lowered)
    lowered = re.sub(r"\s+", " ", lowered).strip()
    return lowered


def _collapse_spaced_characters(segment: str) -> str:
    return re.sub(
        r"\b(?:[A-Za-z0-9]\s+){2,}[A-Za-z0-9]\b",
        lambda match: match.group(0).replace(" ", ""),
        segment,
    )


def _normalize_line_spacing(line: str) -> str:
    parts = re.split(r"(\s{2,})", line)
    normalized_parts: list[str] = []

    for index, part in enumerate(parts):
        if index % 2 == 1:
            normalized_parts.append(" ")
        else:
            normalized_parts.append(_collapse_spaced_characters(part))

    return "".join(normalized_parts).strip()


def normalize_cv_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = normalized.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", " ")
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_normalize_line_spacing(line) for line in normalized.split("\n")]
    normalized = "\n".join(lines)
    normalized = re.sub(r"[ \t\f\v]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    normalized = "\n".join(line.strip() for line in normalized.split("\n"))
    return normalized.strip()


def _normalize_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()]


def _looks_like_heading(line: str) -> str | None:
    candidate = _canonicalize_for_matching(line.strip(" :-|"))
    if not candidate:
        return None

    for section_name, aliases in SECTION_ALIASES.items():
        for alias in aliases:
            alias_key = _canonicalize_for_matching(alias)
            if candidate == alias_key:
                return section_name
            if len(candidate) <= 60 and candidate.startswith(alias_key):
                suffix = candidate[len(alias_key):].strip()
                if not suffix or suffix in {"and", "et"}:
                    return section_name
    return None


def split_cv_into_sections(text: str) -> dict[str, str]:
    normalized_text = normalize_cv_text(text)
    lines = _normalize_lines(normalized_text)
    sections: dict[str, list[str]] = {key: [] for key in SECTION_ALIASES}
    current_section: str | None = None

    for line in lines:
        section_name = _looks_like_heading(line)
        if section_name:
            current_section = section_name
            continue

        if current_section is not None:
            sections[current_section].append(line)

    return {
        key: "\n".join(value).strip()
        for key, value in sections.items()
        if any(item.strip() for item in value)
    }


def _group_blocks(lines: list[str]) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] = []

    for line in lines:
        if not line:
            if current:
                blocks.append(current)
                current = []
            continue

        if current and DATE_RANGE_RE.search(line) and len(current) >= 3:
            blocks.append(current)
            current = [line]
            continue

        current.append(line)

    if current:
        blocks.append(current)

    return blocks


def _clean_value(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"\s+", " ", value).strip(" -|,;")
    return cleaned or None


def _parse_date_range(text: str) -> tuple[str | None, str | None]:
    match = DATE_RANGE_RE.search(text)
    if not match:
        return None, None
    return _clean_value(match.group("start")), _clean_value(match.group("end"))


def _remove_date_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if not DATE_RANGE_RE.search(line)]


def extract_skills_from_text(text: str) -> list[str]:
    normalized_text = normalize_cv_text(text)
    sections = split_cv_into_sections(normalized_text)
    lowered_text = _canonicalize_for_matching(normalized_text)
    found: set[str] = set()

    skills_section = sections.get("skills", "")
    languages_section = sections.get("languages", "")

    if skills_section or languages_section:
        skill_source = "\n".join(part for part in [skills_section, languages_section] if part)
        tokens = re.split(r"[\n,;/|]+", skill_source)
        for token in tokens:
            token_key = _canonicalize_for_matching(token)
            for pattern, display_name in SKILL_KEYWORDS.items():
                pattern_key = _canonicalize_for_matching(pattern)
                if pattern_key and (token_key == pattern_key or pattern_key in token_key):
                    found.add(display_name)

    for pattern, display_name in SKILL_KEYWORDS.items():
        escaped = re.escape(_canonicalize_for_matching(pattern))
        if escaped and re.search(rf"(?<!\w){escaped}(?!\w)", lowered_text):
            found.add(display_name)

    skills = sorted(found, key=str.lower)
    logger.debug("cv_extraction skills=%s", skills)
    return skills


def _extract_company_and_title(header: str, second: str | None = None) -> tuple[str | None, str | None]:
    separators = [r"\bat\b", r"\bchez\b", r"\|", r"@", r" - ", " \u2013 "]
    for separator in separators:
        if re.search(separator, header, flags=re.IGNORECASE):
            parts = re.split(separator, header, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) == 2:
                left = _clean_value(parts[0])
                right = _clean_value(parts[1])
                if left or right:
                    return left, right

    job_title = _clean_value(header)
    company_name = None
    if second and not DATE_RANGE_RE.search(second):
        company_name = _clean_value(second)
    return job_title, company_name


def extract_experiences_from_text(text: str) -> list[dict]:
    normalized_text = normalize_cv_text(text)
    sections = split_cv_into_sections(normalized_text)
    section_text = sections.get("experiences", "")
    if not section_text:
        logger.debug("cv_extraction experiences=[]")
        return []

    blocks = _group_blocks(_normalize_lines(section_text))
    results: list[dict] = []

    for block in blocks:
        content_lines = [line for line in block if line]
        if not content_lines:
            continue

        start_date_text, end_date_text = _parse_date_range(" ".join(content_lines))
        first_line = content_lines[0]
        second_line = content_lines[1] if len(content_lines) > 1 else None

        if DATE_RANGE_RE.search(first_line) and second_line:
            header = second_line
            remaining_lines = content_lines[2:]
            company_hint = content_lines[2] if len(content_lines) > 2 else None
        else:
            header = first_line
            remaining_lines = content_lines[1:]
            company_hint = second_line

        job_title, company_name = _extract_company_and_title(header, company_hint)
        description_lines = _remove_date_lines(remaining_lines)

        if company_name and description_lines and _clean_value(description_lines[0]) == company_name:
            description_lines = description_lines[1:]

        description = _clean_value(" ".join(description_lines))

        if any([job_title, company_name, start_date_text, end_date_text, description]):
            results.append(
                {
                    "job_title": job_title,
                    "company_name": company_name,
                    "start_date_text": start_date_text,
                    "end_date_text": end_date_text,
                    "description": description,
                }
            )

    logger.debug("cv_extraction experiences=%s", results)
    return results


def extract_educations_from_text(text: str) -> list[dict]:
    normalized_text = normalize_cv_text(text)
    sections = split_cv_into_sections(normalized_text)
    section_text = sections.get("educations", "")
    if not section_text:
        logger.debug("cv_extraction educations=[]")
        return []

    blocks = _group_blocks(_normalize_lines(section_text))
    results: list[dict] = []

    for block in blocks:
        content_lines = [line for line in block if line]
        if not content_lines:
            continue

        start_date_text, end_date_text = _parse_date_range(" ".join(content_lines))
        first_line = content_lines[0]
        second_line = content_lines[1] if len(content_lines) > 1 else None

        degree = None
        institution = None
        if " - " in first_line or " \u2013 " in first_line or "|" in first_line:
            parts = re.split("\\s(?:-|\\u2013|\\|)\\s", first_line, maxsplit=1)
            if len(parts) == 2:
                left = _clean_value(parts[0])
                right = _clean_value(parts[1])
                if left and any(keyword in _canonicalize_for_matching(left) for keyword in DEGREE_KEYWORDS):
                    degree = left
                    institution = right
                else:
                    degree = left
                    institution = right
        else:
            degree = _clean_value(first_line)
            if second_line and not DATE_RANGE_RE.search(second_line):
                institution = _clean_value(second_line)

        if degree and not any(keyword in _canonicalize_for_matching(degree) for keyword in DEGREE_KEYWORDS) and second_line:
            second_key = _canonicalize_for_matching(second_line)
            if any(keyword in second_key for keyword in DEGREE_KEYWORDS):
                institution = _clean_value(degree)
                degree = _clean_value(second_line)

        description_lines = content_lines[1:]
        if institution and description_lines and _clean_value(description_lines[0]) == institution:
            description_lines = description_lines[1:]
        description_lines = _remove_date_lines(description_lines)
        description = _clean_value(" ".join(description_lines))

        if any([degree, institution, start_date_text, end_date_text, description]):
            results.append(
                {
                    "degree": degree,
                    "institution": institution,
                    "start_date_text": start_date_text,
                    "end_date_text": end_date_text,
                    "description": description,
                }
            )

    logger.debug("cv_extraction educations=%s", results)
    return results


def extract_structured_cv_data(text: str) -> dict:
    normalized_text = normalize_cv_text(text)
    sections = split_cv_into_sections(normalized_text)
    logger.debug("cv_extraction preview=%r", normalized_text[:300])
    logger.debug("cv_extraction sections=%s", sorted(sections.keys()))

    return {
        "skills": extract_skills_from_text(normalized_text),
        "experiences": extract_experiences_from_text(normalized_text),
        "educations": extract_educations_from_text(normalized_text),
    }


def _get_or_create_skill(db: Session, name: str) -> Skill:
    skill = db.query(Skill).filter(Skill.name == name).first()
    if skill:
        return skill

    skill = Skill(name=name)
    db.add(skill)
    db.flush()
    return skill


def get_saved_structured_cv_data(db: Session, user_id: int) -> dict:
    candidate_skills = (
        db.query(CandidateSkill)
        .filter(CandidateSkill.user_id == user_id)
        .join(Skill)
        .order_by(Skill.name.asc())
        .all()
    )
    experiences = db.query(Experience).filter(Experience.user_id == user_id).order_by(Experience.id.asc()).all()
    educations = db.query(Education).filter(Education.user_id == user_id).order_by(Education.id.asc()).all()

    data = {
        "user_id": user_id,
        "skills": [candidate_skill.skill for candidate_skill in candidate_skills],
        "experiences": experiences,
        "educations": educations,
    }
    logger.debug(
        "cv_extraction readback user_id=%s skills=%s experiences=%s educations=%s",
        user_id,
        len(data["skills"]),
        len(data["experiences"]),
        len(data["educations"]),
    )
    return data


def save_structured_cv_data(db: Session, user_id: int, data: dict) -> dict:
    logger.debug(
        "cv_extraction save user_id=%s extracted=%s",
        user_id,
        {
            "skills": data.get("skills", []),
            "experiences": data.get("experiences", []),
            "educations": data.get("educations", []),
        },
    )
    db.query(CandidateSkill).filter(CandidateSkill.user_id == user_id).delete(synchronize_session=False)
    db.query(Experience).filter(Experience.user_id == user_id).delete(synchronize_session=False)
    db.query(Education).filter(Education.user_id == user_id).delete(synchronize_session=False)

    for skill_name in data.get("skills", []):
        skill = _get_or_create_skill(db, skill_name)
        db.add(CandidateSkill(user_id=user_id, skill_id=skill.id, source="cv"))

    for experience in data.get("experiences", []):
        db.add(
            Experience(
                user_id=user_id,
                job_title=experience.get("job_title"),
                company_name=experience.get("company_name"),
                start_date_text=experience.get("start_date_text"),
                end_date_text=experience.get("end_date_text"),
                description=experience.get("description"),
            )
        )

    for education in data.get("educations", []):
        db.add(
            Education(
                user_id=user_id,
                degree=education.get("degree"),
                institution=education.get("institution"),
                start_date_text=education.get("start_date_text"),
                end_date_text=education.get("end_date_text"),
                description=education.get("description"),
            )
        )

    db.commit()
    saved = get_saved_structured_cv_data(db, user_id)
    logger.debug(
        "cv_extraction saved user_id=%s skills=%s experiences=%s educations=%s",
        user_id,
        len(saved["skills"]),
        len(saved["experiences"]),
        len(saved["educations"]),
    )
    return saved


def get_parsed_resume_or_raise(db: Session, user_id: int) -> Resume:
    resume = db.query(Resume).filter(Resume.user_id == user_id).first()
    if not resume:
        raise ValueError("Resume not found")
    if resume.parsing_status != "parsed" or not (resume.parsed_text or "").strip():
        raise ValueError("Resume parsed text is not available")
    return resume
