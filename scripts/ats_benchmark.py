"""Offline paired ATS benchmark. Folds, labels and baseline live outside the production code."""

import argparse
import csv
import hashlib
import json
import random
import re
import sqlite3
from collections import Counter
from pathlib import Path

from backend.pipeline.ats_keywords import scan
from backend.pipeline.ghost_filter import blocks

# Fixed vocabulary, independent from the application's taxonomy.
VOCAB = {
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    "java": "java",
    "go": "go|golang",
    "cpp": r"c\+\+",
    "cs": "c#",
    "rb": "ruby",
    "rs": "rust",
    "php": "php",
    "sql": "sql",
    "pg": "postgres|postgresql",
    "my": "mysql",
    "mongo": "mongo(?:db)?",
    "redis": "redis",
    "react": r"react(?:\.?js)?",
    "vue": r"vue(?:\.?js)?",
    "ng": "angular",
    "node": r"node(?:\.?js)?",
    "next": r"next\.?js",
    "dj": "django",
    "fast": "fastapi",
    "net": r"\.net(?: core)?",
    "aws": "aws|amazon web services",
    "gcp": "gcp|google cloud(?: platform)?",
    "az": "azure",
    "k": "k8s|kubernetes",
    "docker": "docker",
    "tf": "terraform",
    "linux": "linux",
    "kafka": "kafka",
    "graphql": "graphql",
    "swift": "swift",
    "kt": "kotlin",
    "rails": "rails",
    "scala": "scala",
    "spring": "spring boot",
    "snow": "snowflake",
    "spark": "spark",
    "git": "git",
}
RX = re.compile(r"(?<![\w+#])(?:" + "|".join(f"(?P<{k}>{v})" for k, v in VOCAB.items()) + r")(?![\w+#])", re.I)
ROOT = Path("artifacts/ats6")


def fingerprint(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()


def dataset(db):
    rows = {}
    for r in db.execute("""SELECT j.id,j.title,j.description,j.location,co.ats,j.company_id,j.llm_rationale_json
        FROM jobs j JOIN companies co ON co.id=j.company_id
        WHERE json_array_length(llm_rationale_json,'$.requirements')>0 ORDER BY j.id"""):
        job = dict(r)
        job["requirements"] = json.loads(job.pop("llm_rationale_json"))["requirements"]
        rows[job["id"]] = job
    return rows


def predict(job):
    pairs = scan(job, job["requirements"], "", overrides={})["terms"]
    labels = {}
    for item in pairs:
        for m in RX.finditer(item["term"]):
            key = m.lastgroup
            kind = item["kind"]
            if kind == "review":
                continue
            tag = "M" if kind == "mandatory" and " / " not in item["term"] else "P"
            if labels.get(key) != "M":
                labels[key] = tag
    return labels


def freeze(rows):
    ROOT.mkdir(exist_ok=True, parents=True)
    used, chosen = set(), []
    for j in sorted(rows.values(), key=lambda x: fingerprint(["ats6-paired-1", x["id"]])):
        if j["company_id"] in used:
            continue
        used.add(j["company_id"])
        chosen.append(dict(id=j["id"], source=j["ats"], hash=fingerprint(j), before=predict(j)))
        if len(chosen) == 100:
            break
    assert len(chosen) == 100
    with (ROOT / "baseline.json").open("x", encoding="utf8") as f:
        json.dump(chosen, f, indent=1)
    print(Counter(x["source"] for x in chosen))


def show(i, job):
    parts = [job["title"], *blocks(job["description"])]
    print(i, job["id"], job["title"][:50])
    for n, line in enumerate(parts):
        if not n:
            continue
        matches = list(RX.finditer(line))
        if matches:
            lead = next((s[:43] for s in reversed(parts[:n]) if len(s) < 60), "")
            print(
                " ",
                lead[:30],
                "|",
                " ".join(dict.fromkeys(m.lastgroup for m in matches)),
                line[:90] if matches[0].start() < 80 else line[matches[0].start() - 55 : matches[0].end() + 40],
            )


def counts(actual, expected):
    return (len(actual & expected), len(actual - expected), len(expected - actual))


def summary(triples):
    tp, fp, fn = map(sum, zip(*triples))
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=round(100 * tp / max(tp + fp, 1), 2),
        recall=round(100 * tp / max(tp + fn, 1), 2),
        f1=round(200 * tp / max(2 * tp + fp + fn, 1), 2),
    )


