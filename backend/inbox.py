"""Local mailbox metadata. Never persist message text, recipient lists or sender addresses."""

import json
import re
from collections import defaultdict
from email.utils import parseaddr
from hashlib import sha256

from fastapi import HTTPException
from pydantic import BaseModel, Field

from backend import networking
from backend.mailbox import CLOSED


def digest(value):
    return sha256(value.encode()).hexdigest()


def index(db, account, key, message, details, row):
    headers = details["headers"]
    thread = message["threadId"]
    sender = parseaddr(headers.get("from", ""))[1].casefold()
    person = digest(sender) if "@" in sender and not re.search(r"no[._-]?reply|donotreply|mailer-daemon", sender) else None
    recruiter = bool(
        re.search(
            r"recruit(?:er|ing|ment)|reclutador|talent|headhunter|talento",
            headers.get("from", "") + " " + headers.get("subject", "") + " " + message.get("snippet", ""),
            re.I,
        )
    )
    forwarded = bool(
        re.match(r"^\s*(?:fw|fwd|rv|reenviado)\s*:", headers.get("subject", ""), re.I)
        or "x-forwarded-to" in headers
        or "x-forwarded-for" in headers
    )
    raw = headers.get("message-id", "").strip()
    external = digest(raw) if re.fullmatch(r"<[^<>\s]+@[^<>\s]+>", raw) else None
    refs = re.findall(r"<[^<>\s]+@[^<>\s]+>", headers.get("references", "") + " " + headers.get("in-reply-to", ""))
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM mail_index WHERE message_id=?", (key,)).fetchone():
        return 0
    copy = db.execute("SELECT message_id,conversation FROM mail_index WHERE external_id=? AND duplicate_of IS NULL", (external,)).fetchone()
    prior = db.execute("SELECT conversation FROM mail_index WHERE account=? AND thread_id=? LIMIT 1", (account, thread)).fetchone()
    parent = None
    if refs:
        parent = db.execute("SELECT conversation FROM mail_index WHERE external_id=? LIMIT 1", (digest(refs[-1]),)).fetchone()
    if copy:
        conversation = copy[1]
    elif prior or parent:
        conversation = (prior or parent)[0]
    else:
        conversation = digest(refs[0]) if refs else external or digest(key)
    # Gmail often returns children before their parent. Merge provisional roots locally.
    if external and external != conversation:
        db.execute("UPDATE mail_index SET conversation=? WHERE conversation=?", (conversation, external))
    db.execute(
        """INSERT INTO mail_index(message_id,thread_id,account,received_at,kind,candidates,external_id,
        conversation,sender,recruiter,forwarded,duplicate_of) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            key,
            thread,
            account,
            details["received"],
            details["kind"],
            json.dumps(details["candidates"]),
            external,
            conversation,
            person,
            recruiter,
            forwarded,
            copy[0] if copy else None,
        ),
    )
    if copy:
        return 0
    if row:
        db.execute("INSERT INTO mail_suggestions VALUES(?,?,?,?,?,?,NULL)", (key, *row[1:]))
    return 1


def pending(db):
    db.execute("BEGIN")
    groups = defaultdict(set)
    copies = defaultdict(list)
    for r in db.execute("SELECT account,thread_id,conversation,duplicate_of FROM mail_index"):
        groups[r["conversation"]].add(r["account"])
        if r["duplicate_of"]:
            copies[r["duplicate_of"]].append(dict(account=r["account"], thread_id=r["thread_id"]))
    dates = defaultdict(list)
    for job, start in db.execute("SELECT job_id,starts FROM interviews WHERE datetime(starts)>=datetime('now') ORDER BY starts"):
        dates[job].append(start)
    rows = db.execute("""SELECT s.message_id,s.thread_id,s.job_id,s.received_at,s.kind,s.revision,
        i.candidates,i.conversation,i.recruiter,i.forwarded,i.sender,p.contact
        FROM mail_suggestions s LEFT JOIN mail_index i USING(message_id)
        LEFT JOIN mail_people p ON p.sender=i.sender WHERE s.resolution IS NULL
        UNION ALL SELECT i.message_id,i.thread_id,NULL,i.received_at,i.kind,0,
        i.candidates,i.conversation,i.recruiter,i.forwarded,i.sender,p.contact
        FROM mail_index i LEFT JOIN mail_people p ON p.sender=i.sender
        WHERE i.duplicate_of IS NULL AND NOT i.dismissed AND NOT EXISTS
        (SELECT 1 FROM mail_suggestions s WHERE s.message_id=i.message_id)
        ORDER BY received_at DESC""")
    related = defaultdict(set)
    for group, job in db.execute("""SELECT i.conversation,s.job_id FROM mail_index i
            JOIN mail_suggestions s USING(message_id) WHERE coalesce(s.resolution,'')!='dismissed'"""):
        related[group].add(job)
    result = []
    for row in rows:
        item = dict(row)
        key = item["message_id"]
        item["account"] = key.split(":")[0] if ":" in key else "primary"
        item["candidates"] = json.loads(item["candidates"] or "[]")
        if not item["job_id"] and not item["candidates"]:
            item["candidates"] = sorted(related[item["conversation"]])
        item["accounts"] = sorted(groups[item["conversation"]]) or [item["account"]]
        item["copies"] = copies[key]
        item["interviews"] = dates[item["job_id"]]
        item["can_contact"] = bool(item.pop("sender"))
        result.append(item)
    return result


class Link(BaseModel):
    job_id: int = Field(gt=0)
    revision: int = Field(ge=0)


def link(db, key, body):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        """SELECT * FROM mail_index WHERE message_id=? AND duplicate_of IS NULL AND NOT dismissed
        AND NOT EXISTS(SELECT 1 FROM mail_suggestions WHERE message_id=?)""",
        (key, key),
    ).fetchone()
    job = db.execute(
        """SELECT a.submitted_at,e.id,e.stage,e.recorded_at FROM applications a JOIN jobs j ON j.id=a.job_id
        LEFT JOIN application_events e ON e.job_id=a.job_id WHERE a.job_id=? AND j.status='submitted'
        ORDER BY e.id DESC LIMIT 1""",
        (body.job_id,),
    ).fetchone()
    if not row or not job or (job["id"] or 0) != body.revision or job["stage"] in CLOSED:
        raise HTTPException(409, "El aviso o la candidatura cambió.")
    if not db.execute(
        "SELECT julianday(?)>=julianday(?) AND (? IS NULL OR julianday(?)>julianday(?))",
        (row["received_at"], job["submitted_at"], job["recorded_at"], row["received_at"], job["recorded_at"]),
    ).fetchone()[0]:
        raise HTTPException(409, "El correo es anterior al envío o al último evento.")
    db.execute(
        "INSERT INTO mail_suggestions VALUES(?,?,?,?,?,?,NULL)",
        (key, row["thread_id"], body.job_id, row["received_at"], row["kind"], body.revision),
    )
    return {"linked": True}


class Person(BaseModel):
    contact_id: int | None = Field(default=None, gt=0)
    alias: str = Field(default="", max_length=100)
    company: str = Field(default="", max_length=150)


def contact(db, key, body):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        """SELECT sender FROM mail_index i WHERE message_id=? AND sender IS NOT NULL AND NOT dismissed
        AND duplicate_of IS NULL AND NOT EXISTS(SELECT 1 FROM mail_suggestions s WHERE s.message_id=i.message_id AND resolution IS NOT NULL)
        AND NOT EXISTS(SELECT 1 FROM mail_people WHERE sender=i.sender)""",
        (key,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "Remitente no disponible o ya vinculado.")
    identifier = body.contact_id
    if identifier:
        if not db.execute("SELECT 1 FROM contacts WHERE id=?", (identifier,)).fetchone():
            raise HTTPException(409, "Contacto no disponible.")
    else:
        if not body.alias.strip() or not body.company.strip():
            raise HTTPException(422, "Indica alias y empresa.")
        identifier = networking.save_contact(db, networking.Contact(alias=body.alias, company=body.company, kind="recruiter", revision=0))[
            "id"
        ]
    db.execute("INSERT INTO mail_people VALUES(?,?)", (row[0], identifier))
    return {"id": identifier}
