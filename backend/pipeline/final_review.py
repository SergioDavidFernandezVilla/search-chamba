"""Local preflight. Reports expose diagnostics and counts, never profile or answer text."""

import hashlib
import json
import re

from fastapi import HTTPException
from pydantic import ValidationError

from . import claims
from . import form_questions as forms
from .assessment import assessment
from .cv_quality import achievements, digest, incomplete
from .document_review import check_pdf
from .narrative import fingerprints


def key(text):
    return hashlib.sha256(" ".join(text.casefold().split()).encode()).hexdigest()


def inventory(db, job, prompts):
    from backend.ats_diagnostics import risk

    limits = {
        key(p["question"]): {**{k: p.get(k) for k in ("max_length", "word_limit", "required")}, "risk": risk(p["question"])}
        for p in prompts
    }
    with db:
        db.execute(
            """INSERT OR REPLACE INTO form_inventory(job_id,content_hash,questions_json)
            SELECT id,content_hash,? FROM jobs WHERE id=? AND content_hash=? AND status IN ('scored','ready_for_review')""",
            (json.dumps(limits), job["id"], job["content_hash"]),
        )


def terms(text):
    return {w for w in re.findall(r"[\w+#]+", text.casefold()) if len(w) > 3} - {
        "with",
        "from",
        "this",
        "have",
        "that",
        "your",
        "para",
        "como",
        "esta",
        "trabajo",
        "using",
        "used",
    }


def check_answer(answer, facts, limits, job, errors, warnings, index):
    label = f"Respuesta {index} · "
    if answer.get("reviewed") is not True:
        warnings.append(label + "Borrador anterior sin revisar. Reemplázalo o déjalo fuera del envío.")
        return
    try:
        saved = forms.Answer.model_validate({k: v for k, v in answer.items() if k in forms.Answer.model_fields} | {"revision": ""})
        bounds = saved.public()
        for field in ("max_length", "word_limit"):
            if limits.get(field):
                bounds[field] = min(bounds[field] or limits[field], limits[field])
        forms.validate_length(saved.draft, bounds)
        checks = forms.checked(saved.draft, saved.evidence_ids, facts, preview=True)
        errors.extend(label + s for s in checks["errors"])
        warnings.extend(label + s for s in checks["warnings"])
    except (ValidationError, HTTPException) as exc:
        errors.append(label + (exc.detail if isinstance(exc, HTTPException) else "Revisa los campos guardados."))
        return
    if re.search(r"\b(TODO|TBD|FIXME|XXX|lorem ipsum)\b|\{\{.+?\}\}|\[(company|empresa|name|nombre|role|puesto)\]", saved.draft, re.I):
        errors.append(label + "Sustituye los marcadores pendientes.")
    proof = " ".join(facts[i] for i in saved.evidence_ids)
    role = " ".join([job["name"], job["title"], job["description"]])
    target = re.search(
        r"(?:\bjoin(?:ing)?|\bwork(?:ing)? (?:at|for)|\bunirme a|\btrabajar (?:en|para))\s+([A-ZÁÉÍÓÚÑ][\w.-]+)", saved.draft
    )
    if target and target[1].rstrip(".").casefold() not in job["name"].casefold():
        warnings.append(label + "Verifica que la empresa mencionada sea la de esta vacante.")
    for metric in ("latency", "latencia", "costs?", "costos?", "errors?", "errores", "throughput"):
        up = rf"\b(increased|raised|aumenté|incrementé)\b.{{0,22}}\b{metric}\b"
        down = rf"\b(reduced|decreased|lowered|reduje|disminuí)\b.{{0,22}}\b{metric}\b"
        if any(re.search(a, saved.draft, re.I) and re.search(b, proof, re.I) for a, b in [(up, down), (down, up)]):
            warnings.append(label + "El sentido del cambio parece opuesto al del CV. Verifica el resultado.")
            break
    if not terms(proof) & terms(saved.draft):
        warnings.append(label + "Comprueba la relación con los logros citados, especialmente si tradujiste el texto.")
    if not terms(saved.draft) & terms(role + " " + saved.question):
        warnings.append(label + "Conecta el ejemplo con la pregunta y el puesto.")
    other = r"\b(the|with|and|my|built|using)\b" if saved.language == "es" else r"\b(el|con|para|una|que|mi)\b"
    if len(re.findall(other, saved.draft, re.I)) >= 3:
        warnings.append(label + "Revisa que el idioma coincida con el elegido.")


