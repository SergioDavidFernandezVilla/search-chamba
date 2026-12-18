"""Local opt-in writes. A model argument can never substitute for desktop consent."""
from contextlib import closing
import ctypes
import os
import sqlite3
from typing import Annotated, Any, Literal

from pydantic import Field

from backend import favorites, tracking
from backend.mcp_tools import JobId, lookup, reader, safe, settings, text

Revision = Annotated[int, Field(ge=0, le=9223372036854775807)]
Note = Annotated[str, Field(max_length=250)]
Stage = Literal["submitted", "silent", "reply", "positive", "offer", "hired", "rejected", "withdrawn"]
Interview = Literal["screen", "technical", "final"]


def approve(message):
    if os.name != "nt":
        return False
    # Yes/No, default No, foreground. Only IDYES is consent, including on timeout.
    try:
        popup = ctypes.windll.user32.MessageBoxTimeoutW
        popup.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
                          ctypes.c_uint, ctypes.c_ushort, ctypes.c_uint]
        return popup(None, message, "Search Chamba | Autorizar cambio MCP",
                     0x10000 | 0x100 | 0x30 | 4, 0, 60000) == 6
    except (AttributeError, OSError):
        return False


def approve_queue(rows, engine, model, count):
    """Show every proposed change before accepting. Closing or timing out cancels."""
    return review_dialog("queue_dialog.py",[rows,engine,model,count])


def approve_cv(job_id,title,report,summary,lines):
    return review_dialog("cv_dialog.py",[job_id,label(title),report,summary,lines])


def review_dialog(filename, payload):
    if os.name != "nt":
        return False
    import json
    import subprocess
    import sys
    from pathlib import Path
    try:
        dialog = Path(__file__).with_name(filename)
        result = subprocess.run([sys.executable, "-I", str(dialog)], timeout=310,
                                input=json.dumps(payload).encode(),
                                stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        return result.returncode == 0 and result.stdout.strip() == b"approved"
    except (OSError, subprocess.TimeoutExpired):
        return False


def label(value):
    return "".join(c if c.isprintable() else " " for c in text(value, 85))


def state(db, job_id):
    job = lookup(db, job_id)
    last = db.execute("SELECT id,stage FROM application_events WHERE job_id=? ORDER BY id DESC LIMIT 1",
                      (job_id,)).fetchone()
    return (job["status"], job["company"], job["title"], last[0] if last else 0,
            last[1] if last else None)


def change(job_id, stage=None, revision=None, note=""):
    with reader() as db:
        before = state(db, job_id)
    status, company, title, current, previous = before
    if stage:
        if status != "submitted" or previous in {"hired", "rejected", "withdrawn"}:
            raise LookupError("Se necesita una postulación enviada y abierta.")
        if revision != current:
            raise LookupError("El historial cambió. Consulta get_job_details.")
        if any(not c.isprintable() for c in note):
            raise LookupError("Usa una nota de una sola línea sin caracteres de control.")
        action = (f"Registrar etapa {previous or 'submitted'} → {stage} (revisión {revision}).\n"
                  f"Nota: {note or '(sin nota)'}\nSe conserva el pendiente salvo al cerrar.")
    else:
        action = "Guardar en favoritos de MCP sin cambiar el estado."
    message = (f"Vacante #{job_id}\n{action}\n\nDatos externos:\n"
               f"Empresa: {label(company)}\nPuesto: {label(title)}\n\n¿Autorizas este cambio local?")
    if not approve(message):
        return {"changed": False, "result": "cancelled"}
    uri = settings.database_path.resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        if before != state(db, job_id):
            raise LookupError("Los datos cambiaron durante la confirmación. Vuelve a consultar.")
        if not stage:
            added = favorites.set_saved(db, job_id, True)
            return {"changed": added, "result": "saved", "job_id": job_id}
        pending = db.execute("SELECT next_action,due FROM application_events WHERE job_id=? AND id=?",
                             (job_id, revision)).fetchone()
        keep = pending and stage not in {"hired", "rejected", "withdrawn"}
        event = tracking.Progress(stage=stage, revision=revision, note=note,
                                  next_action=pending[0] if keep else "", due=pending[1] if keep else None)
        result = tracking.record(db, job_id, event)
        return {"changed": True, "job_id": job_id, "stage": stage, **result}


@safe
def save_job(job_id: JobId) -> dict[str, Any]:
    """Guarda una vacante en favoritos MCP con autorización en Windows. Consulta con saved_only=true."""
    return change(job_id)


@safe
def update_application(job_id: JobId, stage: Stage, revision: Revision, note: Note = "") -> dict[str, Any]:
    """Registra una etapa en una postulación ya enviada. Usa application_revision de get_job_details. Requiere autorización local."""
    return change(job_id, stage, revision, note)


@safe
def record_interview(job_id: JobId, stage: Interview, revision: Revision, note: Note = "") -> dict[str, Any]:
    """Registra entrevista inicial, técnica o final. Usa application_revision de get_job_details. Requiere autorización local."""
    return change(job_id, stage, revision, note)


WRITES = (save_job, update_application, record_interview)
