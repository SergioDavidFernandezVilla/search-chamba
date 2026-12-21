"""Revalidate the effective PDF against selected verified evidence and current requirements."""

import json
from copy import deepcopy
from io import BytesIO

from pypdf import PdfReader

from . import narrative
from .assessment import Requirement, audit
from .cv_quality import achievements, compact
from .ghost_filter import clean
from .privacy import redact, sensitive_names


def local_wording(profile, selected, packet=None, local_achievements=None):
    """Use local exact wording; recover legacy redacted originals only when unambiguous."""
    if local_achievements is None and packet is None:
        return {}
    lines = local_achievements if local_achievements is not None else json.loads(packet)["achievements"]
    if not isinstance(lines, list) or len(lines) != len(selected) or not all(isinstance(v, str) for v in lines):
        raise ValueError("Invalid packet")
    originals = {b.id: b.text for b in achievements(profile)}
    names = sensitive_names(profile)
    if local_achievements is None:
        lines = [
            originals[key] if key in originals and redact(originals[key], names) == line else line
            for key, line in zip(selected, lines, strict=True)
        ]
    return dict(zip(selected, lines, strict=True))


def check_pdf(pdf, job, requirements, profile, selected, *, packet=None, local_achievements=None):
    required = [r for r in requirements if r["kind"] == "mandatory"]
    missing = [r["name"] for r in required]
    try:
        reader = PdfReader(BytesIO(pdf))
        if len(reader.pages) != 1:
            raise ValueError("Invalid page count")
        text = reader.pages[0].extract_text() or ""
        body = compact(text)
        if not body or "\ufffd" in text or "\x00" in text:
            raise ValueError("Unreadable text")
        rendered = local_wording(profile, selected, packet, local_achievements)
    except Exception:
        # Parsing untrusted PDF/JSON may raise different library exceptions.
        return dict(
            errors=["No se pudo validar el texto del PDF."] + [f"Requisito obligatorio sin acreditar: {name}" for name in missing],
            missing=missing,
            matrix=[],
        )

    selected = set(selected)
    originals = {b.id: b.text for b in achievements(profile) if b.id in selected}
    cv = deepcopy(profile)
    narrative.polish(cv)
    visible = {}
    for block in cv.experiences + cv.projects:
        if getattr(block, "confidential", False):
            block.bullets = []
            continue
        for bullet in block.bullets:
            if bullet.id not in originals:
                continue
            # Stored MCP wording is authoritative. Legacy LaTeX can have
            # conservative editorial edits; verify either variant in the PDF.
            candidates = [rendered[bullet.id]] if bullet.id in rendered else [bullet.text, originals[bullet.id]]
            for candidate in candidates:
                if compact(candidate) and compact(candidate) in body:
                    visible[bullet.id] = candidate
                    bullet.text = candidate
                    break
        block.bullets = [b for b in block.bullets if b.id in visible]
    cv.experiences = [
        b for b in cv.experiences if b.bullets and all(compact(v) in body for v in (getattr(b, "role", ""), getattr(b, "dates", "")))
    ]
    cv.projects = [b for b in cv.projects if b.bullets]
    education = getattr(profile, "education", "")
    cv.education = education if compact(education) and compact(education) in body else ""
    sources = [clean(job.get(k)) for k in ("title", "location", "description")]
    # Recheck actual quoted requirements jointly, including multi-bullet clauses.
    quoted = [r for r in requirements if r.get("quote") and r["kind"] != "contract"]
    rows = [
        Requirement.model_validate({**{"explanation": "", "evidence_ids": []}, **{k: r[k] for k in Requirement.model_fields if k in r}})
        for r in quoted
    ]
    confirmed = audit(rows, sources, visible, cv) if rows else []
    original_checked = audit(rows, sources, originals, profile) if rows else []
    verdicts = {id(r): (before, after) for r, before, after in zip(quoted, original_checked, confirmed, strict=True)}
    matrix = []
    errors = []
    if not visible:
        errors.append("No se encontraron logros seleccionados y verificables en el PDF.")
    missing = []
    for r in requirements:
        if r["kind"] == "contract":
            continue
        ids = sorted(set(r.get("evidence_ids") or []) & visible.keys())
        if id(r) in verdicts:
            before, after = verdicts[id(r)]
            proved = all(v["quote_verified"] and v["status"] in ("met", "equivalent") for v in (before, after))
            ids = after["evidence_ids"] if proved else []
            if proved and after.get("evidence_relation") == "education" and not ids:
                ids = ["education"]
        else:
            ids = [
                k
                for k in ids
                if r.get("quote_verified") is not False
                and r["status"] in ("met", "equivalent")
                and compact(originals[k]) == compact(visible[k])
            ]
        critical = r["kind"] == "mandatory"
        if critical and not ids:
            missing.append(r["name"])
        matrix.append(dict(name=r["name"], critical=critical, ids=ids))
    errors.extend(f"Requisito obligatorio sin acreditar en el PDF: {name}" for name in missing)
    return dict(errors=errors, missing=missing, matrix=matrix)


def validate_ready(job, analysis, profile, threshold, pdf, selected, *, packet=None, local_achievements=None):
    """Shared current-evaluation and actual-document gate for both readiness paths."""
    from backend.dynamic import fingerprint

    from .assessment import assessment, outdated

    errors, warnings = [], []
    try:
        revision = fingerprint(profile)
    except (ValueError, TypeError, AttributeError):
        revision = None
    if revision is None or outdated(analysis, revision):
        errors.append("Cambió el perfil profesional o la evaluación. Reevalúa la vacante antes de continuar.")
    if not job["active"] or job["duplicate_of"] or job["sent_copy"]:
        errors.append("La empresa está inactiva o existe una candidatura duplicada.")
    if job["availability"] in ("closed", "expired"):
        errors.append("Vacante cerrada o vencida. Revalida su vigencia.")
    elif job["availability"] != "active":
        warnings.append("Vigencia pendiente. Se comprobará al abrir el portal.")
    if job["remote_eligible"] not in ("confirmed", "likely") or (job["match_score"] or 0) < threshold:
        errors.append("Revisa la elegibilidad geográfica y el umbral de afinidad.")
    elif job["remote_eligible"] == "likely":
        warnings.append("Confirma que el puesto admite trabajo desde México.")
    decision = assessment(analysis)
    if decision["decision"] != "clear":
        errors.append(
            "Resuelve los requisitos críticos o contractuales en Análisis: " + ", ".join(decision["blockers"] + decision["pending"])
        )
    matrix = []
    if pdf is None:
        errors.append("Regenera el PDF de una página y valida su contenido.")
    else:
        try:
            document = check_pdf(
                pdf, job, analysis.get("requirements") or [], profile, selected, packet=packet, local_achievements=local_achievements
            )
            errors.extend(document["errors"])
            matrix = document["matrix"]
        except (ValueError, KeyError, TypeError, AttributeError):
            errors.append("No se pudo validar el texto del PDF.")
    return dict(errors=errors, warnings=warnings, matrix=matrix)
