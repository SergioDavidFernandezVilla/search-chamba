import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response

from backend import favorites, history, tracking, vacancies
from backend.api_dependencies import connect
from backend.api_runtime import state
from backend.api_schemas import Check, Decision, FavoriteStatus, KeywordOverride, Recovery, SentCV
from backend.ats import Poller
from backend.job_queries import VISIBLE, detail, list_jobs, screen_jobs
from backend.settings import settings as cfg

router = APIRouter()


@router.get("/jobs/{id}/evaluations")
def evaluation_versions(id: int):
    from backend.evaluation_history import comparison

    with closing(connect()) as db:
        try:
            return comparison(db, id)
        except LookupError:
            raise HTTPException(404, "Vacante no encontrada.") from None


@router.get("/evaluation-outcomes")
def evaluation_outcomes(since: str = ""):
    from backend.evaluation_history import outcomes

    with closing(connect()) as db:
        return outcomes(db, since)


@router.get("/jobs")
def jobs(view: Literal["today", "skills", "network"] | None = None):
    return screen_jobs(view) if view else list_jobs()


@router.get("/jobs/{id}/versions")
def versions(id: int):
    with closing(connect()) as db:
        return history.cv_versions(db, id)


@router.get("/jobs/{id}/cv-reports")
def cv_reports(id: int):
    from backend.mcp_cv import reports

    with closing(connect()) as db:
        try:
            return reports(db, id)
        except LookupError:
            raise HTTPException(404, "Vacante no encontrada.") from None


@router.get("/ats-outcomes")
def ats_outcomes():
    from backend.ats_diagnostics import outcomes

    with closing(connect()) as db:
        return outcomes(db)


def _download_name(db, job_id, ext, fallback):
    try:
        from backend.profile import load_profile, resume_filename

        row = db.execute("SELECT title FROM jobs WHERE id=?", (job_id,)).fetchone()
        return resume_filename(load_profile(), row[0] if row else "", ext=ext, fallback=fallback)
    except Exception:
        return f"{fallback}.{ext}"