def inspect(db, job_id, folder, profile, threshold):
    row = db.execute(
        """SELECT j.id,j.title,j.description,j.location,j.url,j.content_hash,j.status,j.match_score,
        j.remote_eligible,j.llm_rationale_json,c.name,c.ats,c.active,j.duplicate_of,
        EXISTS(SELECT 1 FROM jobs s WHERE s.duplicate_of=j.id AND s.status='submitted') sent_copy,
        a.resume_pdf_path,a.selected_bullets_json,
        a.drafted_answers_json,coalesce(v.state,'unknown') availability,f.questions_json
        FROM jobs j JOIN companies c ON c.id=j.company_id
        LEFT JOIN applications a ON a.job_id=j.id LEFT JOIN vacancy_checks v ON v.job_id=j.id
        LEFT JOIN form_inventory f ON f.job_id=j.id AND f.content_hash=j.content_hash WHERE j.id=?""",
        (job_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Vacante no encontrada")
    if row["status"] != "ready_for_review":
        raise HTTPException(409, "La candidatura ya no está lista para revisión.")
    errors, warnings = [], []
    analysis = json.loads(row["llm_rationale_json"] or "{}")
    report = analysis.get("cv_report") or {}
    if analysis.get("profile_revision"):
        from backend.dynamic import fingerprint

        if analysis["profile_revision"] != fingerprint(profile):
            errors.append("Cambió el perfil profesional. Reevalúa la vacante antes de continuar.")
    selected = set(json.loads(row["selected_bullets_json"] or "[]"))
    answers = json.loads(row["drafted_answers_json"] or "[]")
    prompts = json.loads(row["questions_json"] or "{}")
    if not row["active"] or row["duplicate_of"] or row["sent_copy"]:
        errors.append("La empresa está inactiva o existe una candidatura duplicada.")
    if report.get("job_hash", row["content_hash"]) != row["content_hash"]:
        errors.append("La descripción cambió desde la generación del CV. Reevalúa la vacante.")
    elif not report.get("job_hash"):
        warnings.append("CV anterior sin vínculo de versión. Contrasta el anuncio original.")
    if row["availability"] in ("closed", "expired"):
        errors.append("Vacante cerrada o vencida. Revalida su vigencia.")
    elif row["availability"] != "active":
        warnings.append("Vigencia pendiente. Se comprobará al abrir el portal.")
    if row["remote_eligible"] not in ("confirmed", "likely") or (row["match_score"] or 0) < threshold:
        errors.append("Revisa la elegibilidad geográfica y el umbral de afinidad.")
    elif row["remote_eligible"] == "likely":
        warnings.append("Confirma que el puesto admite trabajo desde México.")
    if assessment(analysis)["decision"] != "clear":
        errors.append("Resuelve los requisitos críticos o contractuales en Análisis.")
    pdf = folder / f"{job_id}.pdf"
    if (
        str(pdf) != row["resume_pdf_path"]
        or not pdf.is_file()
        or digest(pdf) != report.get("sha256")
        or report.get("errors")
        or report.get("pages") != 1
    ):
        errors.append("Regenera el PDF de una página y valida su contenido.")
    if pdf.is_file():
        packet = None
        if report.get("version"):
            stored = db.execute(
                """SELECT d.packet FROM ats_documents d JOIN cv_versions v ON v.id=d.version_id
                WHERE v.job_id=? AND v.id=?""",
                (job_id, report["version"]),
            ).fetchone()
            packet = stored[0] if stored else None
        try:
            document = check_pdf(
                pdf.read_bytes(),
                dict(row),
                analysis.get("requirements", []),
                profile,
                json.loads(row["selected_bullets_json"] or "[]"),
                packet=packet,
            )
            errors.extend(document["errors"])
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            errors.append("No se pudo validar el texto del PDF.")
    position = report.get("positioning") or {}
    story = position.get("story") or {}
    if story and (
        story.get("mode") != analysis.get("narrative_mode", "auto")
        or (story.get("lead") and story["lead"] not in position.get("proof", {}).values())
    ):
        errors.append("La narrativa no coincide con el enfoque o el logro principal. Regenera el CV.")
    if position and (position.get("track") != analysis.get("track") or not set(position.get("proof", {}).values()) <= selected):
        errors.append("La especialidad o sus evidencias no coinciden con el CV.")
    for req in analysis.get("requirements", []):
        if (
            req["kind"] == "mandatory"
            and req.get("evidence_relation") != "education"
            and not selected.intersection(req.get("evidence_ids", []))
        ):
            errors.append("Falta evidencia en el CV para un requisito obligatorio.")
            break
    facts = {b.id: b.text for b in achievements(profile) if b.id in selected}
    if incomplete(analysis.get("requirements", []), profile, selected):
        errors.append("El CV solo acredita parte de un requisito obligatorio.")
    if position:
        summary = claims.presentation(position, facts)
        errors.extend("Resumen · " + s for s in summary["errors"])
        warnings.extend("Resumen · " + s for s in summary["warnings"])
    sources = {k: v for k, v in fingerprints(profile).items() if k in selected}
    if not selected or set(facts) != selected or sources != (report.get("narrative") or {}).get("sources"):
        errors.append("Regenera el CV. Faltan logros verificados o cambió su texto.")
    seen, texts = set(), set()
    for i, a in enumerate(answers, 1):
        if a.get("job_hash", row["content_hash"]) != row["content_hash"] or a.get("cv_hash", report.get("sha256")) != report.get("sha256"):
            errors.append(f"Respuesta {i} · Revisa y guarda de nuevo para la vacante y el PDF actuales.")
        q = key(a["question"])
        text = key(a["draft"])
        if q in seen:
            errors.append(f"Respuesta {i} · Pregunta duplicada. Conserva una versión.")
        if text in texts:
            warnings.append(f"Respuesta {i} · Texto repetido. Personaliza el ejemplo.")
        if prompts and q not in prompts:
            warnings.append(f"Respuesta {i} · Comprueba que la pregunta siga en el portal.")
        check_answer(a, facts, prompts.get(q, {}), row, errors, warnings, i)
        texts.add(text)
        if a.get("reviewed") is True:
            seen.add(q)
    if not prompts:
        warnings.append("Sin inventario de preguntas. Compara manualmente con el formulario completo.")
    for i, (q, p) in enumerate(prompts.items(), 1):
        if q not in seen:
            kind = "obligatoria " if p.get("required") else ""
            warnings.append(f"Pregunta {kind}{i} sin respuesta revisada. Complétala en el portal si corresponde.")
    # Revalidation may promote unknown to active without changing the application.
    version = {k: row[k] for k in row.keys() if k != "availability"}
    from backend.evidence import selection

    projects, stale = selection(db, job_id)
    if stale:
        errors.append("Cambió la evidencia pública. Confirma o limpia la selección en Proyectos.")
    for project in projects:
        audit = claims.audit(project["contribution"], {i: facts[i] for i in project["proof"] if i in facts})
        warnings.extend(project["title"] + " · " + s for s in audit["errors"] + audit["warnings"])
        if not project["proof"]:
            warnings.append(project["title"] + " · Sin logro vinculado al CV. Verifica tu contribución.")
    from backend.identities import resolve, stamp

    personal_email = getattr(profile, "personal", {}).get("email", "")
    emails = resolve(db, job_id, personal_email)
    if report.get("contact_hash", stamp(personal_email)) != stamp(emails["cv"]):
        errors.append("Cambió el correo del CV. Regenera el PDF antes de continuar.")
    if emails["cv"] != emails["form"]:
        warnings.append("Los correos del CV y del formulario son distintos. Comprueba la selección.")
    revision = hashlib.sha256(json.dumps([version, sources, projects, emails], sort_keys=True).encode()).hexdigest()
    return dict(
        errors=errors,
        warnings=warnings,
        revision=revision,
        reviewed=len(seen),
        detected=len(prompts),
        matched=len(seen.intersection(prompts)),
        achievements=len(facts),
        projects=[p["title"] for p in projects],
    )


def require(report, revision):
    if report["errors"] or not revision or report["revision"] != revision:
        raise HTTPException(409, "Repite la revisión final y corrige los errores antes de abrir el portal.")
