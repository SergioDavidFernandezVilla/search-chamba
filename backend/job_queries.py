import html
import json
import re
from contextlib import closing

from fastapi import HTTPException

from backend import favorites, history
from backend.api_dependencies import connect
from backend.autofill.runner import trusted
from backend.pipeline import final_review, review, strategy
from backend.pipeline.assessment import current_revision, fit_metrics, outdated, priority
from backend.pipeline.cv_quality import digest
from backend.profile import load_profile
from backend.queue_rank import queue_rank
from backend.settings import settings as cfg

base = """ FROM jobs j JOIN companies c ON c.id=j.company_id
           LEFT JOIN applications a ON a.job_id=j.id LEFT JOIN vacancy_checks v ON v.job_id=j.id """


def item(row, projects, revision=None):
    data = dict(row)
    raw = data.pop("llm_rationale_json")
    data["analysis"] = json.loads(raw or "{}")
    if data.get("match_score") is not None:
        from backend.pipeline.scoring import band

        data["analysis"]["band"] = band(data["match_score"])
        data["analysis"].update(priority(data, data["analysis"], cfg.min_match_score, revision=revision))
        result = strategy.evaluate(data, data["analysis"], projects, raw)
        if result:
            data["analysis"]["strategy"] = result
    if data.get("match_score") is None:
        data["analysis"].update(fit_metrics(None, data["analysis"]))
    return {k: v for k, v in data.items() if not k.startswith("strategy_")}


def detail(id):
    with closing(connect()) as db:
        db.execute("BEGIN")
        row = db.execute(
            "SELECT j.*,c.ats,c.name company,coalesce(v.state,'unknown') availability,v.checked_at,v.last_seen,v.closed_at,v.cause,a.notes,a.resume_pdf_path,a.drafted_answers_json"
            + strategy.FIELDS
            + base
            + strategy.JOINS
            + " WHERE j.id=?",
            (id,),
        ).fetchone()
        projects = strategy.catalog(db) if row and row["strategy_ids"] else {}
    if not row:
        raise HTTPException(404, "Vacante no encontrada")
    data = item(row, projects, current_revision())
    data["revision"] = review.revision(row["content_hash"], row["llm_rationale_json"])
    if data["status"] == "submitted":
        with closing(connect()) as archived:
            saved = history.snapshot(archived, id)
        if saved:
            data.update(
                {
                    k: saved[k]
                    for k in ("title", "description", "company", "ats", "location", "url", "match_score", "remote_eligible", "analysis")
                }
            )
            data["analysis"].update(fit_metrics(data.get("match_score"), data["analysis"]))
            data.pop("resume_pdf_path", None)
            data.pop("drafted_answers_json", None)
            data["pdf"] = bool(saved["pdf_sha256"])
            data["can_open"] = False
            data["answers"] = saved["drafts"]
            data["description"] = re.sub("<[^>]+>", "", html.unescape(data["description"]))
            return data
    path = data.pop("resume_pdf_path")
    target = cfg.resumes_output_dir / f"{id}.pdf"
    data["pdf"] = bool(path and str(target) == path and target.is_file() and data["status"] in ("ready_for_review", "submitted", "skipped"))
    report = data["analysis"].get("cv_report")
    if report and data["pdf"] and report.get("sha256") != digest(target):
        data["pdf"] = False
        report["errors"] = ["El PDF cambió después de la validación. Vuelve a generarlo."]
        data["analysis"]["document_quality_score"] = 0
    drafts = data.pop("drafted_answers_json")
    data["answers_revision"] = review.revision(data["revision"], drafts)
    data["answers"] = json.loads(drafts or "[]") if data["pdf"] else []
    data["can_open"] = (
        data["pdf"]
        and not data["analysis"].get("needs_reevaluation")
        and data["status"] == "ready_for_review"
        and data["availability"] not in ("closed", "expired")
        and trusted(data["url"], data["ats"])
    )
    text = html.unescape(data["description"])
    text = re.sub(r"(?i)<(?:br|/p|/div|/li|/h\d)\b[^>]*>", "\n", text)
    data["description"] = re.sub(r"\n\s*\n+", "\n\n", re.sub("<[^>]+>", "", text)).strip()
    return data


def preflight(id: int):
    with closing(connect()) as db:
        return final_review.inspect(db, id, cfg.resumes_output_dir, load_profile(), cfg.min_match_score)


