"""Local contacts and explicit application attribution. No outbound integrations."""

from datetime import UTC, date, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator


class LocalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Revision(LocalInput):
    revision: int = Field(ge=0)


class Reminder(Revision):
    next_action: str = Field(default="", max_length=300)
    due: date | None = None

    @model_validator(mode="after")
    def paired(self):
        if self.due and not self.next_action:
            raise ValueError("Falta la acción pendiente")
        return self


class Contact(Reminder):
    alias: str = Field(min_length=1, max_length=100)
    company: str = Field(min_length=1, max_length=150)
    role: str = Field(default="", max_length=120)
    kind: Literal["recruiter", "peer", "manager", "other"]


class Interaction(Reminder):
    kind: Literal["conversation", "outreach", "response", "meeting", "followup", "completed"]
    note: str = Field(min_length=1, max_length=1500)
    job_id: int | None = Field(default=None, gt=0)


class Attribution(Revision):
    channel: Literal["unknown", "direct", "referral", "recruiter", "linkedin", "community", "inbound", "event", "open_source", "other"]
    contact_id: int | None = Field(default=None, gt=0)
    referral: Literal["none", "requested", "confirmed", "declined"] = "none"

    @model_validator(mode="after")
    def consistent(self):
        if self.channel == "referral" and self.referral != "confirmed":
            raise ValueError("Una solicitud pendiente no es una referencia confirmada")
        return self


def conflict():
    raise HTTPException(409, "El registro cambió. Actualiza la vista antes de continuar.")


def contact_list(db):
    return [
        dict(r)
        for r in db.execute("""SELECT * FROM contacts
        ORDER BY due IS NULL,due,alias COLLATE NOCASE,id""")
    ]


def save_contact(db, body, key=None):
    data = body.model_dump(mode="json")
    if key is None:
        if body.revision:
            conflict()
        key = db.execute(
            """INSERT INTO contacts(alias,company,role,kind,next_action,due)
            VALUES(:alias,:company,:role,:kind,:next_action,:due)""",
            data,
        ).lastrowid
    elif not db.execute(
        """UPDATE contacts SET alias=:alias,company=:company,role=:role,
            kind=:kind,next_action=:next_action,due=:due,revision=revision+1
            WHERE id=:id AND revision=:revision""",
        {**data, "id": key},
    ).rowcount:
        conflict()
    return {"id": key, "revision": body.revision + 1}


def remove_contact(db, key, body):
    db.execute("BEGIN IMMEDIATE")
    db.execute(
        """UPDATE job_channels SET contact_id=NULL,revision=revision+1
                  WHERE contact_id=?""",
        (key,),
    )
    if not db.execute("DELETE FROM contacts WHERE id=? AND revision=?", (key, body.revision)).rowcount:
        conflict()
    return {"removed": True}


def require_job(db, key):
    if not db.execute("SELECT 1 FROM jobs WHERE id=?", (key,)).fetchone():
        raise HTTPException(404, "Vacante no encontrada.")


def interaction(db, key, body):
    db.execute("BEGIN IMMEDIATE")
    if body.job_id is not None:
        require_job(db, body.job_id)
    if not db.execute(
        """UPDATE contacts SET next_action=?,due=?,revision=revision+1
        WHERE id=? AND revision=?""",
        (body.next_action, body.due.isoformat() if body.due else None, key, body.revision),
    ).rowcount:
        conflict()
    db.execute(
        """INSERT INTO contact_events(contact_id,job_id,kind,note,recorded_at)
        VALUES(?,?,?,?,?)""",
        (key, body.job_id, body.kind, body.note, datetime.now(UTC).isoformat()),
    )
    return {"revision": body.revision + 1}


def timeline(db, key):
    events = db.execute(
        """SELECT e.kind,e.note,e.recorded_at,j.title,c.name company
        FROM contact_events e LEFT JOIN jobs j ON j.id=e.job_id
        LEFT JOIN companies c ON c.id=j.company_id WHERE e.contact_id=? ORDER BY e.id DESC""",
        (key,),
    )
    links = db.execute(
        """SELECT l.*,j.title,c.name company,j.status FROM job_channels l
        JOIN jobs j ON j.id=l.job_id JOIN companies c ON c.id=j.company_id
        WHERE l.contact_id=? ORDER BY l.job_id DESC""",
        (key,),
    )
    return {"events": [dict(e) for e in events], "links": [dict(r) for r in links]}


def channel(db, key):
    require_job(db, key)
    row = db.execute("SELECT * FROM job_channels WHERE job_id=?", (key,)).fetchone()
    return dict(row) if row else dict(job_id=key, channel="unknown", contact_id=None, referral="none", revision=0)


def attribute(db, key, body):
    db.execute("BEGIN IMMEDIATE")
    old = channel(db, key)
    if old["revision"] != body.revision:
        conflict()
    if body.contact_id and not db.execute("SELECT 1 FROM contacts WHERE id=?", (body.contact_id,)).fetchone():
        raise HTTPException(404, "El contacto ya no existe.")
    db.execute(
        """INSERT INTO job_channels(job_id,channel,contact_id,referral,revision)
        VALUES(?,?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET channel=excluded.channel,
        contact_id=excluded.contact_id,referral=excluded.referral,revision=excluded.revision""",
        (key, body.channel, body.contact_id, body.referral, body.revision + 1),
    )
    if old["referral"] != body.referral or old["contact_id"] != body.contact_id:
        if body.contact_id and body.referral != "none":
            db.execute(
                """INSERT INTO contact_events(contact_id,job_id,kind,note,recorded_at)
                VALUES(?,?,'referral',?,?)""",
                (body.contact_id, key, body.referral, datetime.now(UTC).isoformat()),
            )
    return channel(db, key)
