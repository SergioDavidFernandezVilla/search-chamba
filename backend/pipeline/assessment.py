"""Deterministic checks shared by evaluation, retries and the dashboard."""

import re
import sqlite3
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from yaml import YAMLError

from . import taxonomy


class Requirement(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    name: str = Field(min_length=1)
    kind: Literal["mandatory", "preferred", "contract", "learnable"]
    status: Literal["met", "equivalent", "missing", "unknown"]
    quote: str
    evidence_ids: list[str]
    explanation: str
    keywords: list[str] = Field(default_factory=list, max_length=12)


TECH = taxonomy.tech_pattern()
SEP = r"(?:\s*(?:and/or|/|\bor\b|\bo\b)\s*)"
GROUP = re.compile(r"(?<!\w)" + TECH + "(?:" + SEP + TECH + r")*(?!\w)", re.I)
ALIASES = taxonomy.aliases()
_UNSPECIFIED_REVISION = object()


def versionless(text):
    return re.sub(
        r"(?i)(?<!\w)(C\+\+|C#|Java|Python|React|WebGL|Vulkan|Go|TypeScript|Postgres(?:ql)?|Node\.?js)(?:[ \t]*v?\d+(?:\.\d+)*)(?!\w)",
        r"\1",
        text,
    )


def alternatives(text):
    text = versionless(
        re.sub(
            r"(?i)\b(?:as you go|go[- ](?:to|live|ahead|back|out|further|through|beyond)|react to|swift (?:response|support)|rest of)\b",
            " ",
            text,
        )
    )
    series = r"(?<!\w)" + TECH + r"(?:\s*,\s*" + TECH + r")+\s*,?\s+(?:or|o)\s+" + TECH + r"(?!\w)"
    return re.sub(series, lambda m: "/".join(re.findall(TECH, m.group(), re.I)), text, flags=re.I)


def technologies(text):
    for group in GROUP.finditer(alternatives(text)):
        yield {ALIASES.get(term, term) for term in re.split(SEP, group.group().casefold())}


def requirement_companions(requirements):
    """Same quoted-clause context for automatic and manual evidence verification."""
    companions = {}
    for item in requirements:
        citation = " ".join(item.quote.split())
        groups = list(technologies(item.name))
        if len(groups) == 1 and len(groups[0]) == 1 and item.kind != "contract":
            companions.setdefault((citation, item.kind), set()).update(groups[0])
    return companions


def audit(requirements, sources, verified_ids, profile=None):
    checked = []
    companions = requirement_companions(requirements)
    for req in requirements:
        entry = req.model_dump()
        entry["keywords"] = [
            term
            for term in req.keywords
            if 1 < len(term) <= 60
            and re.fullmatch(r"[\w+#./ -]+", term)
            and re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", req.quote, re.I)
        ]
        quote = " ".join(req.quote.split())
        valid = bool(quote) and any(quote in source for source in sources)
        ids = list(dict.fromkeys(i for i in req.evidence_ids if i in verified_ids))
        status = req.status
        if status in ("met", "equivalent") and req.kind != "contract":
            from .semantics import verify

            ids, link = (
                verify(req, ids, verified_ids, technologies, companions.get((quote, req.kind), ()))
                if isinstance(verified_ids, dict)
                else ([], "unsupported")
            )
            entry["evidence_relation"] = link
            if not ids:
                entry["explanation"] = "Revisa la evidencia. Los logros citados no acreditan el requisito completo."
        if req.kind == "contract":
            # A work sample cannot establish availability or legal eligibility.
            ids = []
            if status != "missing":
                status = "unknown"
        if not valid or (status in ("met", "equivalent") and not ids):
            status = "unknown"
        entry.update(quote=quote if valid else "", evidence_ids=ids, status=status, quote_verified=valid)
        if profile is not None and isinstance(verified_ids, dict):
            from .profile_evidence import enrich

            enrich(entry, profile, verified_ids, technologies)
        checked.append(entry)
    return checked


def assessment(analysis):
    requirements = analysis.get("requirements") or []
    critical = [r for r in requirements if r["kind"] in ("mandatory", "contract")]
    missing = list(analysis.get("missing_critical_requirements") or [])
    missing.extend(r["name"] for r in critical if r["status"] == "missing")
    unknown = [
        r["name"]
        for r in critical
        if r["status"] == "unknown" or (r["kind"] == "contract" and r["status"] != "missing" and not r.get("reviewed_at"))
    ]
    unknown.extend(r["name"] + " · Override manual sin acreditación semántica" for r in critical if r.get("manual_override"))
    if (analysis.get("ats3") or {}).get("unreviewed"):
        from .ats_inventory import pending_mandatory_terms

        unknown.extend(pending_mandatory_terms(analysis))
    if not requirements:
        unknown.append("Sin evaluación detallada de requisitos")
    technical = [r for r in requirements if r["kind"] != "contract"]
    weights = {"mandatory": 4, "preferred": 2, "learnable": 1}
    total = sum(weights.get(r["kind"], 1) for r in technical)
    supported = sum(
        weights.get(r["kind"], 1) for r in technical if r["status"] in ("met", "equivalent") and not r.get("manual_override")
    )
    return {
        "blockers": list(dict.fromkeys(missing)),
        "pending": list(dict.fromkeys(unknown)),
        "coverage": round(100 * supported / total) if total else None,
        "decision": "blocked" if missing else "review" if unknown else "clear",
    }


def fit_metrics(score, analysis, coverage=None):
    """Separate initial fit, verified evidence and documentary conformity (integrity, readability, length)."""
    if coverage is None:
        coverage = assessment(analysis)["coverage"]
    report = analysis.get("cv_report") or {}
    quality = (report.get("ats") or {}).get("readability")
    if report.get("errors") and (report.get("sha256") or quality is not None):
        quality = 0
    elif quality is None and report.get("sha256") and report.get("pages") == 1 and report.get("errors") == []:
        quality = 100
    adjusted = round(score * (coverage or 0) / 100) if score is not None else None
    stale = bool(analysis.get("needs_reevaluation"))
    return dict(
        initial_fit_score=score,
        verified_coverage=None if stale else coverage,
        evidence_adjusted_fit=None if stale else adjusted,
        historical_verified_coverage=coverage if stale else None,
        historical_evidence_adjusted_fit=adjusted if stale else None,
        document_quality_score=quality,
    )


def outdated(analysis, profile_revision=None):
    from backend.history import VERSION

    if profile_revision is not None and analysis.get("profile_revision") != profile_revision:
        return True
    return not isinstance(analysis.get("requirements"), list) or analysis.get("algorithm") != VERSION


def age_bonus(published, seen, now=None):
    now = now or datetime.now(UTC)
    freshness = 0
    for value in (published, seen):
        if not value:
            continue
        try:
            stamp = datetime.fromisoformat(value)
            age = (now - (stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC))).total_seconds() / 3600
        except ValueError:
            continue
        if age >= 0:
            freshness = 10 if age < 24 else 7 if age < 72 else 4 if age < 168 else 0
            break
    return freshness


