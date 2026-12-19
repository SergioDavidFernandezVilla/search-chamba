"""Local application history, independent of the processing queue."""

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from backend.history import capture, snapshot


class Progress(BaseModel):
    stage: Literal["submitted", "silent", "reply", "positive", "screen", "technical", "final", "offer", "hired", "rejected", "withdrawn"]
    note: str = Field(default="", max_length=5000)
    reason: str = Field(default="", max_length=500)
    next_action: str = Field(default="", max_length=300)
    due: date | None = None
    revision: int = Field(ge=0)


def decide_job(db, job_id, status, notes, folder=None, threshold=75):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Vacante no encontrada")
    if row[0] == "submitted" and status != "submitted":
        raise HTTPException(409, "Usa Seguimiento para retirar una candidatura enviada.")
    db.execute("UPDATE jobs SET status=? WHERE id=?", (status, job_id))
    sent = datetime.now(UTC).isoformat() if status == "submitted" else None
    db.execute(
        """INSERT INTO applications(job_id,notes,submitted_at) VALUES(?,?,?)
        ON CONFLICT(job_id) DO UPDATE SET notes=excluded.notes,
        submitted_at=coalesce(applications.submitted_at,excluded.submitted_at)""",
        (job_id, notes, sent),
    )
    if sent and row[0] != "submitted":
        from backend.identities import resolve

        for purpose, email in resolve(db, job_id, "").items():
            if email:
                db.execute("INSERT OR IGNORE INTO mail_choices VALUES(?,?,?)", (job_id, purpose, email))
        capture(db, job_id, sent, folder, include_cv=row[0] in ("ready_for_review", "skipped"), threshold=threshold)
    if sent:
        db.execute(
            """INSERT OR IGNORE INTO application_features(job_id,track,ats,score)
            SELECT j.id,json_extract(j.llm_rationale_json,'$.track'),c.ats,j.match_score
            FROM jobs j JOIN companies c ON c.id=j.company_id WHERE j.id=?""",
            (job_id,),
        )


def record(db, job_id, event):
    if event.due and not event.next_action.strip():
        raise HTTPException(422, "Indica la acción pendiente para esa fecha.")
    if event.stage != "rejected" and event.reason.strip():
        raise HTTPException(422, "El motivo solo corresponde a un rechazo.")
    if event.stage in ("hired", "rejected", "withdrawn") and event.next_action.strip():
        raise HTTPException(422, "Una candidatura cerrada no admite pendientes.")
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        """SELECT a.submitted_at, coalesce(max(e.id),0)
        FROM applications a JOIN jobs j ON j.id=a.job_id
        LEFT JOIN application_events e ON e.job_id=a.job_id
        WHERE a.job_id=? AND j.status='submitted' GROUP BY a.job_id""",
        (job_id,),
    ).fetchone()
    if not row or not row[0]:
        raise HTTPException(404, "No se encontró una candidatura enviada.")
    if row[1] != event.revision:
        raise HTTPException(409, "El historial cambió. Recarga antes de guardar.")
    cursor = db.execute(
        """INSERT INTO application_events
        (job_id,recorded_at,stage,note,reason,next_action,due) VALUES(?,?,?,?,?,?,?)""",
        (
            job_id,
            datetime.now(UTC).isoformat(),
            event.stage,
            event.note.strip(),
            event.reason.strip(),
            event.next_action.strip(),
            event.due.isoformat() if event.due else None,
        ),
    )
    return {"revision": cursor.lastrowid}


def applications(db):
    result = {}
    db.execute("BEGIN")
    for row in db.execute("""SELECT j.id,
        coalesce(json_extract(s.snapshot_json,'$.title'),j.title) title,
        coalesce(json_extract(s.snapshot_json,'$.company'),c.name) company,
        coalesce(json_extract(s.snapshot_json,'$.ats'),c.ats) ats,
        coalesce(json_extract(s.snapshot_json,'$.analysis'),j.llm_rationale_json) llm_rationale_json,
        a.submitted_at,a.notes,a.selected_bullets_json,s.pdf_sha256,
        json_extract(s.snapshot_json,'$.bullet_ids') frozen_bullets,
        s.job_id IS NOT NULL AS archived,coalesce(l.channel,'unknown') channel,
        coalesce(l.referral,'none') referral FROM jobs j
        LEFT JOIN job_channels l ON l.job_id=j.id
        JOIN companies c ON c.id=j.company_id JOIN applications a ON a.job_id=j.id
        LEFT JOIN submission_snapshots s ON s.job_id=j.id
        WHERE j.status='submitted' AND a.submitted_at IS NOT NULL ORDER BY a.submitted_at DESC"""):
        item = dict(row)
        analysis = json.loads(item.pop("llm_rationale_json") or "{}")
        item["track"] = analysis.get("track")
        item["positioning"] = (analysis.get("cv_report") or {}).get("positioning")
        item["archived_pdf"] = bool(item["pdf_sha256"])
        item["cv_version"] = (item.pop("pdf_sha256") or (analysis.get("cv_report") or {}).get("sha256", ""))[:12] or None
        selection = item.pop("selected_bullets_json")
        item["selection"] = hashlib.sha256(selection.encode()).hexdigest()[:10] if selection else None
        frozen = item.pop("frozen_bullets")
        bullets = frozen if item["archived"] else selection
        try:
            ids = json.loads(bullets or "[]")
        except (ValueError, TypeError):
            ids = []
        item["cv_bullets"] = [v for v in ids if isinstance(v, str)] if isinstance(ids, list) else []
        item["events"] = []
        result[row["id"]] = item
    for event in db.execute("SELECT * FROM application_events ORDER BY id DESC"):
        if event["job_id"] in result:
            result[event["job_id"]]["events"].append(dict(event))
    return list(result.values())


def interview_context(db, job_id):
    """Return only job content and evidence references needed for rehearsal."""
    import html
    import re

    row = db.execute(
        """SELECT j.description,j.llm_rationale_json FROM jobs j
        JOIN applications a ON a.job_id=j.id
        WHERE j.id=? AND j.status='submitted' AND a.submitted_at IS NOT NULL""",
        (job_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Candidatura no encontrada.")
    saved = snapshot(db, job_id)
    analysis = saved["analysis"] if saved else json.loads(row["llm_rationale_json"] or "{}")
    description = html.unescape((saved or row)["description"] or "")
    excerpt = " ".join(re.sub(r"<[^>]*>", " ", description).split())
    report = analysis.get("cv_report") or {}
    refs = {m["name"]: m["ids"] for m in report.get("matrix", [])} if not report.get("errors") else {}
    requirements = []
    for r in analysis.get("requirements") or []:
        if r["kind"] == "contract":
            continue
        supported = r["status"] in ("met", "equivalent") and r.get("quote_verified")
        requirements.append(
            {
                "name": r["name"],
                "kind": r["kind"],
                "status": r["status"] if supported or r["status"] == "missing" else "unknown",
                "quote": r["quote"] if r.get("quote_verified") else "",
                "ids": [i for i in refs.get(r["name"], []) if i in r["evidence_ids"]] if supported else [],
            }
        )
    return {"excerpt": excerpt[:650] + ("…" if len(excerpt) > 650 else ""), "requirements": requirements}
