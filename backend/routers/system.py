import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool

from backend import preferences, vacancies
from backend.ai_usage import BudgetError
from backend.api_dependencies import connect
from backend.api_runtime import launch, log, state
from backend.api_schemas import ActivityState, TaskRun
from backend.ats import Poller
from backend.pipeline import ghost_filter as ghost
from backend.pipeline.__main__ import process
from backend.pipeline.privacy import CATEGORIES
from backend.poll import save, seed
from backend.profile import load_profile
from backend.settings import settings as cfg

privacy_router = APIRouter()
router = APIRouter()


@privacy_router.get("/privacy", response_model=dict[str, list[str]])
def privacy():
    return CATEGORIES


@router.get("/activity", response_model=ActivityState)
async def activity():
    return state


async def cycle(limit, *, search_only=False):
    try:
        with closing(connect()) as db:
            boards = seed(db)
            profile = None if search_only else load_profile()
            async with httpx.AsyncClient(timeout=40) as client:
                poller = Poller(client)

                failures = 0

                async def collect(board):
                    nonlocal failures
                    now = datetime.now(UTC)
                    try:
                        found = await poller.fetch(board)
                        n, u = save(db, board, found, now, complete=True)
                        log(f"{board.name} · {n} nuevas, {u} actualizadas")
                    except Exception as exc:
                        failures += 1
                        vacancies.failed_board(db, board, now)
                        log(f"{board.name} · Error de consulta ({type(exc).__name__})")

                await asyncio.gather(*(collect(b) for b in boards))
                from backend.ingest import sync

                await sync(db, poller, log)
                metrics = {}
                ghost.prepare(db, metrics=metrics)
                log(str(metrics))
                if search_only:
                    log("Búsqueda terminada. Las vacantes nuevas quedan pendientes de evaluación.")
                    if failures:
                        state["error"] = f"Fallaron {failures} consultas de portales. Revisa el registro."
                    return
                rows = db.execute(
                    """SELECT j.*,c.name company FROM jobs j JOIN companies c
                    ON j.company_id=c.id WHERE c.active AND NOT EXISTS
            (SELECT 1 FROM vacancy_checks v WHERE v.job_id=j.id AND v.state<>'active')
            AND (j.status='new' OR
                    (j.status='scored' AND remote_eligible IN ('confirmed','likely') AND match_score>=?
                     AND json_extract(j.llm_rationale_json,'$.decision')='clear'
                     AND json_extract(j.llm_rationale_json,'$.cv_report.errors[0]') IS NULL))
                    ORDER BY j.first_seen_at DESC""",
                    (cfg.min_match_score,),
                ).fetchall()
                used = 0
                for row in rows:
                    if limit and used >= limit:
                        break
                    try:
                        result = await process(db, client, dict(row), profile, cfg.min_match_score, cfg.resumes_output_dir)
                        used += int(result in ("scored", "ready_for_review", "CV pendiente de corrección"))
                        log(
                            f"{row['company']} · {row['title']} · "
                            + {"scored": "Evaluada", "ready_for_review": "Lista para revisar"}.get(result, result)
                        )
                    except BudgetError:
                        raise
                    except Exception as exc:
                        used += 1
                        log(f"Error en vacante {row['id']} ({type(exc).__name__})")
            log(f"Ciclo terminado · {used} procesadas con IA")
    except BudgetError as exc:
        state["error"] = str(exc)
        log(state["error"])
    except Exception as exc:
        state["error"] = f"No se completó el ciclo ({type(exc).__name__})"
        log(state["error"])
    finally:
        state["running"] = False


@router.post("/sync", status_code=202, response_model=ActivityState)
async def sync(limit: int = 0, search_only: bool = False):
    if state["running"] or state["browser"] or limit < 0:
        raise HTTPException(409, "Hay una tarea en curso o el límite es inválido")
    state.update(running=True, logs=[], error=None)
    log("Consultando portales activos")
    launch(cycle(limit, search_only=True) if search_only else cycle(limit))
    return state


@router.get("/runs", response_model=list[TaskRun])
def runs():
    with closing(connect()) as db:
        return [{**row, "logs": json.loads(row["logs"])} for row in db.execute("SELECT * FROM task_runs ORDER BY id DESC LIMIT 50")]


class MaintenanceBatch(BaseModel):
    mode: Literal["verify", "score", "repair"]
    revisions: dict[int, str] = Field(min_length=1, max_length=50)
    budget: float = Field(default=0, ge=0, allow_inf_nan=False)


@router.get("/diagnostics")
def diagnostics():
    from backend.maintenance import diagnostics as inspect

    with closing(connect()) as db:
        return inspect(db)


async def maintenance_cycle(batch):
    from backend import maintenance

    try:
        with closing(connect()) as db:
            rows = [maintenance.pending(db, key, rev) for key, rev in batch.revisions.items()]
            if not all(rows):
                raise ValueError("Revisión obsoleta")
            async with httpx.AsyncClient(timeout=40) as client:
                if batch.mode == "verify":
                    result = await maintenance.validate(db, rows, client, log)
                elif batch.mode == "repair":
                    result = maintenance.repair(db, rows)
                else:
                    result = await maintenance.rescore(db, rows, client, batch.budget, log)
            log("Diagnóstico · " + str(result))
    except Exception as exc:
        state["error"] = f"Lote interrumpido ({type(exc).__name__}). Revisa el diagnóstico."
        log(state["error"])
    finally:
        state["running"] = False