def export(results):
    with (ROOT / "comparacion.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "Vacante",
                "Fuente",
                "Grupo",
                "Obligatorias de referencia",
                "Otras relevantes de referencia",
                "Obligatorias ATS 5",
                "Otras ATS 5",
                "Obligatorias ATS 6",
                "Otras ATS 6",
                "Falsas obligatorias ATS 6",
                "Obligatorias omitidas ATS 6",
                "Tecnologías omitidas ATS 6",
            ]
        )
        for i, r in enumerate(results):
            truth = r["expected"]
            current = r["after"]

            def terms(values, tag):
                return {k for k, v in values.items() if v == tag}

            columns = [terms(r[k], tag) for k in ("expected", "before", "after") for tag in ("M", "P")]
            columns.extend([terms(current, "M") - terms(truth, "M"), terms(truth, "M") - terms(current, "M"), set(truth) - set(current)])
            writer.writerow([r["id"], r["source"], "Desarrollo" if i < 20 else "Prueba", *[" ".join(sorted(s)) for s in columns]])
    (ROOT / "vocabulario.json").write_text(json.dumps(VOCAB, indent=2), encoding="utf8")


def evaluate(sample, rows, stop):
    labels = (ROOT / "labels.txt").read_text(encoding="utf8").splitlines()
    if len(labels) != len(sample) or len(sample) != 100:
        raise ValueError("100 labels required")
    results = []
    for i, entry in enumerate(sample[:stop], 1):
        mandatory, other = [set(t.split()) for t in labels[i - 1].split("|")]
        if mandatory & other or (mandatory | other) - VOCAB.keys():
            raise ValueError(i)
        ref = {**dict.fromkeys(mandatory, "M"), **dict.fromkeys(other, "P")}
        job = rows[entry["id"]]
        results.append(dict(id=entry["id"], source=entry["source"], expected=ref, before=entry["before"], after=predict(job)))
    if stop == 100:
        export(results)
    metrics = {}
    for fold, data in [("dev", results[:20]), ("holdout", results[20:]), ("all", results)]:
        if not data:
            continue
        for task in ("relevant", "mandatory", "other"):

            def keys(values):
                return {k for k, v in values.items() if task == "relevant" or v == ("M" if task == "mandatory" else "P")}

            for model in ("before", "after"):
                triples = [counts(keys(r[model]), keys(r["expected"])) for r in data]
                values = summary(triples)
                values["exact_jobs"] = sum(not fp and not fn for _, fp, fn in triples)
                rng = random.Random(613)
                boot = sorted(summary(rng.choices(triples, k=len(data)))["precision"] for _ in range(2000))
                values["precision_ci"] = [boot[49], boot[1949]]
                metrics[f"{fold}/{task}/{model}"] = values
                print(fold, task, model, values)
    (ROOT / f"results-{stop}.json").write_text(json.dumps(dict(metrics=metrics, jobs=results), indent=1))
    if stop == 20:
        for r in results:
            print(
                r["id"],
                "extra",
                set(r["after"]) - set(r["expected"]),
                "missed",
                set(r["expected"]) - set(r["after"]),
                "wrong",
                set(k for k in r["after"] if k in r["expected"] and r["after"][k] != r["expected"][k]),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["freeze", "show", "score"])
    parser.add_argument("--db", type=Path, default=Path("data/jobs.db"))
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=100)
    args = parser.parse_args()
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    rows = dataset(db)
    db.close()
    if args.action == "freeze":
        freeze(rows)
    else:
        sample = json.loads((ROOT / "baseline.json").read_text())
        for i, entry in enumerate(sample, 1):
            job = rows[entry["id"]]
            if fingerprint(job) != entry["hash"]:
                raise ValueError(f"Changed source {entry['id']}")
            if args.action == "show" and args.start <= i <= args.end:
                show(i, job)
        if args.action == "score":
            evaluate(sample, rows, args.end)
