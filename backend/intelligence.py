"""Offline evaluation. Recommendations never overwrite production settings."""

import json
import re
from collections import defaultdict
from math import ceil
from statistics import median

from backend import evaluation, learning
from backend.pipeline.ghost_filter import norm


def provider_stats(run, common):
    times = sorted(run.get("latency_ms", {})[key] for key in common if key in run.get("latency_ms", {}))
    return dict(
        provider=run["provider"],
        model=run.get("resolved_model") or run["model"],
        attempted=len(run["scores"]) + len(run.get("errors", {})),
        errors=len(run.get("errors", {})),
        p50=median(times) if times else None,
        p95=times[ceil(0.95 * len(times)) - 1] if times else None,
        cost_per_success=run["cost_usd"] / len(run["scores"]) if run.get("cost_usd") is not None and run["scores"] else None,
    )


def calibrate(labels, scores, threshold):
    """Cross-fit an F1 threshold. Each held-out label is used for testing only in its fold."""
    keys = labels.keys() & scores.keys()
    groups = [[k for k in keys if bool(labels[k]) == positive] for positive in (True, False)]
    if len(keys) < 30 or min(map(len, groups)) < 5:
        return None
    folds = {k: i % 5 for group in groups for i, k in enumerate(sorted(group, key=evaluation.fingerprint))}

    def choose(train):
        def objective(t):
            predicted = {k for k in train if scores[k] >= t}
            truth = {k for k in train if labels[k]}
            return (2 * len(predicted & truth) / (len(predicted) + len(truth)), -abs(t - threshold), t)

        return max(range(101), key=objective)

    predictions = {}
    for fold in range(5):
        limit = choose({k for k in keys if folds[k] != fold})
        predictions.update({k: int(scores[k] >= limit) for k in keys if folds[k] == fold})
    test = evaluation.metrics(labels, predictions, 1)
    return dict(
        suggested=choose(keys),
        current=threshold,
        precision=test["precision"],
        recall=test["recall"],
        fp=len(test["fp"]),
        fn=len(test["fn"]),
        n=test["n"],
    )


def sources(db):
    mature = {r["key"]: r for r in learning.report(db, days=0)["groups"]["ats"]}
    rows = db.execute("""WITH spend AS (
        SELECT job_id,count(*) calls,count(estimated_usd) priced,sum(estimated_usd) usd
        FROM ai_calls WHERE purpose IN ('production','maintenance') GROUP BY job_id)
        SELECT c.ats,count(*),count(j.match_score),
               sum(CASE WHEN j.remote_eligible IN ('confirmed','likely') THEN 1 ELSE 0 END),
               sum(j.status='submitted'),sum(coalesce(s.calls,0)),sum(coalesce(s.priced,0)),sum(s.usd)
        FROM jobs j JOIN companies c ON c.id=j.company_id LEFT JOIN spend s ON s.job_id=j.id
        WHERE j.duplicate_of IS NULL GROUP BY c.ats ORDER BY count(*) DESC,c.ats""")
    result = []
    for ats, total, scored, remote, submitted, calls, priced, usd in rows:
        past = mature.get(ats, {})
        n = past.get("total", 0)
        interviews = past.get("interviews", 0)
        result.append(
            dict(
                ats=ats,
                total=total,
                scored=scored,
                remote=remote,
                submitted=submitted,
                mature=n,
                interviews=interviews,
                offers=past.get("offers", 0),
                rate=interviews / n if n >= learning.MIN_GROUP else None,
                calls=calls,
                cost=usd if calls == priced else None,
            )
        )
    return result


def duplicates(db, limit=20):
    """Flag similar listings for review only. Never merge applications or alter their status."""
    buckets = defaultdict(list)
    rows = db.execute("""SELECT c.name,c.ats,j.id,j.title,j.location,j.description,j.url FROM jobs j
        JOIN companies c ON c.id=j.company_id WHERE j.duplicate_of IS NULL AND j.status NOT IN ('skipped','rejected_filter') AND c.active=1
        ORDER BY c.id,j.id""")
    for company, ats, key, title, location, description, url in rows:
        company = re.sub(r"\s+(?:inc|llc|ltd|corp|limited|sa de cv)$", "", norm(company))
        role = set(norm(title).split()) - {"remote", "hybrid", "remoto", "the", "de", "en", "and"}
        if not role or not company:
            continue
        buckets[company].append((ats, key, title, location, description, url, role))
    found = []
    for company, items in buckets.items():
        if len(items) < 2:
            continue
        signatures = {}
        for i, (ats, key, title, loc, body, url, role) in enumerate(items):
            for other, prev, job, region, text, link, tokens in items[:i]:
                if len(tokens & role) / len(tokens | role) < 0.5:
                    continue
                if url.startswith("https://") and url == link:
                    similarity = 1
                else:
                    for idx, desc in ((key, body), (prev, text)):
                        if idx not in signatures:
                            words = norm(desc[:16000]).split()
                            signatures[idx] = {hash(t) for t in zip(words, words[1:], words[2:])}
                    a, b = signatures[key], signatures[prev]
                    if min(len(a), len(b)) < 25:
                        continue
                    common = len(a & b)
                    similarity = common / (len(a) + len(b) - common)
                if similarity >= 0.8:
                    found.append(
                        dict(
                            company=company,
                            similarity=round(similarity, 3),
                            left=dict(id=prev, title=job, ats=other, location=region),
                            right=dict(id=key, title=title, ats=ats, location=loc),
                        )
                    )
    found.sort(key=lambda r: (-r["similarity"], r["left"]["id"], r["right"]["id"]))
    return dict(total=len(found), pairs=found[:limit])


def diagnostics(db):
    root = evaluation.folder()
    reference = None
    if (root / "labels.json").exists():
        labels = {k: v["fit"] for k, v in evaluation.load(root / "labels.json").items() if v.get("source") == "assistant"}
        if labels:
            scores = evaluation.load(root / "historical.json")["scores"]
            m = evaluation.metrics(labels, scores, evaluation.settings.min_match_score)
            reference = dict(
                n=m["n"],
                fp=len(m["fp"]),
                fn=len(m["fn"]),
                threshold=evaluation.settings.min_match_score,
                precision=m["precision"],
                recall=m["recall"],
                top=m["precision_at_10"],
            )
    return dict(sources=sources(db), duplicates=duplicates(db), reference=reference, minimum=learning.MIN_GROUP)


def rank_experiment(db, name, labels):
    """Compare fixed orderings without changing queue eligibility or tuning on the holdout."""
    rows = db.execute("SELECT job_id,prediction,reason FROM calibration_cases WHERE dataset=? ORDER BY prediction DESC", (name,)).fetchall()
    if len(rows) < 10 or len(rows) != len(labels) or not any(labels.values()) or any(not row[2] for row in rows):
        return []
    features = {str(key): json.loads(raw) for key, _, raw in rows}
    if any(f["score"] is None or f["coverage"] is None for f in features.values()):
        return []
    results = []
    for name, weight in [("Orden revisado", None), ("Más afinidad", 0.8), ("Equilibrado", 0.7), ("Más evidencia", 0.5)]:
        order = list(features)
        if weight is not None:

            def value(key):
                f = features[key]
                return round(weight * f["score"] + (0.9 - weight) * f["coverage"] + f["freshness"])

            order.sort(key=value, reverse=True)
        metrics = evaluation.metrics(labels, {key: -i for i, key in enumerate(order)}, -9)
        results.append(dict(name=name, top=metrics["precision_at_10"], ndcg=metrics["ndcg_at_10"]))
    return results
