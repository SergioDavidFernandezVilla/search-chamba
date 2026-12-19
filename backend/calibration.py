"""Frozen human review samples. Keep answers independent of production decisions."""

import json
from collections import defaultdict
from datetime import UTC, datetime
from itertools import zip_longest
from threading import Lock
from uuid import uuid4

from fastapi import HTTPException

from backend import ai_usage, evaluation
from backend.settings import settings

lock = Lock()


def stratified(items, size):
    """Take one item per stratum per round, redistributing unused slots."""
    groups = defaultdict(list)
    for group, row in items:
        groups[group].append(row)
    rows = []
    for batch in zip_longest(*groups.values()):
        rows.extend(item for item in batch if item is not None)
        if len(rows) >= size:
            break
    return rows[:size]


def reserved(db):
    return {r[0] for r in db.execute("SELECT content_hash FROM calibration_cases WHERE dataset='validation'")}


def candidates(db, stage):
    excluded = reserved(db)
    if stage == "validation":
        excluded.update(r[0] for r in db.execute("SELECT content_hash FROM calibration_cases"))
        excluded.update(r[0] for r in db.execute("SELECT content_hash FROM jobs WHERE id IN (SELECT job_id FROM ai_calls)"))
        path = evaluation.folder() / "cases.json"
        if path.exists():
            excluded.update(c["content_hash"] for c in evaluation.load(path))
        extra = evaluation.folder() / "field" / "cases.json"
        if extra.exists():
            excluded.update(c["content_hash"] for c in evaluation.load(extra))
    for row in db.execute(
        """SELECT id,content_hash,title,location,coalesce(description,''),
            match_score,status,remote_eligible,coalesce(json_extract(llm_rationale_json,'$.summary'),'unknown'),company_id
            FROM jobs WHERE duplicate_of IS NULL OR (?='prefilter' AND status='rejected_filter')
            ORDER BY content_hash,id""",
        (stage,),
    ):
        key = row[1]
        if key in excluded:
            continue
        excluded.add(key)
        base = tuple(row[:5])
        score, status, geo, reason, company = row[5:]
        if stage == "prefilter" and status == "rejected_filter":
            yield (0, reason), (*base, 0, reason)
        elif stage == "prefilter" and score is not None:
            yield (1, company), (*base, 1, "passed")
        elif stage == "eligibility" and geo:
            yield geo, (*base, int(geo in ("confirmed", "likely")), geo)
        elif stage == "validation" and score is not None:
            yield (score // 20, geo), (*base, score, "technical")


def reasons(db, name):
    return [
        dict(r)
        for r in db.execute(
            """SELECT coalesce(reason,'Sin desglose') reason,
        count(*) total,count(label) reviewed,coalesce(sum(label),0) missed
        FROM calibration_cases WHERE dataset=? AND prediction=0 GROUP BY reason ORDER BY total DESC""",
            (name,),
        )
    ]


def acceptance(m, total, stage):
    if not total or m["n"] < total:
        return "Faltan etiquetas"
    if stage == "prefilter":
        reviewed = m["n"] - m["tp"] - len(m["fp"])
        if reviewed < 30:
            return "Muestra insuficiente"
        ok = len(m["fn"]) / reviewed <= 0.05
    elif stage == "ranking":
        if total < 10:
            return "Muestra insuficiente"
        ok = m["precision_at_10"] >= 0.8
    else:
        if total < 30 or m["recall"] is None:
            return "Muestra insuficiente"
        ok = (m["precision"] or 0) >= 0.8 and m["recall"] >= 0.8
    return "Cumple" if ok else "Revisar"


def snapshot(db, stage, context, ids=None):
    name = "validation" if stage == "validation" else stage + "-" + uuid4().hex[:12]
    fields = "SELECT id,content_hash,title,location,coalesce(description,'') FROM jobs "
    with db:
        if stage != "technical":
            db.execute("BEGIN")
        if stage == "technical":
            try:
                excluded = reserved(db)
                field = evaluation.folder() / "field" / "cases.json"
                if field.exists():
                    excluded.update(c["content_hash"] for c in evaluation.load(field))
                evaluation.sample(db, evaluation.folder(), 120, excluded=excluded)
            except (ValueError, FileExistsError) as exc:
                raise HTTPException(409, "La muestra ya existe o faltan puntuaciones.") from exc
            return stage
        if stage == "ranking":
            if not ids or len(set(ids)) != len(ids):
                raise HTTPException(422, "Selecciona vacantes distintas.")
            rows = []
            from backend.pipeline.assessment import age_bonus, assessment

            instant = datetime.now(UTC)
            for position, key in enumerate(ids, 1):
                row = db.execute(fields + "WHERE id=?", (key,)).fetchone()
                if not row:
                    raise HTTPException(409, "Actualiza Hoy y vuelve a intentarlo.")
                score, published, seen, raw = db.execute(
                    """SELECT match_score,published_at,first_seen_at,
                    llm_rationale_json FROM jobs WHERE id=?""",
                    (key,),
                ).fetchone()
                features = dict(
                    score=score, coverage=assessment(json.loads(raw or "{}"))["coverage"], freshness=age_bonus(published, seen, instant)
                )
                rows.append((*row, -position, json.dumps(features)))
        elif stage == "prefilter":
            pool = list(candidates(db, stage))
            rows = []
            for passed in (0, 1):
                rows.extend(stratified(((k, r) for k, r in pool if k[0] == passed), 60))
        else:
            if stage == "validation" and db.execute("SELECT 1 FROM calibration_sets WHERE name=?", (name,)).fetchone():
                raise HTTPException(409, "Ya existe una validación independiente.")
            rows = stratified(candidates(db, stage), 120)
        if not rows:
            raise HTTPException(409, "Faltan vacantes para esta muestra.")
        db.execute("INSERT INTO calibration_sets(name,context) VALUES(?,?)", (name, context))
        db.executemany(
            """INSERT INTO calibration_cases
            (dataset,job_id,content_hash,title,location,description,prediction,reason) VALUES(?,?,?,?,?,?,?,?)""",
            [(name, *r) for r in rows],
        )
    return name


def annotate(db, name, key, label, revision):
    if name in ("technical", "field"):
        root = evaluation.folder()
        if name == "field":
            root = root / "field"
        with lock:
            if not (root / "cases.json").exists() or not any(r["id"] == key for r in evaluation.load(root / "cases.json")):
                raise HTTPException(404, "Caso desconocido.")
            data = evaluation.load(root / "labels.json")
            old = data.get(str(key), {})
            if old.get("revision", 0) == revision:
                data[str(key)] = dict(source="human", fit=label, revision=revision + 1)
                evaluation.dump(root / "labels.json", data)
                return
    else:
        with db:
            if db.execute(
                """UPDATE calibration_cases SET label=?,revision=revision+1
                WHERE dataset=? AND job_id=? AND revision=?""",
                (label, name, key, revision),
            ).rowcount:
                return
    raise HTTPException(409, "La muestra cambió. Actualiza antes de guardar.")


def comparisons(root, threshold, labels=None, expected=None):
    if labels is None:
        labels = {i: r["fit"] for i, r in evaluation.load(root / "labels.json").items() if r["source"] == "human"}
    runs = [(p.stem, evaluation.load(p)) for p in sorted(root.glob("run-*.json"), key=lambda p: (p.stat().st_mtime_ns, p.name))]
    results = []
    for index, (name, b) in enumerate(runs):
        for base, a in runs[:index]:
            if not a.get("profile") or a["profile"] != b.get("profile"):
                continue
            common = {i: labels[i] for i in labels.keys() & a["scores"].keys() & b["scores"].keys()}
            left, right = [evaluation.metrics(common, r["scores"], threshold) for r in (a, b)]
            keys = ("provider", "model", "resolved_model", "algorithm")
            prompt = all(a.get(k) == b.get(k) for k in keys) and a.get("prompt") != b.get("prompt")
            drops = [
                k
                for k in ("recall", "precision", "ndcg_at_10", "precision_at_10")
                if None not in (left[k], right[k]) and right[k] < left[k]
            ]
            if len(right["fn"]) > len(left["fn"]):
                drops.append("falsos negativos")
            from backend.intelligence import provider_stats

            mixed = a.get("algorithm") != b.get("algorithm") or (not prompt and a.get("prompt") != b.get("prompt"))
            results.append(
                dict(
                    providers=[provider_stats(r, common) for r in (a, b)],
                    base=base,
                    name=name,
                    prompt=prompt,
                    before=left,
                    after=right,
                    drops=drops,
                    status="Cambios simultáneos de algoritmo o instrucciones"
                    if mixed
                    else "Cobertura incompleta"
                    if len(common) != (expected or len(labels)) or not labels or a.get("errors") or b.get("errors")
                    else "Regresión"
                    if drops
                    else acceptance(right, len(labels), "technical"),
                    costs=[r.get("cost_usd") for r in (a, b)],
                )
            )
    return results


def dashboard(db, name, index):
    root = evaluation.folder()
    sets = [dict(r) for r in db.execute("SELECT * FROM calibration_sets ORDER BY rowid DESC")]
    comparisons_data = []
    threshold = 1
    cases = []
    scores = {}
    if (root / "field" / "labels.json").exists():
        sets.append(dict(name="field", context="Muestra ampliada por fuente y puntuación"))
    if (root / "labels.json").exists():
        sets.append(dict(name="technical", context="Afinidad técnica"))
    if name == "field":
        root = root / "field"
    if (root / "labels.json").exists():
        if name != "validation":
            comparisons_data = comparisons(root, settings.min_match_score, expected=len(evaluation.load(root / "cases.json")))
    if name == "validation":
        threshold = settings.min_match_score
        comparisons_data = comparisons(
            root / "validation",
            threshold,
            {
                str(r[0]): bool(r[1])
                for r in db.execute("SELECT job_id,label FROM calibration_cases WHERE dataset='validation' AND label IS NOT NULL")
            },
            db.execute("SELECT count(*) FROM calibration_cases WHERE dataset='validation'").fetchone()[0],
        )
    if name in ("technical", "field") and (root / "labels.json").exists():
        annotations = evaluation.load(root / "labels.json")
        scores = evaluation.load(root / "historical.json")["scores"]
        threshold = settings.min_match_score
        for row in evaluation.load(root / "cases.json"):
            a = annotations.get(str(row["id"]), {})
            cases.append(dict(row, label=a["fit"] if a.get("source") == "human" else None, revision=a.get("revision", 0)))
    elif name:
        for r in db.execute(
            "SELECT job_id id,prediction,label,revision FROM calibration_cases WHERE dataset=? ORDER BY content_hash,job_id", (name,)
        ):
            scores[str(r["id"])] = r["prediction"]
            cases.append(dict(id=r["id"], label=r["label"], revision=r["revision"]))
        if name.startswith("ranking-"):
            threshold = -10
    labels = {str(c["id"]): bool(c["label"]) for c in cases if c["label"] is not None}
    metrics = evaluation.metrics(labels, scores, threshold)
    if threshold == -10 and len(labels) < len(cases):
        metrics = dict(n=len(labels), fp=[], fn=[], precision=None, recall=None, precision_at_10=None, ndcg_at_10=None)
    pending_indices = [i for i, c in enumerate(cases) if c["label"] is None]
    if index is None:
        index = next((i for i, c in enumerate(cases) if c["label"] is None), 0)
    case = cases[index] if index < len(cases) else None
    if case and name not in ("technical", "field"):
        case.update(
            dict(
                db.execute(
                    "SELECT title,location,description FROM calibration_cases WHERE dataset=? AND job_id=?", (name, case["id"])
                ).fetchone()
            )
        )
    upcoming = next((i for i in pending_indices if i > index), pending_indices[0] if pending_indices else None)
    from backend.intelligence import calibrate, diagnostics, rank_experiment

    return dict(
        rank_trials=rank_experiment(db, name, labels) if name.startswith("ranking-") else [],
        insights=diagnostics(db) if not name else None,
        calibration=calibrate(labels, scores, threshold) if name in ("technical", "field") else None,
        upcoming=upcoming,
        reasons=reasons(db, name) if name.startswith("prefilter-") else [],
        acceptance=acceptance(metrics, len(cases), name.split("-")[0]),
        coverage=len(labels) / len(cases) if cases else 0,
        sets=sets,
        case=case,
        index=index,
        total=len(cases),
        metrics=metrics,
        comparisons=comparisons_data,
        usage=ai_usage.summary(db, settings),
        thresholds=[settings.visible_score, settings.review_score, settings.priority_score, settings.min_match_score],
    )
