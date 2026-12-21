"""CV quality checks. Reports contain identifiers and diagnostics, never extracted text."""

import hashlib
import re
import unicodedata
from urllib.parse import urlsplit

from pypdf import PdfReader


def excluded_link(url):
    """Only filter resume links. Keep the profile intact for other uses."""
    from backend.settings import settings

    excluded = getattr(settings, "cv_excluded_domains", "") or ""
    try:
        host = (urlsplit(url if "://" in url else "//" + url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    for domain in excluded.lower().split(","):
        domain = domain.strip().strip(".")
        if domain and (host == domain or host.endswith("." + domain)):
            return True
    return False


class InvalidCV(ValueError):
    def __init__(self, report):
        self.report = report
        super().__init__(" ".join(report["errors"]))


def compact(text):
    return re.sub(r"[^\w+#@]", "", unicodedata.normalize("NFKC", text).casefold())


def achievements(cv):
    return [b for g in cv.experiences + cv.projects for b in g.bullets if b.verified]


def evidence(requirements):
    return [
        set(r["evidence_ids"])
        for r in requirements
        if r["kind"] == "mandatory" and r["status"] in ("met", "equivalent") and r.get("evidence_relation") != "education"
    ]


def incomplete(requirements, profile, selected):
    """Recheck multi-bullet requirements together, preserving split clauses and alternatives."""
    from .assessment import Requirement, audit

    rows = []
    for r in requirements:
        if r.get("quote_verified"):
            rows.append(Requirement.model_validate({k: r[k] for k in Requirement.model_fields if k in r}))
    if not any(r.kind == "mandatory" and len(r.evidence_ids) > 1 for r in rows):
        return []
    facts = {b.id: b.text for b in achievements(profile) if b.id in selected}
    checked = audit(rows, [r.quote for r in rows], facts, profile)
    return [
        set(row.evidence_ids)
        for row, result in zip(rows, checked, strict=True)
        if row.kind == "mandatory"
        and len(row.evidence_ids) > 1
        and row.status in ("met", "equivalent")
        and result["status"] not in ("met", "equivalent")
    ]


def optimize(cv, profile, requirements):
    """Restore omitted evidence from the verified source without rewriting facts."""
    selected = {b.id for b in achievements(cv)}
    groups = evidence(requirements)
    available = {b.id: b for b in achievements(profile)}
    for ids in sorted(groups, key=len):
        if ids & selected:
            continue
        options = ids & available.keys()
        if not options:
            raise InvalidCV({"errors": ["Falta evidencia verificada para un requisito crítico."]})
        selected.add(min(options, key=lambda k: (-sum(k in g and not g & selected for g in groups), available[k].priority, k)))
    for missing in incomplete(requirements, profile, selected):
        selected.update(missing & available.keys())
    critical = set().union(*groups)
    relevant = {i for r in requirements for i in r["evidence_ids"]}
    for attr in ("experiences", "projects"):
        blocks = getattr(cv, attr)
        existing = {g.id: g for g in blocks}
        for source in getattr(profile, attr):
            additions = [b for b in source.bullets if b.verified and b.id in selected]
            if not additions:
                continue
            if source.id not in existing:
                blocks.append(source.model_copy(deep=True, update={"bullets": additions}))
            else:
                block = existing[source.id]
                used = {b.id for b in block.bullets}
                block.bullets.extend(b for b in additions if b.id not in used)
        for group in blocks:
            group.bullets.sort(key=lambda b: (b.id not in critical, b.id not in relevant))
        # Preserve reverse-chronological order for work experience; only reorder projects.
        if attr == "projects":
            blocks.sort(key=lambda g: not any(b.id in critical for b in g.bullets))


def removable(cv, requirements, preferred=()):
    bullets = achievements(cv)
    ids = {b.id for b in bullets}
    groups = evidence(requirements)
    options = [b for b in bullets if all(g & (ids - {b.id}) for g in groups)]
    options = [b for b in options if not incomplete(requirements, cv, ids - {b.id})]
    relevant = {i for r in requirements for i in r["evidence_ids"]}
    return (
        max(reversed(options), key=lambda b: (b.id not in relevant, b.id not in preferred, b.priority, len(b.text)), default=None)
        if len(ids) > 1
        else None
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_pdf(path, cv, requirements, *, check_position=False):
    try:
        reader = PdfReader(path)
        if len(reader.pages) != 1:
            raise InvalidCV({"errors": ["El CV debe tener exactamente una página."]})
        text = reader.pages[0].extract_text() or ""
    except InvalidCV:
        raise
    except Exception:
        raise InvalidCV({"errors": ["No se pudo leer el PDF generado."]}) from None
    report = inspect_text(text, cv, requirements)
    if check_position and any(compact(value) not in compact(text) for value in (cv.personal["headline"], cv.summary)):
        report["errors"].append("No se pudo leer el titular o resumen de la especialidad.")
    report["sha256"] = digest(path)
    if report["errors"]:
        raise InvalidCV(report)
    return report


def inspect_text(text, cv, requirements):
    errors, warnings = [], []
    body = compact(text)
    if not body or re.search(r"[\ufffd\x00]|\(cid:\d+\)|Ã[\x80-\xbf]|â€", text):
        errors.append("Texto vacío o con indicios de codificación dañada.")
    if re.search(r"todo_completar|\blorem ipsum\b|\{\{.+?\}\}", text, re.I):
        errors.append("Quedaron marcadores sin completar.")
    email = cv.personal.get("email", "")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or email not in "".join(text.split()):
        errors.append("Correo de contacto inválido o ilegible.")
    for key in ("github", "linkedin", "portfolio"):
        url = cv.links.get(key, "")
        if excluded_link(url):
            continue
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme == "https"
                and parsed.hostname
                and "." in parsed.hostname
                and not parsed.username
                and not re.search(r"\s", url)
                and url[8:] in "".join(text.split())
            )
        except ValueError:
            valid = False
        if not valid:
            errors.append("Enlace inválido o no visible: " + key + ".")
    headings = ["Summary", "Technical skills"]
    if cv.experiences:
        headings.append("Experience")
    if cv.projects:
        headings.append("Selected projects")
    headings.append("Education")
    cursor = 0
    for heading in headings:
        index = body.find(compact(heading), cursor)
        if index < 0:
            errors.append("Secciones ausentes o fuera de orden al extraer el texto.")
            break
        cursor = index + len(compact(heading))
    bullets = achievements(cv)
    visible = set()
    seen = set()
    cursor = 0
    for b in bullets:
        key = compact(b.text)
        if not key or key in seen or (len(key) > 20 and body.count(key) > 1):
            errors.append("Hay logros vacíos o repetidos.")
        seen.add(key)
        index = body.find(key, cursor)
        if index < 0:
            errors.append("Faltan logros o se alteró su orden de lectura.")
        else:
            visible.add(b.id)
            cursor = index + len(key)
        if len(b.text.split()) > 38:
            warnings.append("Acorta el logro " + b.id + ".")
        if re.match(r"^(responsible for|helped|worked on|assisted with)\b", b.text, re.I):
            warnings.append("Precisa tu contribución en " + b.id + ".")
        if re.search(r"\b([a-z]{3,})\s+\1\b|\b(?:has|have) (?:builted|develop|create|implement)\b", b.text, re.I):
            warnings.append("Revisa la redacción en inglés de " + b.id + ".")
    if not visible:
        errors.append("No hay logros verificables legibles.")
    if not any(re.search(r"\d+(?:[.,]\d+)?\s*(?:%|ms\b|users\b|requests\b|hours\b|x\b)", b.text, re.I) for b in bullets):
        warnings.append("Si tienes métricas verificadas, considera mostrar el impacto de un logro.")
    skills = [s for group in cv.skills for s in group.items]
    skill_section = body.partition("technicalskills")[2]
    if cv.experiences:
        skill_section = skill_section.partition("experience")[0]
    elif cv.projects:
        skill_section = skill_section.partition("selectedprojects")[0]
    if not skills or any(compact(s) not in skill_section for s in skills):
        errors.append("No se pudieron leer todas las habilidades seleccionadas.")
    if incomplete(requirements, cv, visible):
        errors.append("Falta parte de la evidencia obligatoria en el PDF.")
    # Preserve legacy unquoted rows, but enforce the same semantic gate for verified citations.
    from .assessment import Requirement, audit

    quoted = [r for r in requirements if r.get("quote_verified") and r.get("quote") and r["kind"] != "contract"]
    rows = [
        Requirement.model_validate({**{"explanation": "", "evidence_ids": []}, **{k: r[k] for k in Requirement.model_fields if k in r}})
        for r in quoted
    ]
    facts = {b.id: b.text for b in bullets if b.id in visible}
    verified = audit(rows, [r.quote for r in rows], facts, cv)
    confirmed = {id(r): v for r, v in zip(quoted, verified, strict=True)}
    matrix = []
    for r in requirements:
        if r["kind"] == "contract":
            continue
        found = sorted(set(r["evidence_ids"]) & visible)
        if r.get("evidence_relation") == "education" and r["status"] in ("met", "equivalent"):
            found = ["education"] if compact(cv.education) and compact(cv.education) in body else []
        critical = r["kind"] == "mandatory"
        if id(r) in confirmed:
            result = confirmed[id(r)]
            found = result["evidence_ids"] if result["status"] in ("met", "equivalent") else []
            if result["status"] in ("met", "equivalent") and result.get("evidence_relation") == "education" and not found:
                found = ["education"]
        if r.get("manual_override"):
            found = []
        if critical and not found:
            errors.append("El CV no cubre todos los requisitos críticos.")
        matrix.append(dict(name=r["name"], critical=critical, ids=found))
    return dict(
        errors=list(dict.fromkeys(errors)),
        warnings=warnings,
        matrix=matrix,
        pages=1,
        words=len(text.split()),
        achievements=len(visible),
        skills=len(skills),
        covered=sum(bool(m["ids"]) for m in matrix),
    )
