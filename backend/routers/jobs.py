from typing import Literal
import json
from contextlib import closing
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response

from backend import favorites, history, tracking, vacancies
from backend.api_dependencies import connect
from backend.api_runtime import state
from backend.api_schemas import Check, Decision, Recovery
from backend.ats import Poller
from backend.job_queries import VISIBLE, detail, list_jobs, screen_jobs
from backend.settings import settings as cfg


router = APIRouter()


@router.get("/jobs")
def jobs(view: Literal["today","skills","network"] | None = None):
    return screen_jobs(view) if view else list_jobs()


@router.get("/jobs/{id}/versions")
def versions(id:int):
    with closing(connect()) as db:
        return history.cv_versions(db,id)


@router.get("/jobs/{id}/versions/{version}/pdf")
def version_pdf(id:int,version:int):
    with closing(connect()) as db:
        data = history.version_pdf(db,id,version)
    return Response(data,media_type="application/pdf",
                    headers={"Content-Disposition":f'attachment; filename="CV-{id}-v{version}.pdf"'})


@router.get("/queue")
def queue(page: int = Query(1, ge=1, le=100000000), size: int = Query(30, ge=1, le=100),
          status: str = "all", ats: str = "", region: str = "", tier: str = "",
          decision: str = "", q: str = "", minimum: int = Query(0, ge=0, le=100),
          focus: int | None = None, saved_only: bool = False):
    return list_jobs(page, size, status, ats, region, tier, decision, q, minimum, focus, saved_only)


@router.put("/jobs/{id}/favorite")
def favorite(id: int, saved: bool):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM jobs j JOIN companies c ON c.id=j.company_id WHERE "
                          + VISIBLE + " AND j.id=?", (id,)).fetchone():
            raise HTTPException(404, "Vacante no disponible")
        return {"changed": favorites.set_saved(db, id, saved), "saved": saved}


@router.get("/jobs/{id}")
def job(id:int):
    return detail(id)


@router.get("/jobs/{id}/pdf")
def pdf(id:int):
    with closing(connect()) as db:
        if history.snapshot(db,id):
            return Response(history.original_pdf(db,id), media_type="application/pdf")
    if not detail(id)["pdf"]:
        raise HTTPException(404,"CV no disponible")
    return FileResponse(cfg.resumes_output_dir/f"{id}.pdf", media_type="application/pdf")


@router.put("/jobs/{id}")
async def decide(id:int, body:Decision):
    with closing(connect()) as db, db:
        tracking.decide_job(db, id, body.status, body.notes, cfg.resumes_output_dir, cfg.min_match_score)
    return {"status":body.status}


@router.post("/jobs/{id}/reevaluate")
def reevaluate(id:int):
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine el ciclo actual.")
    from backend.maintenance import archive
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        from backend.pipeline.assessment import outdated
        row = db.execute("SELECT llm_rationale_json FROM jobs WHERE id=?", (id,)).fetchone()
        if row and outdated(json.loads(row[0] or "{}")):
            raise HTTPException(409,"Usa Diagnóstico para reevaluar con límite de gasto.")
        archive(db,id,"manual")
        changed = db.execute("""UPDATE jobs SET status='new', match_score=NULL,
            remote_eligible=NULL, llm_rationale_json=NULL
            WHERE id=? AND status IN ('scored','ready_for_review')""", (id,))
        if not changed.rowcount:
            raise HTTPException(409, "Solo se pueden reevaluar vacantes evaluadas o listas.")
    return {"status":"new"}


@router.get("/discards")
def discards():
    with closing(connect()) as db:
        return vacancies.audit(db)


@router.post("/jobs/{id}/restore")
def restore(id:int,body:Recovery):
    if state["running"] or state["browser"]:
        raise HTTPException(409,"Espera a que termine el ciclo.")
    with closing(connect()) as db, db:
        vacancies.recover(db,id,body.content_hash,body.reason)
    return {"status":"new"}


@router.post("/jobs/{id}/revalidate")
async def revalidate(id:int,body:Check):
    if state["running"] or state["browser"]:
        raise HTTPException(409,"Espera a que termine el ciclo.")
    with closing(connect()) as db:
        if body.action!="check":
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("SELECT 1 FROM jobs WHERE id=? AND status NOT IN ('submitted','skipped')",(id,)).fetchone():
                    raise HTTPException(409,"La vacante no admite cambios.")
                vacancies.observe(db,id,body.action,datetime.now(UTC),manual=True)
                return vacancies.availability(db,id)
        async with httpx.AsyncClient(timeout=25) as client:
            return await vacancies.check(db,id,Poller(client))
