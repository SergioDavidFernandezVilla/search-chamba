"""Revision hashing, report projection, and redacted report retrieval for MCP CVs."""

import json
import logging
import sqlite3
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from backend import ats_diagnostics as ats2
from backend import history, identities
from backend.pipeline import ats4, ats8
from backend.pipeline.assistant_cv import coverage
from backend.pipeline.ats_inventory import fact_index
from backend.pipeline.ats_keywords import metrics
from backend.pipeline.cv_quality import compact
from backend.pipeline.privacy import redact, sensitive_names
from backend.profile import load_profile


def _rationale_without_overrides(raw):
    try:
        data = json.loads(raw or "{}")
        if isinstance(data, dict):
            data = {k: v for k, v in data.items() if k not in ("keyword_overrides", "cv_report")}
            return json.dumps(data, sort_keys=True)
    except ValueError:
        pass
    return raw


def _overrides_hash(overrides):
    return sha256(json.dumps(overrides or {}, sort_keys=True).encode()).hexdigest()[:16]


def _resolve_email(db, job_id, profile):
    try:
        profile.personal["email"] = identities.resolve(db, job_id, profile.personal["email"])["cv"]
    except sqlite3.OperationalError:
        pass
    return profile


def revision(job, profile, *, legacy=False):
    # Include contact fields and links too, without sending them to the assistant.
    # Exclude keyword_overrides so classifying review terms recalculates metrics without staling saved PDFs.
    value = [
        profile.model_dump(),
        job["id"],
        job["content_hash"],
        job["title"],
        job["description"],
        job["location"],
        job["status"],
        job["llm_rationale_json"] if legacy else _rationale_without_overrides(job["llm_rationale_json"]),
    ]
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def revisions(job, profile):
    valid = {revision(job, profile)}
    data = json.loads(job["llm_rationale_json"] or "{}")
    data.pop("keyword_overrides", None)
    data.pop("cv_report", None)
    states = [job["status"]]
    if job["status"] == "ready_for_review":
        states.append("scored")
    for status in states:
        candidate = dict(job, status=status)
        valid.add(revision(candidate, profile))
        candidate["llm_rationale_json"] = json.dumps(data)
        valid.add(revision(candidate, profile, legacy=True))
    return valid


def refresh_report(db, job, profile, item, packet):
    """Project a new diagnosis over the immutable PDF. Keep the original report and peer review."""
    if item["stale"] or not packet or "diagnosis" not in item:
        return
    data = json.loads(packet)
    analysis = json.loads(job["llm_rationale_json"])
    facts = fact_index(profile)
    keys = item["bullet_ids"]
    if len(keys) != len(data["achievements"]) or not set(keys) <= facts.keys():
        return
    pdf = history.version_pdf(db, job["id"], item["version"])
    try:
        text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages)
    except PdfReadError:
        return False
    body = compact(text)
    from backend.pipeline.document_review import local_wording

    visible = local_wording(profile, keys, packet, item.get("local_achievements"))
    if not all(compact(line) and compact(line) in body for line in visible.values()):
        return
    cv = profile.model_copy(deep=True)
    for group in cv.skills:
        group.items = [t for t in group.items if t in item["skills"] and compact(t) in body]
    if compact(cv.education) not in body:
        cv.education = ""
    cv.languages = {k: v for k, v in cv.languages.items() if compact(k + v) in body}
    for role in cv.experiences:
        if compact(role.role) not in body or compact(role.dates) not in body:
            role.bullets = []
    item["project_bullets"] = [b.id for group in cv.projects for b in group.bullets if b.id in visible]
    index = {key: (value, visible.get(key)) for key, value in facts.items()}
    overrides = analysis.get("keyword_overrides") or {}
    scoped_job = dict(job, keyword_overrides=overrides)
    result = coverage(scoped_job, analysis["requirements"], index, profile, cv)
    item["saved_percent"] = item["percent"]
    item.update(result)
    item["potential"] = ats8.potential(result)
    measured = metrics(scoped_job, analysis["requirements"], text, item["ats"]["checked_fields"], keys, facts, result, overrides=overrides)
    measured.pop("readability")
    item["ats"].update(measured)
    draft = SimpleNamespace(headline=item["headline"], summary=data["summary"], skills=item["skills"])
    physical = dict(sorted(visible.items(), key=lambda pair: body.index(compact(pair[1]))))
    ats4.analyze(item, draft, physical, facts, scoped_job, analysis["requirements"])
    lines = [index[key] for key in keys]
    item["diagnosis"] = ats2.diagnose(item, analysis, draft, lines, item["diagnosis"]["weights"])
    if item.get("screening", {}).get("source") == "public":
        item["screening"]["flags"] = ats2.screening_flags(scoped_job.get("description"))
    else:
        item["screening"] = ats2.screening(db, dict(job), analysis)
    return True


