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

STOP_SECTION_ALIASES = (
    "about",
    "about me",
    "profile",
    "professional profile",
    "personal profile",
    "summary",
    "objective",
    "projects",
    "project",
    "certifications",
    "certification",
    "hobbies",
    "interests",
    "languages",
    "references",
)

MONTH_PATTERN = (
    r"(?:jan|january|janv|janvier|feb|february|fev|fevr|fevrier|mar|march|mars|"
    r"apr|april|avr|avril|may|mai|jun|june|juin|jul|july|juil|juillet|"
    r"august|aug|aou|aout|september|sept|sep|october|oct|november|nov|"
    r"dec|december|decembre)"
)
DATE_TOKEN_PATTERN = rf"(?:{MONTH_PATTERN})(?:[\s\-/,]+\d{{4}})?|\d{{1,2}}/\d{{4}}|\d{{4}}"
DATE_RANGE_RE = re.compile(
    rf"(?P<start>{DATE_TOKEN_PATTERN})"
    rf"\s*(?:-|\u2013|\u2014|to|jusqu'?a|au)\s*"
    rf"(?P<end>present|current|now|today|maintenant|aujourd hui|en cours|{DATE_TOKEN_PATTERN})",
    re.IGNORECASE,
)
DATE_PREFIX_RE = re.compile(
    rf"^\s*(?P<start>{DATE_TOKEN_PATTERN})"
    rf"\s*(?:-|\u2013|\u2014|to|jusqu'?a|au)\s*"
    rf"(?P<end>present|current|now|today|maintenant|aujourd hui|en cours|{DATE_TOKEN_PATTERN})"
    rf"\s*:?\s*(?P<rest>.*)$",
    re.IGNORECASE,
)
DEGREE_KEYWORDS = (
    "bachelor",
    "master",
    "meng",
    "msc",
    "bsc",
    "ba",
    "ma",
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
    "degree",
)

JOB_TITLE_KEYWORDS = (
    "ambassador",
    "assistant",
    "backend",
    "developer",
    "engineer",
    "editor",
    "full-stack",
    "full stack",
    "intern",
    "manager",
    "mobile",
    "software",
    "student",
    "tutor",
)

BULLET_RE = re.compile(r"^\s*(?:[-*+]|\u2022|\u00b7)\s+")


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
    for alias in STOP_SECTION_ALIASES:
        alias_key = _canonicalize_for_matching(alias)
        if candidate == alias_key:
            return "stop"
    return None


def split_cv_into_sections(text: str) -> dict[str, str]:
    normalized_text = normalize_cv_text(text)
    lines = _normalize_lines(normalized_text)
    sections: dict[str, list[str]] = {key: [] for key in SECTION_ALIASES}
    current_section: str | None = None

    for line in lines:
        section_name = _looks_like_heading(line)
        if section_name:
            if section_name == "stop":
                current_section = None
                continue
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

        if current and DATE_PREFIX_RE.match(line):
            blocks.append(current)
            current = [line]
            continue

        if current and DATE_RANGE_RE.search(line) and len(current) >= 3:
            blocks.append(current)
            current = [line]
            continue

        current.append(line)

    if current:
        blocks.append(current)

    return blocks


def _strip_bullet(line: str) -> str:
    return BULLET_RE.sub("", line).strip()


def _is_bullet_line(line: str) -> bool:
    return bool(BULLET_RE.match(line))


def _looks_like_job_title(value: str | None) -> bool:
    if not value:
        return False
    key = _canonicalize_for_matching(value)
    return any(keyword in key for keyword in JOB_TITLE_KEYWORDS)


def _looks_like_company_role_header(line: str) -> bool:
    if _is_bullet_line(line) or DATE_PREFIX_RE.match(line):
        return False
    cleaned = _clean_value(line)
    if not cleaned or len(cleaned) > 140:
        return False
    if re.search(r"\s(?:-|\u2013|\u2014)\s", cleaned):
        left, right = re.split(r"\s(?:-|\u2013|\u2014)\s", cleaned, maxsplit=1)
        return bool(_clean_value(left) and _looks_like_job_title(right))
    return False


