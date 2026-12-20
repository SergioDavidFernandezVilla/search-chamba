"""One immutable attribution per submitted application."""


def record(db, job_id, version, format):
    saved = db.execute(
        """INSERT OR IGNORE INTO ats_outcomes(job_id,version_id,format)
        SELECT v.job_id,v.id,? FROM cv_versions v JOIN ats_documents d ON v.id=d.version_id
        JOIN applications a ON a.job_id=v.job_id JOIN jobs j ON j.id=v.job_id
        LEFT JOIN submission_snapshots h ON h.job_id=v.job_id
        WHERE v.id=? AND v.job_id=? AND j.status='submitted' AND julianday(v.created_at)<=julianday(a.submitted_at)
        AND (?='docx' OR h.pdf_sha256 IS NULL OR h.pdf_sha256=v.pdf_sha256)""",
        (format, version, job_id, format),
    )
    return bool(saved.rowcount)
