"""Revalidate the effective PDF against selected verified evidence and current requirements."""

import json
from copy import deepcopy
from io import BytesIO

from pypdf import PdfReader

from . import narrative
from .assessment import Requirement, audit
from .cv_quality import achievements, compact
from .ghost_filter import clean


def check_pdf(pdf, job, requirements, profile, selected, *, packet=None):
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
        rendered = {}
        if packet is not None:
            lines = json.loads(packet)["achievements"]
            if not isinstance(lines, list) or len(lines) != len(selected) or not all(isinstance(v, str) for v in lines):
                raise ValueError("Invalid packet")
            rendered = dict(zip(selected, lines, strict=True))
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
