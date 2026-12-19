from contextlib import closing
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend import history, identities, tracking
from backend import inbox as professional
from backend.api_dependencies import connect

snapshot_router = APIRouter()
router = APIRouter()


@snapshot_router.get("/applications/{id}/snapshot")
def submission_snapshot(id: int):
    with closing(connect()) as db:
        original = history.snapshot(db, id)
    if not original:
        raise HTTPException(404, "Envío anterior sin copia histórica.")
    return original


@snapshot_router.get("/applications/{id}/snapshot/pdf")
def submission_pdf(id: int):
    with closing(connect()) as db:
        content = history.original_pdf(db, id)
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="CV-{id}.pdf"'})


@router.get("/applications")
def applications():
    with closing(connect()) as db:
        return tracking.applications(db)


@router.get("/applications/{id}/interview")
def interview(id: int):
    with closing(connect()) as db:
        return tracking.interview_context(db, id)


@router.post("/applications/{id}/events", status_code=201)
def add_event(id: int, body: tracking.Progress):
    with closing(connect()) as db, db:
        return tracking.record(db, id, body)


sync_lock = Lock()


@router.get("/mail")
def inbox():
    from backend import gmail

    with closing(connect()) as db:
        return {
            "configured": any(all(path.is_file() for path in gmail.account_files(k)) for k in gmail.accounts()),
            "pending": professional.pending(db),
        }


@router.post("/mail/{message_id}/link")
def link_mail(message_id: str, body: professional.Link):
    with closing(connect()) as db, db:
        return professional.link(db, message_id, body)


@router.post("/mail/{message_id}/contact")
def contact_mail(message_id: str, body: professional.Person):
    with closing(connect()) as db, db:
        return professional.contact(db, message_id, body)


@router.post("/mail/identities")
def mail_view(job: int = 0):
    with closing(connect()) as db:
        return identities.view(db, job)


@router.put("/mail/identities")
def mail_change(body: identities.Change, job: int = 0):
    if not sync_lock.acquire(blocking=False):
        raise HTTPException(409, "Espera a que termine la sincronización.")
    try:
        with closing(connect()) as db:
            with db:
                identities.change(db, job, body)
            return identities.view(db, job)
    finally:
        sync_lock.release()


@router.post("/mail/sync")
def sync_mail(account: str = ""):
    if not sync_lock.acquire(blocking=False):
        raise HTTPException(409, "Ya se está consultando Gmail.")
    try:
        with closing(connect()) as db:
            apps = tracking.applications(db)
            db.rollback()
            return identities.sync(db, apps, account)
    finally:
        sync_lock.release()


class ReviewMail(BaseModel):
    action: Literal["accept", "dismiss"]
    revision: int = Field(ge=0)
    stage: Literal["reply", "positive", "screen", "technical", "final", "offer", "rejected"] | None = None


@router.post("/mail/{message_id}/review")
def review_mail(message_id: str, body: ReviewMail):
    from backend.mailbox import CLOSED

    with closing(connect()) as db, db:
        row = db.execute("SELECT * FROM mail_suggestions WHERE message_id=? AND resolution IS NULL", (message_id,)).fetchone()
        if (
            not row
            and body.action == "dismiss"
            and db.execute(
                """UPDATE mail_index SET dismissed=1
            WHERE message_id=? AND NOT dismissed AND duplicate_of IS NULL AND NOT EXISTS
            (SELECT 1 FROM mail_suggestions WHERE message_id=?)""",
                (message_id, message_id),
            ).rowcount
        ):
            return {"resolution": "dismissed"}
        if not row:
            raise HTTPException(409, "Este aviso ya no está pendiente.")
        resolution = "dismissed"
        if body.action == "accept":
            if not body.stage or row["kind"] == "receipt":
                raise HTTPException(422, "Una confirmación de recepción no cuenta como respuesta.")
            job = row["job_id"]
            last = db.execute("SELECT * FROM application_events WHERE job_id=? ORDER BY id DESC LIMIT 1", (job,)).fetchone()
            if last and last["stage"] in CLOSED:
                raise HTTPException(409, "La candidatura está cerrada.")
            if body.revision != row["revision"]:
                raise HTTPException(409, "El historial cambió. Revisa el correo manualmente.")
            keep = last and body.stage not in CLOSED
            tracking.record(
                db,
                job,
                tracking.Progress(
                    stage=body.stage,
                    revision=body.revision,
                    note="Respuesta de Gmail confirmada manualmente · " + row["received_at"][:10],
                    next_action=last["next_action"] if keep else "",
                    due=last["due"] if keep else None,
                ),
            )
            resolution = "accepted"
        if not db.execute(
            """UPDATE mail_suggestions SET resolution=?
            WHERE message_id=? AND resolution IS NULL""",
            (resolution, message_id),
        ).rowcount:
            raise HTTPException(409, "Aviso ya revisado.")
        return {"resolution": resolution}
