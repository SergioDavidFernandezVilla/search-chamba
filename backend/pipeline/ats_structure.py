"""Reconstruct fields from document lines before comparing them with profile data."""

import re

from .cv_quality import compact

NAMES = {
    "experience": "roles",
    "work experience": "roles",
    "experiencia": "roles",
    "experiencia laboral": "roles",
    "selected projects": "projects",
    "projects": "projects",
    "proyectos seleccionados": "projects",
    "proyectos": "projects",
    "technical skills": "skills",
    "skills": "skills",
    "habilidades técnicas": "skills",
    "habilidades": "skills",
    "education": "education",
    "educación": "education",
    "education and languages": "education",
    "educación e idiomas": "education",
    "languages": "languages",
    "idiomas": "languages",
    "summary": "summary",
    "perfil profesional": "summary",
    "resumen": "summary",
}


def extract(text):
    fields = {"preamble": [], "roles": [], "skills": [], "education": [], "languages": [], "projects": [], "summary": []}
    section = "preamble"
    for line in text.splitlines():
        line = line.strip().lstrip("•").strip()
        if not line:
            continue
        if line.casefold() in NAMES:
            section = NAMES[line.casefold()]
        else:
            fields[section].append(line)
    roles = []
    for line in fields.pop("roles"):
        parts = [part.strip() for part in line.split("|")]
        if len(parts) == 4 and re.search(r"\b(?:19|20)\d\d\b", parts[2]):
            roles.append(dict(role=parts[0], company=parts[1], dates=parts[2], location=parts[3], content=[]))
        elif len(parts) == 3 and re.search(r"\b(?:19|20)\d\d\b", parts[2]):
            # Legacy format: Company | Role | Dates
            roles.append(dict(company=parts[0], role=parts[1], dates=parts[2], location="", content=[]))
        elif roles:
            roles[-1]["content"].append(line)
    return dict(roles=roles, **{k: " ".join(v) for k, v in fields.items()})


def verify(text, cv):
    parsed = extract(text)
    wrong = []
    preamble = compact(parsed["preamble"])
    if not all(compact(cv.personal[k]) in preamble for k in ("first_name", "last_name", "email")):
        wrong.append("contact")
    phone = (cv.personal.get("phone") or "").strip()
    if phone and "TODO_COMPLETAR" not in phone and compact(phone) not in preamble:
        wrong.append("contact")
    if compact(cv.education) not in compact(parsed["education"]):
        wrong.append("education")
    if any(compact(s) not in compact(parsed["skills"]) for group in cv.skills for s in group.items):
        wrong.append("skills")
    if len(parsed["roles"]) != len(cv.experiences):
        wrong.append("roles")
    for actual, role in zip(parsed["roles"], cv.experiences):
        swapped = (
            not actual.get("location")
            and compact(actual["company"]) == compact(role.role)
            and compact(actual["role"]) == compact(role.company)
        )
        for key in ("company", "role", "dates"):
            if swapped and key in ("company", "role"):
                continue
            if compact(actual[key]) != compact(getattr(role, key)):
                wrong.append(key)
        loc = (getattr(role, "location", "") or "").strip()
        if loc and actual.get("location") and compact(actual["location"]) != compact(loc):
            wrong.append("location")
        if any(compact(b.text) not in compact(" ".join(actual["content"])) for b in role.bullets):
            wrong.append("attribution")
    for project in cv.projects:
        if any(compact(s) not in compact(parsed["projects"]) for s in [project.name, *[b.text for b in project.bullets]]):
            wrong.append("projects")
    return dict(valid=not wrong, issues=sorted(set(wrong)), roles=len(parsed["roles"]))
