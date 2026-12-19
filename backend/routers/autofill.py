from fastapi import APIRouter, HTTPException

from backend import vacancies
from backend.api_runtime import launch, log, state
from backend.api_schemas import ActivityState, Approval
from backend.autofill.runner import run, trusted
from backend.job_queries import detail, preflight
from backend.pipeline import final_review

router = APIRouter()


@router.post("/jobs/{id}/autofill", status_code=202, response_model=ActivityState)
async def autofill(id: int, smoke: bool = False, approval: Approval | None = None):
    data = detail(id)
    if state["browser"] or state["running"] or not (data["can_open"] or smoke and trusted(data["url"], data["ats"])):
        raise HTTPException(409, "Formulario no disponible")
    revision = approval.revision if approval else None
    if not smoke:
        final_review.require(preflight(id), revision)
    state.update(browser=id, error=None)

    async def open_form():
        try:
            await run(id, smoke, revision)
            log(f"Chromium cerrado · vacante {id}")
        except vacancies.VerificationError as exc:
            state["error"] = str(exc)
            log(state["error"])
        except Exception as exc:
            state["error"] = f"No se pudo abrir la vacante {id} ({type(exc).__name__})"
            log(state["error"])
        finally:
            state["browser"] = None

    launch(open_form())
    return state
