import json
from contextlib import closing

import httpx
from fastapi import APIRouter, HTTPException

from backend.ai_usage import measure
from backend.api_dependencies import connect
from backend.ats import Board, Poller
from backend.job_queries import base, detail
from backend.pipeline import final_review, positioning, review
from backend.pipeline import form_questions as forms
from backend.profile import load_profile

router = APIRouter()


@router.get("/jobs/{id}/answer-history")
def previous_answers(id: int):
    with closing(connect()) as db:
        history = db.execute(
            """SELECT id,saved_at,answer_json FROM answer_history
            WHERE job_id=? ORDER BY id DESC""",
            (id,),
        )
        return [dict(id=key, saved_at=stamp, answer=json.loads(raw)) for key, stamp, raw in history]


def editable_job(id, revision=None):
    job = detail(id)
    if (
        job["status"] != "ready_for_review"
        or not job["pdf"]
        or job["availability"] in ("closed", "expired")
        or (revision is not None and revision != job["answers_revision"])
    ):
        raise HTTPException(409, "El CV o la candidatura cambió. Recarga la vacante.")
    return job


@router.post("/jobs/{id}/questions")
async def questions(id: int):
    job = detail(id)
    if job["status"] not in ("scored", "ready_for_review") or job["availability"] in ("closed", "expired"):
        raise HTTPException(409, "La vacante no admite consultar preguntas.")
    try:
        if job["ats"] == "greenhouse":
            with closing(connect()) as db:
                token = db.execute("SELECT board_token FROM companies WHERE id=?", (job["company_id"],)).fetchone()[0]
            board = Board(name=job["company"], ats="greenhouse", board_token=token, active=True)
            async with httpx.AsyncClient(timeout=10) as client:
                response = await Poller(client).questions(board, int(job["external_id"]))
            prompts = forms.detect(
                dict(f, label=q["label"], required=q.get("required", False))
                for q in response["questions"]
                for f in q["fields"]
                if len(q["fields"]) == 1
            )
        elif job["ats"] in ("lever", "ashby"):
            from backend.autofill.runner import scan_questions

            prompts = await scan_questions(job["url"], job["ats"])
        else:
            return []
        with closing(connect()) as db:
            final_review.inventory(db, job, prompts)
        return [{k: v for k, v in p.items() if k != "required"} for p in prompts]
    except Exception:
        raise HTTPException(502, "No se pudo consultar el formulario. Pega la pregunta manualmente.") from None


def answer_context(id, data):
    job = editable_job(id, data.revision)
    public = data.public()
    with closing(connect()) as db:
        row = db.execute("SELECT selected_bullets_json FROM applications WHERE job_id=? AND submitted_at IS NULL", (id,)).fetchone()
    from backend.pipeline.cv_quality import achievements

    profile = load_profile()
    selected = set(json.loads(row[0] or "[]")) if row else set()
    facts = {b.id: b.text for b in achievements(profile) if b.id in selected}
    from backend.pipeline.narrative import fingerprints

    sources = job["analysis"].get("cv_report", {}).get("narrative", {}).get("sources")
    if sources is not None and sources != {k: v for k, v in fingerprints(profile).items() if k in selected}:
        raise HTTPException(409, "Los logros cambiaron. Regenera el CV antes de responder.")
    if not facts:
        raise HTTPException(409, "Regenera el CV para contar con logros verificados.")
    return job, public, profile, facts


@router.post("/jobs/{id}/draft")
async def draft_answer(id: int, data: forms.Question):
    job, public, profile, facts = answer_context(id, data)
    from backend.pipeline.scoring import ask

    try:
        with closing(connect()) as metrics, measure(metrics, id):
            async with httpx.AsyncClient(timeout=90) as client:
                result = await ask(
                    client,
                    forms.FormDraft,
                    positioning.focus_instruction(job["analysis"].get("track"))
                    + "Answer only the supplied question in first person in the specified language and limits. "
                    "Connect one concrete verified action, method and outcome to this role. Respect do_not_claim. "
                    "Use only evidence for candidate facts. Cite supporting IDs in evidence_ids, not in prose. "
                    "Never invent motivations, metrics or skills. If insufficient, list missing_facts and leave draft empty.",
                    job,
                    profile,
                    (data, facts),
                )
    except Exception:
        raise HTTPException(502, "No se pudo generar el borrador. Se conservan tus respuestas.") from None
    editable_job(id, data.revision)
    if result.missing_facts:
        raise HTTPException(422, "Falta evidencia verificada. Completa tu perfil o responde directamente en el portal.")
    checks = forms.checked(result.draft, result.evidence_ids, facts, preview=True)
    return {**public, "draft": result.draft, "evidence_ids": result.evidence_ids, "checks": checks}


@router.post("/jobs/{id}/check-answer")
def check_answer(id: int, data: forms.Answer):
    _, _, _, facts = answer_context(id, data)
    return forms.checked(data.draft, data.evidence_ids, facts, preview=True)


@router.put("/jobs/{id}/answers")
def save_answer(id: int, data: forms.Answer):
    job, public, _, facts = answer_context(id, data)
    forms.checked(data.draft, data.evidence_ids, facts)
    forms.validate_length(data.draft, public)
    report = job["analysis"].get("cv_report") or {}
    answer = dict(
        public, draft=data.draft, evidence_ids=data.evidence_ids, reviewed=True, job_hash=job["content_hash"], cv_hash=report.get("sha256")
    )
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT j.content_hash,j.llm_rationale_json,a.drafted_answers_json"""
            + base
            + """ WHERE j.id=? AND j.status='ready_for_review' AND a.submitted_at IS NULL
            AND coalesce(v.state,'unknown') NOT IN ('closed','expired')""",
            (id,),
        ).fetchone()
        if not row or review.revision(review.revision(row[0], row[1]), row[2]) != data.revision:
            raise HTTPException(409, "Hay otra versión. Recarga la vacante.")
        answers = [a for a in job["answers"] if a["question"] != data.question] + [answer]
        raw = json.dumps(answers)
        db.execute("UPDATE applications SET drafted_answers_json=? WHERE job_id=?", (raw, id))
        return dict(answers=answers, answers_revision=review.revision(job["revision"], raw))
