"""Summaries of assessments, without sending raw model responses to clients."""

import json

from backend.pipeline.assessment import priority
from backend.settings import settings


def identity(raw):
    provider = raw.get("provider") or "Sin identificar"
    return ("DeepSeek" if provider == "api.deepseek.com" else provider, raw.get("resolved_model") or raw.get("model") or "Sin versión")


def comparison(db, job_id):
    from backend.mcp_tools import text

    job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job:
        raise LookupError("Vacante no encontrada.")
    items = []

    def append(score, geo, raw, content_hash, current, archived_at=None):
        if score is None:
            return
        data = json.loads(raw or "{}")
        engine, model = identity(data)
        rank = priority(dict(job, status="scored", match_score=score, remote_eligible=geo), data, settings.min_match_score)
        evidence = data.get("ats3", {})
        items.append(
            dict(
                current=current,
                engine=text(engine),
                model=text(model),
                ats3=dict(
                    version=evidence.get("version"),
                    checked_at=evidence.get("checked_at"),
                    terms=evidence.get("terms"),
                    missing=evidence.get("missing_quotes"),
                    pending=len(evidence.get("unreviewed", [])),
                    uncertain=evidence.get("uncertain"),
                )
                if evidence
                else None,
                evaluated_at=data.get("evaluated_at"),
                archived_at=archived_at,
                same_content=content_hash == job["content_hash"],
                profile_revision=data.get("profile_revision"),
                score=score,
                remote_eligible=geo,
                decision=rank["decision"],
                coverage=rank["coverage"],
                reasons=[text(s, 200) for s in (rank["blockers"] + rank["pending"])[:8]],
                matched=[text(s, 150) for s in data.get("matched_requirements", [])[:8]],
                components=[
                    data.get(k)
                    for k in ("core_stack_match", "domain_and_systems_match", "seniority_and_scope_fit", "nice_to_have_and_bonus")
                ],
            )
        )

    append(job["match_score"], job["remote_eligible"], job["llm_rationale_json"], job["content_hash"], True)
    for row in db.execute(
        """SELECT * FROM assessment_history WHERE job_id=? AND match_score IS NOT NULL
                             ORDER BY id DESC LIMIT 20""",
        (job_id,),
    ):
        append(row["match_score"], row["remote_eligible"], row["analysis"], row["content_hash"], False, row["captured_at"])
    return dict(job_id=job_id, items=items[:20])


def outcomes(db, since):
    groups = {}
    for raw, interviewed in db.execute(
        """SELECT j.llm_rationale_json,
        EXISTS(SELECT 1 FROM application_events e WHERE e.job_id=j.id AND e.stage IN ('screen','technical','final'))
        FROM applications a JOIN jobs j ON j.id=a.job_id WHERE j.status='submitted'
        AND a.submitted_at IS NOT NULL AND (?='' OR julianday(a.submitted_at)>=julianday(?))""",
        (since, since),
    ):
        key = identity(json.loads(raw or "{}"))
        group = groups.setdefault(key, dict(engine=key[0], model=key[1], total=0, interviews=0))
        group["total"] += 1
        group["interviews"] += interviewed
    return list(groups.values())
