import sqlite3
from contextlib import closing

from fastapi import APIRouter, HTTPException
from yaml import YAMLError

from backend import evidence
from backend.api_dependencies import connect
from backend.api_runtime import state
from backend.job_queries import preflight
from backend.pipeline import positioning, review
from backend.profile import load_profile

router = APIRouter()
evidence_router = APIRouter()


@router.put("/jobs/{id}/positioning")
def change_position(id: int, body: positioning.Choice):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo actual.")
    with closing(connect()) as db, db:
        return positioning.choose(db, id, body)


@router.get("/jobs/{id}/review")
def review_log(id: int):
    with closing(connect()) as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT name, previous_status, decision, reason,
            reviewed_at, evidence_id FROM requirement_reviews WHERE job_id=? ORDER BY id DESC""",
                (id,),
            )
        ]


@router.post("/jobs/{id}/review")
def review_requirement(id: int, body: review.Review):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo actual.")
    from backend.dynamic import fingerprint

    try:
        profile = load_profile() if callable(load_profile) else None
        profile_revision = fingerprint(profile) if profile is not None else None
    except (OSError, ValueError, TypeError, AttributeError, YAMLError, sqlite3.Error):
        profile = None
        profile_revision = None
    if profile is None or profile_revision is None:
        raise HTTPException(409, "No se pudo verificar el perfil vigente. Reevalúa antes de revisar requisitos.")
    verified: dict[str, str] = {}
    if body.decision == "met" and body.evidence_id.strip():
        verified = {
            b.id: b.text
            for g in profile.experiences + profile.projects
            if not getattr(g, "confidential", False)
            for b in g.bullets
            if b.verified
        }
    with closing(connect()) as db, db:
        return review.resolve(db, id, body, verified, profile_revision)


@evidence_router.get("/jobs/{id}/evidence")
def project_evidence(id: int):
    with closing(connect()) as db:
        db.execute("BEGIN")
        return evidence.view(db, id)


@evidence_router.put("/jobs/{id}/evidence")
def edit_evidence(id: int, body: evidence.Mutation):
    with closing(connect()) as db, db:
        return evidence.change(db, id, body)


evidence_router.post("/jobs/{id}/final-review")(preflight)


@evidence_router.post("/jobs/{id}/recommendations")
def recommendations(id: int):
    import json

    from backend import dynamic
    from backend.settings import settings

    with closing(connect()) as db:
        row = db.execute("SELECT title,description,llm_rationale_json FROM jobs WHERE id=?", (id,)).fetchone()
    if not row:
        raise HTTPException(404, "Vacante desconocida.")
    analysis = json.loads(row["llm_rationale_json"] or "{}")
    return dynamic.ranking(
        load_profile(), dict(row), analysis.get("requirements") or [], analysis.get("track"), dynamic.inventory(settings)
    )
