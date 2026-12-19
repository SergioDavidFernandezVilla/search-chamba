"""Conversion cohorts from milestones and frozen metadata only."""

from collections import defaultdict
from datetime import UTC, datetime
from math import sqrt
from statistics import median
from typing import Any, Literal

from backend.learning import MATURITY, MIN_GROUP, score_band

Dimension = Literal["track", "channel", "referral", "narrative", "projects", "answers", "timing", "ats", "band", "version"]
Metric = Literal["positive", "interview", "technical", "final", "offer", "hired"]
STEPS = ("submitted", "positive", "screen", "technical", "final", "offer", "hired")
MILESTONES = (*STEPS, "interview", "reply", "rejected", "withdrawn", "unanswered")
INTERVIEWS = {"screen", "technical", "final"}


def capture(db, job_id, data, has_cv, stale):
    """Only called during the original submission transaction."""
    channel = db.execute("SELECT channel,referral FROM job_channels WHERE job_id=?", (job_id,)).fetchone()
    report = data["analysis"].get("cv_report") or {}
    story = (report.get("positioning") or {}).get("story") or {}
    age = db.execute("SELECT (julianday(?)-julianday(?))*24", (data["submitted_at"], data["published_at"])).fetchone()[0]
    timing = None if age is None or age < 0 else "day" if age < 24 else "three" if age < 72 else "later"
    projects = None if stale else ("linked" if data["public_projects"] else "unlinked")
    reviewed = any(a.get("reviewed") is True for a in data["drafts"])
    db.execute(
        """INSERT INTO submission_strategy(job_id,channel,referral,narrative,projects,answers,timing)
        VALUES(?,?,?,?,?,?,?)""",
        (
            job_id,
            *(channel or (None, None)),
            story.get("mode") if has_cv else None,
            projects,
            ("reviewed" if reviewed else "no_review") if has_cv else None,
            timing,
        ),
    )


QUERY = """
SELECT a.job_id, julianday(:now)-julianday(a.submitted_at) age,
 f.track,f.ats,f.score,s.channel,s.referral,s.narrative,s.projects,s.answers,s.timing,
 substr(h.pdf_sha256,1,12) version,e.stage,
 (julianday(e.recorded_at)-julianday(a.submitted_at))*24 hours
FROM applications a JOIN jobs j ON j.id=a.job_id
LEFT JOIN application_features f ON f.job_id=a.job_id
LEFT JOIN submission_strategy s ON s.job_id=a.job_id
LEFT JOIN submission_snapshots h ON h.job_id=a.job_id
LEFT JOIN application_events e ON e.job_id=a.job_id
 AND julianday(e.recorded_at) BETWEEN julianday(a.submitted_at) AND julianday(:now)
WHERE j.status='submitted' AND julianday(a.submitted_at)<=julianday(:now)
 AND (:since IS NULL OR julianday(a.submitted_at)>=julianday(:since))
ORDER BY a.job_id,julianday(e.recorded_at),e.id
"""


def milestones(events):
    # Only positive interest and an offer can be inferred from later stages.
    order = {"submitted": 0}
    rejected_after = None
    delay = None
    for i, (stage, hours) in enumerate(events, 1):
        if stage in INTERVIEWS | {"offer", "hired", "positive"}:
            order.setdefault("positive", i)
        if stage in INTERVIEWS:
            order.setdefault("interview", i)
        if stage == "hired":
            order.setdefault("offer", i)
        if stage in INTERVIEWS | {"offer", "hired", "positive", "reply", "rejected"}:
            order.setdefault("reply", i)
            if delay is None:
                delay = hours
        if stage == "rejected" and rejected_after is None:
            rejected_after = next(s for s in reversed(STEPS) if s in order)
        order.setdefault(stage, i)
    if "reply" not in order and "withdrawn" not in order:
        order["unanswered"] = 0
    return order, rejected_after, delay


def interval(k, n):
    if not n:
        return None
    z = 1.96
    p = k / n
    center = p + z * z / (2 * n)
    margin = z * sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return [round(max(0, min(100, 100 * x / (1 + z * z / n))), 1) for x in (center - margin, center + margin)]


def report(db, dimension: Dimension, metric: Metric, since=None, mature=True, now=None):
    now = now or datetime.now(UTC)
    cases: dict[Any, Any] = {}
    query = db.execute(QUERY, dict(now=now.isoformat(), since=since.isoformat() if since else None))
    names = [d[0] for d in query.description]
    for raw in query:
        row = dict(zip(names, raw))
        key = score_band(row["score"]) if dimension == "band" else row[dimension]
        case = cases.setdefault(row["job_id"], (key or "unknown", row["age"], []))
        if row["stage"]:
            case[2].append((row["stage"], row["hours"]))
    groups = defaultdict(list)
    counts = dict.fromkeys(MILESTONES, 0)
    rejected = dict.fromkeys(STEPS[:-1], 0)
    transitions = dict.fromkeys(STEPS[1:], 0)
    recent = 0
    delays = []
    for key, age, events in cases.values():
        if age < MATURITY:
            recent += 1
            if mature:
                continue
        order, loss, delay = milestones(events)
        groups[key].append(order)
        for step in counts:
            counts[step] += int(step in order)
        if loss in rejected:
            rejected[loss] += 1
        if delay is not None:
            delays.append(delay)
        for a, b in zip(STEPS, STEPS[1:]):
            if a in order and b in order and order[b] >= order[a]:
                transitions[b] += 1
    rows = []
    for key, items in groups.items():
        n = len(items)
        k = sum(metric in item for item in items)
        rows.append(
            dict(
                key=key,
                total=n,
                success=k,
                rate=round(100 * k / n, 1),
                interval=interval(k, n),
                interviews=sum("interview" in item for item in items),
                offers=sum("offer" in item for item in items),
            )
        )
    return dict(
        counts=counts,
        rejected=rejected,
        transitions=transitions,
        steps=STEPS,
        median_hours=round(median(delays), 1) if delays else None,
        recent=recent,
        maturity=MATURITY,
        minimum=MIN_GROUP,
        groups=sorted(rows, key=lambda r: (r["key"] == "unknown", -r["total"], r["key"])),
    )