def _group_experience_blocks(lines: list[str]) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            if current:
                blocks.append(current)
                current = []
            continue

        starts_new = bool(DATE_PREFIX_RE.match(line) or _looks_like_company_role_header(line))
        if current and starts_new:
            blocks.append(current)
            current = [line]
            continue

        current.append(line)

    if current:
        blocks.append(current)
    return blocks


def _group_education_blocks(lines: list[str]) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            if current:
                blocks.append(current)
                current = []
            continue

        starts_new = bool(DATE_PREFIX_RE.match(line) or DATE_RANGE_RE.search(line))
        if current and starts_new:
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


def _remove_date_ranges(value: str) -> str:
    cleaned = DATE_RANGE_RE.sub(" ", value)
    cleaned = re.sub(r"\(\s*\)", " ", cleaned)
    return _clean_value(cleaned) or ""


def _parse_date_range(text: str) -> tuple[str | None, str | None]:
    match = DATE_RANGE_RE.search(text)
    if not match:
        return None, None
    return _clean_value(match.group("start")), _clean_value(match.group("end"))


def _split_date_prefix(line: str) -> tuple[str | None, str | None, str]:
    match = DATE_PREFIX_RE.match(line)
    if not match:
        return None, None, line
    return (
        _clean_value(match.group("start")),
        _clean_value(match.group("end")),
        _clean_value(match.group("rest")) or "",
    )


def _remove_date_lines(lines: list[str]) -> list[str]:
    cleaned_lines: list[str] = []
    for line in lines:
        _, _, rest = _split_date_prefix(line)
        if rest:
            cleaned_lines.append(rest)
        elif not DATE_RANGE_RE.search(line):
            cleaned_lines.append(line)
    return cleaned_lines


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
    _, _, header = _split_date_prefix(header)
    header = _strip_bullet(header)
    separators = [r"\bat\b", r"\bchez\b", r"\|", r"@"]
    for separator in separators:
        if re.search(separator, header, flags=re.IGNORECASE):
            parts = re.split(separator, header, maxsplit=1, flags=re.IGNORECASE)
            if len(parts) == 2:
                left = _clean_value(parts[0])
                right = _clean_value(parts[1])
                if left or right:
                    return left, right

    dash_match = re.search(r"\s(?:-|\u2013|\u2014)\s", header)
    if dash_match:
        left, right = re.split(r"\s(?:-|\u2013|\u2014)\s", header, maxsplit=1)
        left = _clean_value(left)
        right = _clean_value(right)
        if _looks_like_job_title(right) and not _looks_like_job_title(left):
            return right, left
        return left, right

    comma_parts = [_clean_value(part) for part in header.split(",")]
    comma_parts = [part for part in comma_parts if part]
    if len(comma_parts) >= 2:
        return comma_parts[0], ", ".join(comma_parts[1:])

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

    blocks = _group_experience_blocks(_normalize_lines(section_text))
    results: list[dict] = []

    for block in blocks:
        content_lines = [line for line in block if line]
        if not content_lines:
            continue

        start_date_text, end_date_text = _parse_date_range(" ".join(content_lines))
        first_line = content_lines[0]
        second_line = content_lines[1] if len(content_lines) > 1 else None
        prefix_start, prefix_end, first_line_without_dates = _split_date_prefix(first_line)
        if prefix_start:
            start_date_text = start_date_text or prefix_start
            end_date_text = end_date_text or prefix_end

        if prefix_start and first_line_without_dates:
            header = first_line_without_dates
            remaining_lines = content_lines[1:]
            company_hint = second_line
        elif DATE_RANGE_RE.search(first_line) and second_line:
            header = second_line
            remaining_lines = content_lines[2:]
            company_hint = content_lines[2] if len(content_lines) > 2 else None
        else:
            header = first_line
            remaining_lines = content_lines[1:]
            company_hint = second_line

        header = _strip_bullet(header)
        if not header:
            continue

        job_title, company_name = _extract_company_and_title(header, company_hint)
        description_lines = [_strip_bullet(line) for line in _remove_date_lines(remaining_lines)]
        description_lines = [line for line in description_lines if _clean_value(line)]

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


