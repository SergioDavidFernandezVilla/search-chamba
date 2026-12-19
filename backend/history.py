"""Immutable submission metadata and optional generated PDF, local to SQLite."""

import json
from hashlib import sha256

from fastapi import HTTPException

from backend.pipeline.assessment import priority

VERSION = "14.0"


def capture(db, job_id, submitted_at, folder=None, *, include_cv=True, threshold=75):
    row = db.execute(
        """SELECT j.title,j.location,j.description,j.url,j.content_hash,
        j.published_at,j.first_seen_at,j.match_score,j.remote_eligible,j.llm_rationale_json,
        c.name company,c.ats,a.selected_bullets_json,a.drafted_answers_json,a.resume_pdf_path
        FROM jobs j JOIN companies c ON c.id=j.company_id
        JOIN applications a ON a.job_id=j.id WHERE j.id=?""",
        (job_id,),
    )
    data = dict(zip([col[0] for col in row.description], row.fetchone()))
    path = data.pop("resume_pdf_path")
    data["analysis"] = json.loads(data.pop("llm_rationale_json") or "{}")
    data["algorithm"] = data["analysis"].get("algorithm", "legacy")
    data["submitted_at"] = submitted_at
    if data["match_score"] is not None:
        data["analysis"].update(priority(data, data["analysis"], threshold))
    data["bullet_ids"] = json.loads(data.pop("selected_bullets_json") or "[]")
    data["drafts"] = json.loads(data.pop("drafted_answers_json") or "[]")
    from backend.evidence import selection

    projects, stale = selection(db, job_id)
    data["public_projects"] = [] if stale else projects
    if not include_cv:
        path = None
        data["bullet_ids"] = []
        data["drafts"] = []
    pdf = checksum = None
    if path and folder is not None:
        target = folder / f"{job_id}.pdf"
        if str(target) == path and target.is_file() and target.resolve().parent == folder.resolve():
            pdf = target.read_bytes()
            checksum = sha256(pdf).hexdigest()
            expected = (data["analysis"].get("cv_report") or {}).get("sha256")
            if expected and checksum != expected:
                raise HTTPException(409, "El PDF cambió. No se puede archivar como la versión validada.")
    from backend import conversions

    conversions.capture(db, job_id, data, checksum is not None, stale)
    db.execute(
        """INSERT INTO submission_snapshots
        (job_id,captured_at,snapshot_json,pdf_sha256,pdf_bytes) VALUES(?,?,?,?,?)""",
        (job_id, submitted_at, json.dumps(data, ensure_ascii=False), checksum, pdf),
    )


def snapshot(db, job_id):
    row = db.execute("SELECT snapshot_json,pdf_sha256 FROM submission_snapshots WHERE job_id=?", (job_id,)).fetchone()
    if not row:
        return None
    return {**json.loads(row[0]), "pdf_sha256": row[1]}


def original_pdf(db, job_id):
    row = db.execute("SELECT pdf_bytes,pdf_sha256 FROM submission_snapshots WHERE job_id=?", (job_id,)).fetchone()
    if not row or row[0] is None:
        raise HTTPException(404, "Sin PDF archivado.")
    if sha256(row[0]).hexdigest() != row[1]:
        raise HTTPException(409, "La copia no coincide con la huella registrada.")
    return row[0]


def archive_cv(db, job_id, content_hash, track, path, expected):
    """Store the validated file before publishing it. Repeated identical builds are idempotent."""
    pdf = path.read_bytes()
    checksum = sha256(pdf).hexdigest()
    if expected and checksum != expected:
        raise ValueError("El archivo no corresponde al CV validado.")
    db.execute(
        """INSERT INTO cv_versions(job_id,content_hash,track,pdf_sha256,pdf_bytes)
        VALUES(?,?,?,?,?) ON CONFLICT(job_id,content_hash,pdf_sha256) DO NOTHING""",
        (job_id, content_hash, track, checksum, pdf),
    )


def cv_versions(db, job_id):
    return [
        dict(row)
        for row in db.execute(
            """SELECT id,created_at,track,pdf_sha256
        FROM cv_versions WHERE job_id=? ORDER BY id DESC""",
            (job_id,),
        )
    ]


def version_pdf(db, job_id, version):
    row = db.execute("SELECT pdf_sha256,pdf_bytes FROM cv_versions WHERE job_id=? AND id=?", (job_id, version)).fetchone()
    if not row:
        raise HTTPException(404, "Versión inexistente.")
    if sha256(row[1]).hexdigest() != row[0]:
        raise HTTPException(409, "Falló la verificación del archivo histórico.")
    return row[1]