@router.get("/jobs/{id}/versions/{version}/docx")
def version_docx(id: int, version: int):
    from hashlib import sha256

    with closing(connect()) as db:
        row = db.execute(
            """SELECT d.docx,d.digest FROM ats_documents d JOIN cv_versions v ON d.version_id=v.id
            WHERE v.job_id=? AND v.id=?""",
            (id, version),
        ).fetchone()
        filename = _download_name(db, id, "docx", f"CV-{id}-v{version}") if row else f"CV-{id}-v{version}.docx"
    if not row:
        raise HTTPException(404, "Sin documento Word para esa versión.")
    if sha256(row[0]).hexdigest() != row[1]:
        raise HTTPException(409, "Falló la verificación del documento.")
    return Response(
        row[0],
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Cache-Control": "private, no-store", "Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/jobs/{id}/versions/{version}/pdf")
def version_pdf(id: int, version: int, preview: bool = False):
    with closing(connect()) as db:
        data = history.version_pdf(db, id, version)
        filename = _download_name(db, id, "pdf", f"CV-{id}-v{version}")
    disposition = "inline" if preview else "attachment"
    return Response(
        data,
        media_type="application/pdf",
        headers={"Cache-Control": "private, no-store", "Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


@router.post("/jobs/{id}/versions/{version}/promote")
def promote_version(id: int, version: int):
    from hashlib import sha256
    from pathlib import Path
    from tempfile import NamedTemporaryFile

    from backend import identities
    from backend.pipeline import narrative
    from backend.profile import load_profile

    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo actual.")
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute(
            """SELECT j.id,j.status,j.content_hash,j.llm_rationale_json,coalesce(v.state,'unknown') availability,
               a.submitted_at FROM jobs j LEFT JOIN vacancy_checks v ON v.job_id=j.id
               LEFT JOIN applications a ON a.job_id=j.id WHERE j.id=?""",
            (id,),
        ).fetchone()
        if not job:
            raise HTTPException(404, "Vacante no encontrada.")
        if job["status"] not in ("scored", "ready_for_review") or job["submitted_at"] or job["availability"] in ("closed", "expired"):
            raise HTTPException(409, "Solo puedes promover un CV en vacantes evaluadas, abiertas y sin enviar.")
        ver = db.execute(
            """SELECT v.content_hash,v.pdf_sha256,v.pdf_bytes,r.report,r.revision FROM cv_versions v
               JOIN tailored_cv_reports r ON r.version_id=v.id WHERE v.job_id=? AND v.id=?""",
            (id, version),
        ).fetchone()
        if not ver:
            raise HTTPException(404, "Versión personalizada no encontrada.")
        if ver["content_hash"] != job["content_hash"]:
            raise HTTPException(409, "La vacante cambió desde que se generó esta versión.")
        if sha256(ver["pdf_bytes"]).hexdigest() != ver["pdf_sha256"]:
            raise HTTPException(409, "Falló la verificación de integridad del PDF.")
        report = json.loads(ver["report"])
        ats = report.get("ats") or {}
        if ats.get("document_pass") is False:
            raise HTTPException(409, "La versión no superó la validación documental.")
        profile = load_profile()
        from backend.mcp_cv import _resolve_email
        from backend.mcp_cv import revision as cv_revision
        from backend.mcp_cv_reports import revisions

        full_before = db.execute("SELECT * FROM jobs WHERE id=?", (id,)).fetchone()
        old_rev = ver["revision"]
        if old_rev not in revisions(dict(full_before), _resolve_email(db, id, profile.model_copy(deep=True))):
            raise HTTPException(409, "Cambió el perfil o la evaluación. Regenera el CV antes de promoverlo.")
        bullet_ids = list(report.get("bullet_ids") or [])
        fps = narrative.fingerprints(profile)
        if not bullet_ids or not set(bullet_ids) <= fps.keys():
            raise HTTPException(409, "Cambió el perfil maestro. Regenera esta versión antes de promoverla.")
        cv_email = identities.resolve(db, id, profile.personal.get("email", ""))["cv"]
        analysis = json.loads(job["llm_rationale_json"] or "{}")
        selected = set(bullet_ids)
        matrix = [
            dict(
                name=r["name"],
                critical=r["kind"] == "mandatory",
                ids=["education"]
                if r.get("evidence_relation") == "education" and r["status"] in ("met", "equivalent")
                else sorted(set(r.get("evidence_ids") or []) & selected),
            )
            for r in analysis.get("requirements") or []
            if r["kind"] != "contract"
        ]
        analysis["cv_report"] = dict(
            source="mcp",
            version=version,
            pages=1,
            sha256=ver["pdf_sha256"],
            errors=[],
            warnings=[],
            job_hash=job["content_hash"],
            contact_hash=identities.stamp(cv_email),
            achievements=len(bullet_ids),
            skills=len(report.get("skills") or []),
            covered=sum(bool(m["ids"]) for m in matrix),
            matrix=matrix,
            narrative=dict(sources={k: fps[k] for k in bullet_ids}, scores={}, total=None, changes={}, suggestions=[]),
        )
        cfg.resumes_output_dir.mkdir(parents=True, exist_ok=True)
        target = cfg.resumes_output_dir / f"{id}.pdf"
        db.execute(
            """INSERT INTO applications(job_id,selected_bullets_json,resume_pdf_path) VALUES(?,?,?)
               ON CONFLICT(job_id) DO UPDATE SET selected_bullets_json=excluded.selected_bullets_json,
               resume_pdf_path=excluded.resume_pdf_path""",
            (id, json.dumps(bullet_ids), str(target)),
        )
        db.execute(
            "UPDATE jobs SET status='ready_for_review',llm_rationale_json=? WHERE id=?",
            (json.dumps(analysis), id),
        )
        full_after = db.execute("SELECT * FROM jobs WHERE id=?", (id,)).fetchone()
        new_rev = cv_revision(dict(full_after), _resolve_email(db, id, profile.model_copy(deep=True)))
        db.execute(
            "UPDATE tailored_cv_reports SET revision=? WHERE version_id=? AND revision=?",
            (new_rev, version, old_rev),
        )
        previous = target.read_bytes() if target.exists() else None
        with NamedTemporaryFile(dir=cfg.resumes_output_dir, delete=False, suffix=".tmp") as tmp:
            staged = Path(tmp.name)
        try:
            staged.write_bytes(ver["pdf_bytes"])
            staged.replace(target)
            try:
                db.commit()
            except Exception:
                if previous is None:
                    target.unlink(missing_ok=True)
                else:
                    staged.write_bytes(previous)
                    staged.replace(target)
                raise
        finally:
            staged.unlink(missing_ok=True)
    return detail(id)


@router.post("/jobs/{id}/versions/{version}/sent")
def mark_version_sent(id: int, version: int, body: SentCV):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        valid = db.execute(
            """SELECT v.id FROM cv_versions v JOIN ats_documents d ON v.id=d.version_id
               JOIN applications a ON a.job_id=v.job_id JOIN jobs j ON j.id=v.job_id
               WHERE v.id=? AND v.job_id=? AND j.status='submitted'""",
            (version, id),
        ).fetchone()
        if not valid:
            raise HTTPException(409, "Marca primero la vacante como enviada y verifica que la versión exista.")
        db.execute(
            "INSERT OR REPLACE INTO ats_outcomes(job_id,version_id,format) VALUES(?,?,?)",
            (id, version, body.format),
        )
    return {"changed": True, "version": version, "format": body.format}


@router.put("/jobs/{id}/keyword-overrides")
def set_keyword_override(id: int, body: KeywordOverride):
    from backend.pipeline.ats_keywords import canonical

    key = canonical(body.term)
    if not key:
        raise HTTPException(422, "Término inválido.")
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT status,llm_rationale_json FROM jobs WHERE id=? AND status IN ('scored','ready_for_review')",
            (id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Vacante evaluada no encontrada.")
        analysis = json.loads(row[1] or "{}")
        overrides = dict(analysis.get("keyword_overrides") or {})
        if body.kind == "reset":
            overrides.pop(key, None)
        else:
            overrides[key] = body.kind
        if overrides:
            analysis["keyword_overrides"] = overrides
        else:
            analysis.pop("keyword_overrides", None)
        db.execute("UPDATE jobs SET llm_rationale_json=? WHERE id=?", (json.dumps(analysis), id))
    return {"keyword_overrides": overrides}


@router.get("/queue")
def queue(
    page: int = Query(1, ge=1, le=100000000),
    size: int = Query(30, ge=1, le=100),
    status: str = "all",
    ats: str = "",
    region: str = "",
    tier: str = "",
    decision: str = "",
    q: str = "",
    minimum: int = Query(0, ge=0, le=100),
    focus: int | None = None,
    saved_only: bool = False,
):
    return list_jobs(page, size, status, ats, region, tier, decision, q, minimum, focus, saved_only)


@router.put("/jobs/{id}/favorite", response_model=FavoriteStatus)
def favorite(id: int, saved: bool):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM jobs j JOIN companies c ON c.id=j.company_id WHERE " + VISIBLE + " AND j.id=?", (id,)).fetchone():
            raise HTTPException(404, "Vacante no disponible")
        return {"changed": favorites.set_saved(db, id, saved), "saved": saved}


@router.get("/jobs/{id}")
def job(id: int):
    return detail(id)


@router.get("/jobs/{id}/pdf")
def pdf(id: int):
    with closing(connect()) as db:
        if history.snapshot(db, id):
            filename = _download_name(db, id, "pdf", f"CV-{id}")
            return Response(
                history.original_pdf(db, id),
                media_type="application/pdf",
                headers={"Content-Disposition": f'inline; filename="{filename}"'},
            )
        filename = _download_name(db, id, "pdf", f"CV-{id}")
    if not detail(id)["pdf"]:
        raise HTTPException(404, "CV no disponible")
    return FileResponse(
        cfg.resumes_output_dir / f"{id}.pdf", media_type="application/pdf", filename=filename, content_disposition_type="inline"
    )


@router.put("/jobs/{id}")
async def decide(id: int, body: Decision):
    with closing(connect()) as db, db:
        tracking.decide_job(db, id, body.status, body.notes, cfg.resumes_output_dir, cfg.min_match_score)
    return {"status": body.status}


@router.post("/jobs/{id}/reevaluate")
def reevaluate(id: int):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo actual.")
    from backend.maintenance import archive

    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        from backend.pipeline.assessment import outdated

        row = db.execute("SELECT llm_rationale_json FROM jobs WHERE id=?", (id,)).fetchone()
        if row and outdated(json.loads(row[0] or "{}")):
            raise HTTPException(409, "Usa Diagnóstico para reevaluar con límite de gasto.")
        archive(db, id, "manual")
        changed = db.execute(
            """UPDATE jobs SET status='new', match_score=NULL,
            remote_eligible=NULL, llm_rationale_json=NULL
            WHERE id=? AND status IN ('scored','ready_for_review')""",
            (id,),
        )
        if not changed.rowcount:
            raise HTTPException(409, "Solo se pueden reevaluar vacantes evaluadas o listas.")
    return {"status": "new"}


@router.get("/discards")
def discards():
    with closing(connect()) as db:
        return vacancies.audit(db)


@router.post("/jobs/{id}/restore")
def restore(id: int, body: Recovery):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo.")
    with closing(connect()) as db, db:
        vacancies.recover(db, id, body.content_hash, body.reason)
    return {"status": "new"}


@router.post("/jobs/{id}/revalidate")
async def revalidate(id: int, body: Check):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo.")
    with closing(connect()) as db:
        if body.action != "check":
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM jobs WHERE id=? AND status NOT IN ('submitted','skipped')", (id,)).fetchone():
                    raise HTTPException(409, "La vacante no admite cambios.")
                vacancies.observe(db, id, body.action, datetime.now(UTC), manual=True)
                return vacancies.availability(db, id)
        async with httpx.AsyncClient(timeout=25) as client:
            return await vacancies.check(db, id, Poller(client))