def reports(db, job_id, *, version=None):
    job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job:
        raise LookupError("Vacante inexistente.")
    rows = db.execute(
        """SELECT v.id,v.created_at,r.revision,r.report,d.packet,d.reviewer,d.critique,o.format FROM cv_versions v
        JOIN tailored_cv_reports r ON r.version_id=v.id LEFT JOIN ats_documents d ON d.version_id=v.id
        LEFT JOIN ats_outcomes o ON o.version_id=v.id WHERE v.job_id=? AND (? IS NULL OR v.id=?) ORDER BY v.id DESC""",
        (job_id, version, version),
    ).fetchall()
    if not rows:
        return []
    try:
        profile = _resolve_email(db, job_id, load_profile())
        current = revisions(job, profile)
    except (OSError, ValueError, TypeError, AttributeError):
        current = None
    results = []
    want_hash = None
    if current is not None:
        analysis_overrides = json.loads(job["llm_rationale_json"] or "{}").get("keyword_overrides") or {}
        want_hash = _overrides_hash(analysis_overrides)
    for row in rows:
        try:
            saved = json.loads(row["report"])
            if not isinstance(saved, dict):
                raise ValueError("Invalid stored report")
        except (ValueError, TypeError):
            logging.getLogger(__name__).warning("Unreadable CV report version %s", row["id"])
            if version is not None:
                raise LookupError("El informe de esta versión está dañado.") from None
            continue
        try:
            packet = json.loads(row["packet"]) if row["packet"] else {}
            if not isinstance(packet, dict):
                raise ValueError("Invalid stored packet")
        except (ValueError, TypeError):
            logging.getLogger(__name__).warning("Unreadable CV packet version %s", row["id"])
            packet = None
        try:
            review = json.loads(row["critique"] or "null")
            if review is not None and not isinstance(review, dict):
                raise ValueError("Invalid stored review")
        except (ValueError, TypeError):
            logging.getLogger(__name__).warning("Unreadable CV review version %s", row["id"])
            review = None
        item = dict(
            saved,
            version=row["id"],
            created_at=row["created_at"],
            stale=not current or row["revision"] not in current,
            reviewer=row["reviewer"],
            review=review,
            sent_format=row["format"],
            achievements=packet.get("achievements") if packet is not None else None,
        )
        if packet is None:
            item["refresh_pending"] = True
        if current is not None and packet is not None:
            try:
                ats = item.get("ats") or {}
                old_fit = (item.get("diagnosis") or {}).get("version") == 6
                if old_fit or item.get("semantic_version") != ats4.VERSION or ats.get("overrides_hash") != want_hash:
                    refreshed = deepcopy(item)
                    if refresh_report(db, job, profile, refreshed, row["packet"]):
                        if isinstance(refreshed.get("ats"), dict):
                            refreshed["ats"]["overrides_hash"] = want_hash
                            refreshed["keyword_overrides"] = analysis_overrides
                        item = refreshed
                    else:
                        item["refresh_pending"] = True
            except (ValueError, TypeError, KeyError, AttributeError, LookupError):
                logging.getLogger(__name__).warning("Unable to refresh CV report version %s", row["id"])
                item["refresh_pending"] = True
        item.pop("local_achievements", None)
        results.append(item)
    return results


def public_report(report):
    return redact(
        {
            k: v
            for k, v in report.items()
            if k not in ("skills", "bullet_ids", "headline", "achievements", "project_bullets", "local_achievements")
        },
        sensitive_names(load_profile()),
    )