@router.post("/maintenance", status_code=202, response_model=ActivityState)
async def maintenance_batch(batch: MaintenanceBatch):
    from backend import maintenance

    if state["running"] or state["browser"]:
        raise HTTPException(409, "Hay una operación en curso.")
    if batch.mode == "score":
        cost = maintenance.reserve(cfg)
        if not cost or round(cost * len(batch.revisions), 6) > batch.budget:
            raise HTTPException(409, "Configura las tarifas y el máximo de entrada. Revisa el presupuesto.")
    with closing(connect()) as db:
        for key, rev in batch.revisions.items():
            row = maintenance.pending(db, key, rev)
            if not row:
                raise HTTPException(409, "Vacante no disponible o modificada. Actualiza el diagnóstico.")
            if batch.mode == "score" and (
                not maintenance.fresh(row) or not maintenance.needs_score(json.loads(row["llm_rationale_json"] or "{}"), load_profile())
            ):
                raise HTTPException(409, "Comprueba la vigencia antes de evaluar.")
    state.update(running=True, logs=[], error=None)
    log(f"Lote de mantenimiento · {len(batch.revisions)} vacantes")
    launch(maintenance_cycle(batch), kind=batch.mode)
    return state


@router.get("/automation")
def automation_status():
    from backend.automation import status

    with closing(connect()) as db:
        return status(db, cfg)


class PreferencesStatus(BaseModel):
    values: preferences.Preferences
    revision: str
    pending: bool
    profile: bool
    boards: int
    configured: bool
    gmail: bool
    calendar: bool


@router.get("/preferences", response_model=PreferencesStatus)
def preferences_status():
    from yaml import YAMLError

    from backend import gmail

    try:
        load_profile()
        profile = True
    except (ValueError, OSError, YAMLError):
        profile = False
    with closing(connect()) as db:
        boards = db.execute("SELECT count(*) FROM companies WHERE active").fetchone()[0]
    try:
        saved = preferences.read(cfg)
    except (ValueError, OSError):
        raise HTTPException(409, "Revisa el archivo local de preferencias.") from None
    return dict(
        values=saved,
        revision=preferences.revision(saved),
        pending=saved != preferences.current(cfg),
        profile=profile,
        boards=boards,
        configured=preferences.path(cfg).exists(),
        gmail=any(all(p.is_file() for p in gmail.account_files(k)) for k in gmail.accounts()),
        calendar=all(p.is_file() for p in gmail.calendar_files()),
    )


@router.put("/preferences", response_model=PreferencesStatus)
def change_preferences(values: preferences.Preferences, revision: str):
    try:
        if not preferences.save(cfg, values, revision):
            raise HTTPException(409, "Otra sesión cambió las preferencias. Vuelve a abrir la configuración.")
    except (OSError, ValueError):
        raise HTTPException(409, "No se pudieron guardar las preferencias locales.") from None
    return preferences_status()


class ProfileEdit(BaseModel):
    revision: str = Field(min_length=64, max_length=64)
    profile: dict
    confirmed: StrictBool


@router.post("/profile/view")
def profile_view(version: str = ""):
    from yaml import YAMLError

    from backend import profile_editor as editor

    try:
        return editor.preview_version(version) if version else editor.view()
    except (ValueError, OSError, YAMLError):
        raise HTTPException(409, "Revisa el perfil maestro y sus permisos.") from None


@router.put("/profile")
def profile_save(body: ProfileEdit):
    from yaml import YAMLError

    from backend import profile_editor as editor

    if not body.confirmed:
        raise HTTPException(422, "Confirma los cambios del perfil.")
    if state["running"] or state["browser"]:
        raise HTTPException(409, "Espera a que termine la tarea en curso.")
    try:
        return editor.save(body.revision, body.profile)
    except (ValueError, OSError, YAMLError):
        raise HTTPException(422, "Revisa los campos, identificadores únicos y permisos del perfil.") from None


class RepositoryPreview(BaseModel):
    repo: str = Field(min_length=1, max_length=180)


@router.post("/profile/github")
async def profile_github(body: RepositoryPreview):
    from backend import profile_editor as editor

    async with httpx.AsyncClient(timeout=12) as client:
        return await editor.github(body.repo, client)


@router.post("/profile/import")
async def profile_import(request: Request):
    from backend import profile_editor as editor

    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 5_000_000:
            raise HTTPException(413, "El archivo supera 5 MB.")
        raw.extend(chunk)
    return await asyncio.to_thread(editor.pdf_preview, bytes(raw))


class InventoryAction(BaseModel):
    action: Literal["status", "connect", "disconnect", "device", "poll", "discover", "select", "sync"]
    key: int | None = Field(default=None, gt=0)
    owner: int | None = Field(default=None, gt=0)
    page: int = Field(default=1, ge=1, le=1000)
    policy: Literal["local", "public", "excluded"] | None = None


@router.post("/github/inventory")
async def inventory(body: InventoryAction):
    from backend import github_inventory as gh

    if gh.lock.locked():
        raise HTTPException(409, "Hay otra operación de GitHub en curso.")
    try:
        async with gh.lock, httpx.AsyncClient(timeout=25) as client:
            return await gh.operate(body, client)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError):
        raise HTTPException(502, "Comprueba GitHub y el almacenamiento local.") from None