def _contains_degree_keyword(value: str | None) -> bool:
    if not value:
        return False
    key = _canonicalize_for_matching(value)
    for keyword in DEGREE_KEYWORDS:
        keyword_key = _canonicalize_for_matching(keyword)
        if re.search(rf"(?<!\w){re.escape(keyword_key)}(?!\w)", key):
            return True
    return False


def _parse_education_header(header: str, second_line: str | None = None) -> tuple[str | None, str | None]:
    _, _, header = _split_date_prefix(header)
    header = _remove_date_ranges(header)
    header = _clean_value(header) or ""
    if not header and second_line:
        header = _remove_date_ranges(second_line)

    dash_match = re.search(r"\s(?:-|\u2013|\u2014)\s", header)
    if dash_match:
        left, right = re.split(r"\s(?:-|\u2013|\u2014)\s", header, maxsplit=1)
        left = _clean_value(left)
        right = _clean_value(right)
        if left and right:
            if _contains_degree_keyword(left):
                return left, right
            if _contains_degree_keyword(right):
                return right, left
            return None, f"{left} - {right}"

    comma_parts = [_clean_value(part) for part in header.split(",")]
    comma_parts = [part for part in comma_parts if part]
    if len(comma_parts) >= 2:
        first = comma_parts[0]
        rest = ", ".join(comma_parts[1:])
        if _contains_degree_keyword(first):
            return first, rest
        if _contains_degree_keyword(rest):
            return rest, first
        return None, header

    if _contains_degree_keyword(header):
        institution = _clean_value(second_line) if second_line and not DATE_RANGE_RE.search(second_line) else None
        return header, institution

    if second_line and _contains_degree_keyword(second_line):
        return _clean_value(second_line), header

    return None, header or None


def extract_educations_from_text(text: str) -> list[dict]:
    normalized_text = normalize_cv_text(text)
    sections = split_cv_into_sections(normalized_text)
    section_text = sections.get("educations", "")
    if not section_text:
        logger.debug("cv_extraction educations=[]")
        return []

    blocks = _group_education_blocks(_normalize_lines(section_text))
    results: list[dict] = []

    for block in blocks:
        content_lines = [line for line in block if line]
        if not content_lines:
            continue

        start_date_text, end_date_text = _parse_date_range(" ".join(content_lines))
        first_line = content_lines[0]
        second_line = content_lines[1] if len(content_lines) > 1 else None
        prefix_start, prefix_end, first_line_without_dates = _split_date_prefix(first_line)
        if prefix_start:
            start_date_text = start_date_text or prefix_start
            end_date_text = end_date_text or prefix_end

        header = first_line_without_dates if prefix_start and first_line_without_dates else first_line
        degree, institution = _parse_education_header(header, second_line)

        description_lines = content_lines[1:]
        if institution and description_lines and _clean_value(description_lines[0]) == institution:
            description_lines = description_lines[1:]
        description_lines = [_strip_bullet(_remove_date_ranges(line)) for line in _remove_date_lines(description_lines)]
        description_lines = [line for line in description_lines if _clean_value(line)]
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


def clear_structured_cv_data(db: Session, user_id: int) -> None:
    db.query(CandidateSkill).filter(CandidateSkill.user_id == user_id).delete(synchronize_session=False)
    db.query(Experience).filter(Experience.user_id == user_id).delete(synchronize_session=False)
    db.query(Education).filter(Education.user_id == user_id).delete(synchronize_session=False)
    db.commit()


def get_parsed_resume_or_raise(db: Session, user_id: int) -> Resume:
    resume = db.query(Resume).filter(Resume.user_id == user_id).first()
    if not resume:
        raise ValueError("Resume not found")
    if resume.parsing_status != "parsed" or not (resume.parsed_text or "").strip():
        raise ValueError("Resume parsed text is not available")
    return resume