VISIBLE = """((c.active AND j.duplicate_of IS NULL AND NOT EXISTS
    (SELECT 1 FROM jobs s WHERE s.duplicate_of=j.id AND s.status='submitted'))
    OR j.status='submitted')"""
LIST = (
    """SELECT j.id,j.title,j.location,j.status,j.published_at,j.first_seen_at,
    j.remote_eligible,j.match_score,j.llm_rationale_json,c.name company,c.ats,
    coalesce(v.state,'unknown') availability,v.checked_at"""
    + strategy.FIELDS
    + base
    + strategy.JOINS
)


def list_jobs(page=None, size=30, status="all", ats="", region="", tier="", decision="", q="", minimum=0, focus=None, saved_only=False):
    with closing(connect()) as db:
        db.execute("BEGIN")
        revision = current_revision()
        if page is None:
            projects = strategy.catalog(db)
            return [
                item(r, projects, revision)
                for r in db.execute(LIST + " WHERE " + VISIBLE + " ORDER BY j.match_score DESC,j.first_seen_at DESC,j.id")
            ]

        # Compute eligibility with the same rules as detail(), before slicing the queue.
        from datetime import UTC, datetime

        from backend.pipeline.scoring import band

        now = datetime.now(UTC)
        db.create_function("fold", 1, str.casefold)
        db.create_function("band", 1, lambda n: band(n) if n is not None else None)

        def rank(score, remote, published, seen, raw, status):
            if score is None:
                return "{}" if decision else None
            value, choice = queue_rank(score, remote, published, seen, raw, status, now, cfg.min_match_score, revision)
            if decision:
                return json.dumps({"priority": value, "decision": choice})
            return value

        db.create_function("rank_job", 6, rank)
        source = " FROM jobs j JOIN companies c ON c.id=j.company_id WHERE " + VISIBLE
        has_saved = favorites.available(db)
        if saved_only:
            source += " AND j.id IN (SELECT job_id FROM mcp_saved_jobs)" if has_saved else " AND 0"
        args = {}
        for field, key, value in [
            ("j.status", "status", "" if status in ("all", "auto") else status),
            ("c.ats", "ats", ats),
            ("j.remote_eligible", "region", region),
            ("band(j.match_score)", "tier", tier),
        ]:
            if value:
                source += f" AND {field}=:{key}"
                args[key] = value
        if minimum:
            source += " AND j.match_score>=:minimum"
            args["minimum"] = minimum
        if q:
            source += " AND instr(fold(j.title||' '||c.name),:q)>0"
            args["q"] = q.casefold()
        rank_column = "json_extract(info,'$.priority')" if decision else "info"
        ordering = f"""{rank_column} DESC,
            coalesce((julianday(:now)-julianday(published_at))>=0 AND
                     (julianday(:now)-julianday(published_at))<3,0) DESC,
            match_score DESC, first_seen_at DESC, id"""
        args["now"] = now.isoformat()
        if decision and status == "auto":
            source += """ AND json_extract(rank_job(j.match_score,j.remote_eligible,j.published_at,
                j.first_seen_at,j.llm_rationale_json,j.status),'$.decision')=:decision"""
            args["decision"] = decision
        if status == "auto":
            # Pick the first populated tab within the user's search.
            source += " AND j.status=:status"
            status = next(
                (
                    v
                    for v in ("ready_for_review", "scored")
                    if db.execute("SELECT 1" + source + " LIMIT 1", dict(args, status=v)).fetchone()
                ),
                "new",
            )
            args["status"] = status
        ranked = (
            """WITH candidates AS MATERIALIZED (
            SELECT j.id,j.match_score,j.first_seen_at,j.published_at,
            rank_job(j.match_score,j.remote_eligible,j.published_at,j.first_seen_at,j.llm_rationale_json,j.status) info
            """
            + source
            + f"""), numbered AS (
            SELECT id, row_number() OVER (ORDER BY {ordering}) AS pos FROM candidates"""
        )
        if decision and "decision" not in args:
            ranked += " WHERE json_extract(info,'$.decision')=:decision"
            args["decision"] = decision
        # Keep even very large lists of matching identifiers inside SQLite.
        args.update(size=size, offset=(page - 1) * size, focus=focus)
        window = db.execute(
            ranked
            + """),
            bounds AS (SELECT count(*) AS total,
                coalesce(max(CASE WHEN id=:focus THEN pos-1 END),min(:offset,count(*)-1)) / :size AS idx
                FROM numbered)
            SELECT id,total,idx FROM numbered CROSS JOIN bounds
            WHERE pos BETWEEN idx*:size+1 AND (idx+1)*:size ORDER BY pos""",
            args,
        ).fetchall()
        total = window[0]["total"] if window else 0
        page = window[0]["idx"] + 1 if window else 1
        selected = [r["id"] for r in window]
        rows = {}
        if selected:
            projects = strategy.catalog(db)
            marks = ",".join("?" for _ in selected)
            rows = {r["id"]: item(r, projects, revision) for r in db.execute(LIST + f" WHERE j.id IN ({marks})", selected)}
            saved = (
                {r[0] for r in db.execute(f"SELECT job_id FROM mcp_saved_jobs WHERE job_id IN ({marks})", selected)} if has_saved else set()
            )
            for job_id in selected:
                rows[job_id]["saved"] = job_id in saved
        return dict(items=[rows[i] for i in selected], page=page, size=size, total=total, status=status)


