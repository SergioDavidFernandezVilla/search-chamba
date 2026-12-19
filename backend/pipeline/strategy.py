"""Local, explainable ranking. Never changes eligibility or the technical score."""

import json

from backend.evidence import binding

FIELDS = """,j.content_hash strategy_hash, ch.channel strategy_channel,
    ch.referral strategy_referral, ps.ids strategy_ids, ps.binding strategy_binding"""
JOINS = """ LEFT JOIN job_channels ch ON ch.job_id=j.id
            LEFT JOIN project_selections ps ON ps.job_id=j.id """


def catalog(db):
    # Read only projects linked to open applications. Never load contact records.
    return {
        i: dict(json.loads(payload), id=i)
        for i, payload in db.execute("""
        SELECT DISTINCT p.id,p.payload FROM public_projects p
        JOIN project_selections s JOIN json_each(s.ids) e ON e.value=p.id
        JOIN jobs j ON j.id=s.job_id WHERE j.status='ready_for_review'""")
    }


def evaluate(job, analysis, projects, raw):
    if job["status"] != "ready_for_review":
        return None
    report = analysis.get("cv_report") or {}
    ids = json.loads(job["strategy_ids"] or "[]")
    context = dict(content_hash=job["strategy_hash"], llm_rationale_json=raw)
    stale = bool(ids and (not set(ids) <= projects.keys() or binding(context, projects, ids) != job["strategy_binding"]))
    if (
        analysis.get("decision") != "clear"
        or analysis.get("priority") is None
        or job["availability"] != "active"
        or job["remote_eligible"] not in ("confirmed", "likely")
        or report.get("errors")
        or not report.get("sha256")
        or stale
        or report.get("job_hash", job["strategy_hash"]) != job["strategy_hash"]
    ):
        return dict(review=True, reason="Revisa la selección de proyectos" if stale else "Comprueba vigencia, requisitos y versión del CV")

    visible = set((report.get("narrative") or {}).get("sources", {}))
    if not visible:
        visible = {i for row in report.get("matrix", []) for i in row["ids"]}
    linked = {i for p in ids for i in projects[p]["bullets"] if i in visible}
    requirements = [r for r in analysis.get("requirements") or [] if r["kind"] != "contract"]
    total = matched = shown = supported = 0
    for req in requirements:
        weight = {"mandatory": 3, "preferred": 2, "learnable": 1}.get(req["kind"], 1)
        total += weight
        evidence = set(req.get("evidence_ids", []))
        if not evidence or req["status"] not in ("met", "equivalent"):
            continue
        matched += weight
        if visible & evidence:
            shown += weight
        if linked & evidence:
            supported += weight

    scope = analysis.get("seniority_and_scope_fit")
    if not total or scope is None:
        return dict(review=False, score=None, priority=analysis["priority"], reason="Datos incompletos · se conserva la prioridad base")
    parts = dict(
        requirements=round(45 * matched / total),
        scope=max(0, min(20, scope)),
        cv=round(20 * shown / total),
        projects=round(15 * supported / total),
    )
    score = sum(parts.values())
    channel = job["strategy_channel"]
    access = 5 if job["strategy_referral"] == "confirmed" else 2 if channel in ("recruiter", "inbound") else 0
    location = -3 if job["remote_eligible"] == "likely" else 0
    priority = round(0.6 * analysis["priority"] + 0.4 * score) + access + location
    if location:
        action = "Confirma el trabajo remoto desde tu país"
    elif shown < matched:
        action = "Revisa los logros que faltan en el CV"
    elif supported < shown:
        action = "Vincula proyectos a los logros del CV si tienes evidencia pública"
    elif job["strategy_referral"] == "requested":
        action = "Comprueba el estado de la referencia solicitada"
    else:
        action = "Completa la revisión final"
    signals = []
    if access:
        signals.append("Referencia confirmada" if access == 5 else "Contacto de reclutamiento")
    if supported:
        signals.append("Proyecto con evidencia del CV")
    if analysis.get("freshness") == 10:
        signals.append("Menos de 24 h")
    return dict(
        review=False,
        score=score,
        parts=parts,
        access=access,
        location=location,
        priority=max(0, min(100, priority)),
        reason=" · ".join(signals) or action,
        action=action,
    )
