"""Deterministic checks shared by evaluation, retries and the dashboard."""
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Requirement(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    name: str = Field(min_length=1)
    kind: Literal["mandatory", "preferred", "contract", "learnable"]
    status: Literal["met", "equivalent", "missing", "unknown"]
    quote: str
    evidence_ids: list[str]
    explanation: str


def audit(requirements, sources, verified_ids):
    checked = []
    for req in requirements:
        entry = req.model_dump()
        quote = " ".join(req.quote.split())
        valid = bool(quote) and any(quote in source for source in sources)
        ids = list(dict.fromkeys(i for i in req.evidence_ids if i in verified_ids))
        status = req.status
        if req.kind == "contract":
            # A work sample cannot establish availability or legal eligibility.
            ids = []
            if status != "missing":
                status = "unknown"
        if not valid or (status in ("met", "equivalent") and not ids):
            status = "unknown"
        entry.update(quote=quote if valid else "", evidence_ids=ids,
                     status=status, quote_verified=valid)
        checked.append(entry)
    return checked


def assessment(analysis):
    requirements = analysis.get("requirements") or []
    critical = [r for r in requirements if r["kind"] in ("mandatory", "contract")]
    missing = list(analysis.get("missing_critical_requirements") or [])
    missing.extend(r["name"] for r in critical if r["status"] == "missing")
    unknown = [r["name"] for r in critical if r["status"] == "unknown"
               or (r["kind"]=="contract" and r["status"]!="missing" and not r.get("reviewed_at"))]
    if not requirements:
        unknown.append("Sin evaluación detallada de requisitos")
    technical = [r for r in requirements if r["kind"] != "contract"]
    supported = sum(r["status"] in ("met","equivalent") for r in technical)
    return {
        "blockers": list(dict.fromkeys(missing)),
        "pending": list(dict.fromkeys(unknown)),
        "coverage": round(100 * supported / len(technical)) if technical else None,
        "decision": "blocked" if missing else "review" if unknown else "clear",
    }


def priority(job, analysis, threshold, now=None):
    result = assessment(analysis)
    decision = result["decision"]
    if job.get("remote_eligible") == "incompatible":
        decision = "blocked"
    elif decision == "clear" and job.get("remote_eligible") not in ("confirmed", "likely"):
        decision = "review"
    elif decision == "clear" and job["match_score"] < max(75, threshold):
        decision = "below"
    now = now or datetime.now(UTC)
    freshness = 0
    for key in ("published_at", "first_seen_at"):
        try:
            stamp = datetime.fromisoformat(job.get(key) or "")
            age = (now - (stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC))).total_seconds()/3600
        except ValueError:
            continue
        if age >= 0:
            freshness = 10 if age < 24 else 7 if age < 72 else 4 if age < 168 else 0
            break
    value = round(.7 * job["match_score"] + .2 * (result["coverage"] or 0) + freshness)
    return {**result, "decision": decision, "priority": value if decision == "clear" else None,
            "freshness": freshness, "threshold": max(75, threshold)}

