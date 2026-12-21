import argparse
import asyncio
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from backend import vacancies
from backend.ai_usage import BudgetError, measure
from backend.poll import database
from backend.profile import load_profile
from backend.settings import settings

from .assessment import priority
from .cv_quality import InvalidCV
from .ghost_filter import prepare
from .scoring import reject, score
from .tailor import compile_cv, tailor


async def process(db, client, job, profile, threshold, folder, filter_only=False):
    key = job["id"], job["content_hash"]
    if vacancies.paused(db, job["id"]):
        return "Vigencia pendiente"
    if job["status"] == "new":
        job["_waived"] = {r[0] for r in db.execute("SELECT reason FROM filter_exceptions WHERE job_id=? AND content_hash=?", key)}
        reason = reject(job, profile)
        if reason:
            with db:
                db.execute(
                    """UPDATE jobs SET status='rejected_filter',llm_rationale_json=?
                    WHERE id=? AND content_hash=? AND status='new'""",
                    (json.dumps({"summary": reason}), *key),
                )
            return reason
        if filter_only:
            return "Pendiente de scoring"
        with measure(db, job["id"]):
            result = await score(client, job, profile)
        analysis = result.record()
        if analysis.get("requirements"):
            from .ats_inventory import recover

            analysis = recover(job, analysis, profile)
        serialized = json.dumps(analysis)
        with db:
            changed = db.execute(
                """UPDATE jobs SET status='scored',match_score=?,remote_eligible=?,
                llm_rationale_json=? WHERE id=? AND content_hash=? AND status='new'""",
                (result.match_score, result.remote_eligible, serialized, *key),
            )
            if not changed.rowcount:
                return "Vacante modificada"
        job.update(analysis, match_score=result.match_score, llm_rationale_json=serialized)
    if filter_only or job["status"] not in ("new", "scored"):
        return job["status"]
    analysis = json.loads(job.get("llm_rationale_json") or "{}")
    from backend.dynamic import fingerprint

    from .assessment import outdated

    revision = fingerprint(profile)
    if outdated(analysis, revision):
        return "scored"
    if priority(job, analysis, threshold, revision=revision)["decision"] != "clear":
        return "scored"
    if db.execute("SELECT 1 FROM jobs WHERE duplicate_of=? AND status='submitted'", (job["id"],)).fetchone():
        return "scored"
    requirements = analysis.get("requirements", [])
    track = analysis.get("track")
    job = dict(job, track=track)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{job['id']}.pdf"
    with TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / target.name
        report = {}
        try:
            with measure(db, job["id"]):
                cv, answers = await tailor(client, job, profile, [], requirements)
            from backend.identities import resolve, stamp

            if cv is None:
                raise InvalidCV({"errors": ["No se pudo preparar el CV."]})
            cv.personal["email"] = resolve(db, job["id"], profile.personal["email"])["cv"]
            ids = await asyncio.to_thread(compile_cv, cv, staged, requirements, report, track, analysis.get("narrative_mode", "auto"))
            from .document_review import check_pdf

            document = check_pdf(staged.read_bytes(), job, requirements, profile, ids)
            if document["errors"]:
                raise InvalidCV(dict(report, errors=document["errors"], matrix=document["matrix"]))
            report["contact_hash"] = stamp(cv.personal["email"])
            report["job_hash"] = job["content_hash"]
        except InvalidCV as exc:
            with db:
                db.execute(
                    """UPDATE jobs SET llm_rationale_json=json_set(llm_rationale_json,
                    '$.cv_report',json(?)) WHERE id=? AND content_hash=? AND status='scored' AND llm_rationale_json=?""",
                    (json.dumps(exc.report), *key, job["llm_rationale_json"]),
                )
            return "CV pendiente de corrección"
        with db:
            changed = db.execute(
                """UPDATE jobs SET status='ready_for_review',
                llm_rationale_json=json_set(llm_rationale_json,'$.cv_report',json(?))
                WHERE id=? AND content_hash=? AND status='scored' AND llm_rationale_json=?""",
                (json.dumps(report), *key, job["llm_rationale_json"]),
            )
            if not changed.rowcount:
                return "Vacante modificada"
            db.execute(
                """INSERT INTO applications(job_id,selected_bullets_json,drafted_answers_json,
                resume_pdf_path) VALUES(?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET
                selected_bullets_json=excluded.selected_bullets_json,
                drafted_answers_json=excluded.drafted_answers_json,
                resume_pdf_path=excluded.resume_pdf_path""",
                (job["id"], json.dumps(ids), json.dumps([a.model_dump() for a in answers]), str(target)),
            )
            from backend.history import archive_cv
            from backend.pdf_store import publish

            archive_cv(db, job["id"], job["content_hash"], track, staged, report.get("sha256"))
            publish(db, staged, target)
    return "ready_for_review"


def batch(db, revision, threshold, limit, filter_only):
    from .assessment import assessment, outdated

    def current(raw):
        data = json.loads(raw or "{}")
        return revision is not None and not outdated(data, revision) and assessment(data)["decision"] == "clear"

    db.create_function("current_evaluation", 1, current)
    try:
        return db.execute(
            """SELECT j.*,c.name AS company FROM jobs j JOIN companies c
            ON j.company_id=c.id WHERE c.active AND j.duplicate_of IS NULL AND NOT EXISTS
            (SELECT 1 FROM vacancy_checks v WHERE v.job_id=j.id AND v.state<>'active')
            AND NOT EXISTS (SELECT 1 FROM jobs s WHERE s.duplicate_of=j.id AND s.status='submitted')
            AND (j.status='new' OR
            (? AND j.status='scored' AND remote_eligible IN ('confirmed','likely') AND match_score>=?
            AND json_extract(j.llm_rationale_json,'$.cv_report.errors[0]') IS NULL
            AND current_evaluation(j.llm_rationale_json)))
            ORDER BY first_seen_at DESC,j.id DESC LIMIT ?""",
            (not filter_only, threshold, limit),
        ).fetchall()
    finally:
        db.create_function("current_evaluation", 1, None)


async def run(args):
    from backend.dynamic import fingerprint

    threshold = settings.min_match_score
    if not 0 <= threshold <= 100:
        raise ValueError("MIN_MATCH_SCORE debe estar entre 0 y 100")
    profile = load_profile()
    failures = 0
    with closing(database()) as db:
        db.row_factory = sqlite3.Row
        prepare(db)
        jobs = batch(db, fingerprint(profile), threshold, args.limit, args.filter_only)
        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
            for row in jobs:
                try:
                    print(
                        row["id"], await process(db, client, dict(row), profile, threshold, settings.resumes_output_dir, args.filter_only)
                    )
                except BudgetError:
                    raise
                except Exception as exc:
                    failures += 1
                    print(row["id"], type(exc).__name__, str(exc)[:150])
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=-1)
    parser.add_argument("--filter-only", action="store_true")
    raise SystemExit(asyncio.run(run(parser.parse_args())))