def base_score(score, coverage):
    return 0.7 * score + 0.2 * (coverage or 0)


def current_revision():
    from backend.dynamic import fingerprint
    from backend.profile import load_profile

    try:
        profile = load_profile() if callable(load_profile) else None
        return fingerprint(profile) if hasattr(profile, "model_dump") else None
    except (OSError, ValueError, YAMLError, sqlite3.Error):
        return None


def priority(job, analysis, threshold, now=None, revision=_UNSPECIFIED_REVISION):
    result = assessment(analysis)
    decision = result["decision"]
    # Omitted revision is reserved for historical/internal projections; explicit None is unverifiable.
    invalid_revision = revision is None or outdated(analysis, None if revision is _UNSPECIFIED_REVISION else revision)
    if job.get("status") in ("scored", "ready_for_review") and invalid_revision:
        decision = "blocked" if job.get("remote_eligible") == "incompatible" else "review"
        result.update(needs_reevaluation=True, blockers=[], pending=["Evaluación anterior. Reevalúa antes de preparar el CV."])
    elif job.get("remote_eligible") == "incompatible":
        decision = "blocked"
    elif decision == "clear" and job.get("remote_eligible") not in ("confirmed", "likely"):
        decision = "review"
    elif decision == "clear" and job["match_score"] < threshold:
        decision = "below"
    freshness = age_bonus(job.get("published_at"), job.get("first_seen_at"), now)
    from backend.settings import settings

    prioritize = decision in ("clear", "below") and job["match_score"] >= getattr(settings, "priority_score", 75)
    value = round(base_score(job["match_score"], result["coverage"]) + freshness)
    return {
        **result,
        **fit_metrics(job["match_score"], dict(analysis, needs_reevaluation=bool(result.get("needs_reevaluation"))), result["coverage"]),
        "requires_review": decision in ("review", "blocked"),
        "decision": decision,
        "priority": value if prioritize else None,
        "freshness": freshness,
        "threshold": threshold,
        "visible_floor": getattr(settings, "visible_score", 55),
        "review_floor": getattr(settings, "review_score", 60),
        "priority_floor": getattr(settings, "priority_score", 75),
    }
