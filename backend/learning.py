"""Aggregate outcome signals without loading application notes, profiles or PDFs."""

from collections import defaultdict
from datetime import UTC, datetime

MIN_GROUP = 12
MATURITY = 14
MIN_POSITIVES = 3

QUERY = """
WITH milestones AS (
 SELECT a.job_id,
        max(CASE WHEN e.stage IN ('screen','technical','final') THEN 1 ELSE 0 END) interview,
        max(CASE WHEN e.stage IN ('offer','hired') THEN 1 ELSE 0 END) offer,
        max(CASE WHEN e.stage IN ('reply','positive','screen','technical','final','offer','hired','rejected')
            THEN 1 ELSE 0 END) response,
        max(e.id) latest
 FROM applications a LEFT JOIN application_events e ON e.job_id=a.job_id
   AND julianday(e.recorded_at) BETWEEN julianday(a.submitted_at) AND julianday(:now)
 WHERE a.submitted_at IS NOT NULL GROUP BY a.job_id
)
SELECT julianday(:now)-julianday(a.submitted_at),
       CASE WHEN f.job_id IS NULL THEN json_extract(j.llm_rationale_json,'$.track') ELSE f.track END,
       CASE WHEN f.job_id IS NULL THEN c.ats ELSE f.ats END,
       CASE WHEN f.job_id IS NULL THEN j.match_score ELSE f.score END,
       m.response,m.interview,m.offer,last.stage,f.job_id IS NULL
FROM milestones m JOIN applications a ON a.job_id=m.job_id
JOIN jobs j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id
LEFT JOIN application_events last ON last.id=m.latest
LEFT JOIN application_features f ON f.job_id=m.job_id
WHERE j.status='submitted'
"""


def counts():
    return dict(total=0, responses=0, interviews=0, offers=0, both=0)


def score_band(score):
    if score is None:
        return "unknown"
    return "85–100" if score >= 85 else "75–84" if score >= 75 else "60–74" if score >= 60 else "0–59"


def adjustment(group, total):
    """Contrast mutually exclusive samples. Shrink small differences toward zero."""
    n, rest = group["total"], total["total"] - group["total"]
    if min(n, rest) < MIN_GROUP or total["interviews"] + total["offers"] - total["both"] < MIN_POSITIVES:
        return None

    def value(row):
        # An offer without a recorded interview is still a positive outcome.
        return row["interviews"] + 2 * row["offers"] - row["both"]

    diff = value(group) / n - (value(total) - value(group)) / rest
    reliability = min(n, rest) / (min(n, rest) + MIN_GROUP)
    return max(-5, min(5, round(20 * diff * reliability)))


def report(db, days=180, now=None):
    now = now or datetime.now(UTC)
    overall = counts()
    dimensions = {key: defaultdict(counts) for key in ("track", "ats", "band")}
    recent = withdrawn = legacy = 0
    for age, track, ats, score, response, interview, offer, latest, old in db.execute(QUERY, {"now": now.isoformat()}):
        if age is None or age < 0 or (days and age > days):
            continue
        if latest == "withdrawn" and not (interview or offer):
            withdrawn += 1
            continue
        if age < MATURITY:
            recent += 1
            continue
        legacy += old
        for row in (
            overall,
            dimensions["track"][track or "unknown"],
            dimensions["ats"][ats or "unknown"],
            dimensions["band"][score_band(score)],
        ):
            row["total"] += 1
            row["responses"] += response
            row["interviews"] += interview
            row["offers"] += offer
            row["both"] += interview * offer
    groups = {}
    for dimension, buckets in dimensions.items():
        known = {k: overall[k] - buckets.get("unknown", {}).get(k, 0) for k in overall}
        groups[dimension] = [
            dict(key=key, **stats, delta=adjustment(stats, known) if key != "unknown" else None)
            for key, stats in sorted(buckets.items(), key=lambda pair: (-pair[1]["total"], pair[0]))
        ]
    return dict(
        days=days,
        maturity=MATURITY,
        minimum=MIN_GROUP,
        positives=MIN_POSITIVES,
        overall=overall,
        groups=groups,
        recent=recent,
        withdrawn=withdrawn,
        legacy=legacy,
    )