def screen_jobs(view):
    """Small projections for the dashboard. Leave the original /jobs contract intact."""
    with closing(connect()) as db:
        db.execute("BEGIN")
        if view == "network":
            rows = db.execute(
                """SELECT j.id,j.title,c.name company,j.status,
                json_extract(j.llm_rationale_json,'$.cv_report.positioning.headline') headline,
                json_extract(j.llm_rationale_json,'$.cv_report.positioning.pitch_es') pitch_es,
                json_extract(j.llm_rationale_json,'$.cv_report.positioning.pitch_en') pitch_en
                FROM jobs j JOIN companies c ON c.id=j.company_id WHERE """
                + VISIBLE
                + " AND j.status NOT IN ('skipped','rejected_filter') ORDER BY j.match_score DESC,j.id"
            )
            return [
                dict(
                    id=r["id"],
                    company=r["company"],
                    title=r["title"],
                    status=r["status"],
                    analysis={"cv_report": {"positioning": {k: r[k] for k in ("headline", "pitch_es", "pitch_en")}}}
                    if r["headline"] or r["pitch_es"] or r["pitch_en"]
                    else {},
                )
                for r in rows
            ]
        if view == "skills":
            rows = db.execute(
                """SELECT j.id,j.title,c.name company,j.status,j.match_score,j.remote_eligible,
                j.published_at,j.first_seen_at,v.state availability,
                json_extract(j.llm_rationale_json,'$.track') track,
                j.llm_rationale_json"""
                + base
                + " WHERE "
                + VISIBLE
                + """ AND j.status IN ('scored','ready_for_review')
                AND v.state='active' AND j.remote_eligible IN ('confirmed','likely')
                AND j.match_score IS NOT NULL ORDER BY j.match_score DESC,j.first_seen_at DESC,j.id"""
            )
            result = []
            revision = current_revision()
            for row in rows:
                data = dict(row)
                analysis = json.loads(data.pop("llm_rationale_json") or "{}")
                if revision is None or outdated(analysis, revision):
                    continue
                data["analysis"] = dict(track=data.pop("track"), requirements=analysis.get("requirements") or [])
                data["analysis"].update(fit_metrics(data.get("match_score"), data["analysis"]))
                result.append(data)
            return result
        projects = strategy.catalog(db)
        rows = db.execute(
            LIST
            + " WHERE "
            + VISIBLE
            + """ AND j.status IN ('new','scored','ready_for_review')
            AND coalesce(v.state,'unknown') NOT IN ('closed','expired')
            AND (j.match_score IS NULL OR j.match_score>=?)
            ORDER BY j.match_score DESC,j.first_seen_at DESC,j.id""",
            (getattr(cfg, "visible_score", 55),),
        )
        result = []
        revision = current_revision()
        for row in rows:
            data = item(row, projects, revision)
            analysis = data["analysis"]
            if analysis.get("decision") == "blocked":
                continue
            data["analysis"] = {
                k: analysis[k]
                for k in (
                    "visible_floor",
                    "review_floor",
                    "track",
                    "decision",
                    "priority",
                    "pending",
                    "strategy",
                    "initial_fit_score",
                    "verified_coverage",
                    "historical_verified_coverage",
                    "historical_evidence_adjusted_fit",
                    "needs_reevaluation",
                    "evidence_adjusted_fit",
                    "document_quality_score",
                    "requires_review",
                )
                if k in analysis
            }
            errors = (analysis.get("cv_report") or {}).get("errors")
            if errors:
                data["analysis"]["cv_report"] = {"errors": errors}
            result.append(data)
        return result
