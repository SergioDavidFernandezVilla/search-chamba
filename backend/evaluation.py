"""Offline, frozen technical-fit benchmark and explicit opt-in provider replay."""

import argparse
import asyncio
import json
import math
import os
import re
import sqlite3
from contextlib import closing
from time import perf_counter

import httpx

from backend.ai_usage import BudgetError, fingerprint, measure
from backend.history import VERSION
from backend.pipeline.scoring import score
from backend.poll import database
from backend.profile import load_profile
from backend.settings import Settings, settings


def folder(cfg=settings):
    return cfg.database_path.parent / (cfg.database_path.stem + "-evaluation")


def dump(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def sample(db, root, size, excluded=()):
    rows = db.execute("""SELECT id,content_hash,title,location,description,match_score
        FROM jobs WHERE match_score IS NOT NULL AND duplicate_of IS NULL
        ORDER BY content_hash,id""")
    from itertools import islice

    rows = list(islice((r for r in rows if r[1] not in excluded), size))
    if not rows:
        raise ValueError("Sin vacantes puntuadas")
    cases, scores = [], {}
    for job_id, digest, title, location, description, value in rows:
        cases.append(dict(id=job_id, content_hash=digest, title=title, location=location, description=description))
        scores[str(job_id)] = value
    root.mkdir(exist_ok=False, parents=True)
    dump(root / "cases.json", cases)
    dump(root / "labels.json", {})
    dump(root / "historical.json", dict(provider="unknown", model="historical", scores=scores))
    return len(cases)


def field_sample(db, root, size=240):
    """Freeze a new stratified set without using the historical or blind samples."""
    from backend.calibration import stratified

    excluded = {r[0] for r in db.execute("SELECT content_hash FROM calibration_cases WHERE dataset='validation'")}
    if (root / "cases.json").exists():
        excluded.update(row["content_hash"] for row in load(root / "cases.json"))
    rows = db.execute("""SELECT j.id,j.content_hash,j.title,j.location,j.description,j.match_score,c.ats
        FROM jobs j JOIN companies c ON c.id=j.company_id
        WHERE j.match_score IS NOT NULL AND j.duplicate_of IS NULL
        ORDER BY j.content_hash,j.id""")
    pool = []
    for key, digest, title, location, description, match_score, ats in rows:
        if digest in excluded:
            continue
        excluded.add(digest)
        pool.append(
            (
                (ats, match_score // 10),
                (dict(id=key, content_hash=digest, title=title, location=location, description=description, ats=ats), match_score),
            )
        )
    selected = stratified(pool, size)
    if not selected:
        raise ValueError("No hay vacantes independientes disponibles.")
    target = root / "field"
    target.mkdir(exist_ok=False, parents=True)
    dump(target / "cases.json", [row for row, _ in selected])
    dump(
        target / "historical.json", dict(provider="unknown", model="historical", scores={str(row["id"]): value for row, value in selected})
    )
    dump(target / "labels.json", {})
    return len(selected)


def metrics(labels, scores, threshold, k=10):
    ids = sorted(labels.keys() & scores.keys(), key=lambda i: (-scores[i], int(i)))
    positives = [i for i in ids if labels[i]]
    tp = sum(scores[i] >= threshold for i in positives)
    fp = [int(i) for i in ids if not labels[i] and scores[i] >= threshold]
    fn = [int(i) for i in positives if scores[i] < threshold]
    top = ids[:k]

    def gain(bits):
        return sum(bit / math.log2(pos + 2) for pos, bit in enumerate(bits))

    ideal = gain([1] * min(k, len(positives)))
    return dict(
        n=len(ids),
        tp=tp,
        tn=len(ids) - len(fp) - len(positives),
        fp=fp,
        fn=fn,
        precision=tp / (tp + len(fp)) if tp + len(fp) else None,
        recall=tp / len(positives) if positives else None,
        precision_at_10=sum(labels[i] for i in top) / len(top) if top else None,
        ndcg_at_10=gain([labels[i] for i in top]) / ideal if ideal else None,
    )


def report(root, threshold, reviewed=False):
    if not (root / "labels.json").exists():
        return None
    annotations = load(root / "labels.json")
    labels = {i: v["fit"] for i, v in annotations.items() if not reviewed or v["source"] == "human"}
    baseline = load(root / "historical.json")
    runs = {"historical": baseline}
    runs.update({path.stem: load(path) for path in sorted(root.glob("run-*.json"))})
    common = set(labels)
    for run in runs.values():
        common.intersection_update(run["scores"])
    paired = {i: labels[i] for i in common}
    return dict(
        total=len(baseline["scores"]),
        labeled=len(labels),
        threshold=threshold,
        human=sum(v["source"] == "human" for v in annotations.values()),
        runs=[
            dict(
                name=name,
                provider=row["provider"],
                model=row["model"],
                resolved_model=row.get("resolved_model"),
                prompt=row.get("prompt"),
                algorithm=row.get("algorithm"),
                profile=row.get("profile"),
                errors=len(row.get("errors", {})),
                metrics=metrics(labels, row["scores"], threshold),
                paired=metrics(paired, row["scores"], threshold),
            )
            for name, row in runs.items()
        ],
    )


def provider(alternate):
    if not alternate:
        from backend.settings import request_settings

        return request_settings()
    # Never inherit the primary provider's credentials or prices for a different host.
    values = {
        name: os.getenv("ALT_" + name.upper()) or None
        for name in ("llm_input_usd_per_million", "llm_output_usd_per_million", "llm_cached_usd_per_million")
    }
    return Settings(
        llm_base_url=os.environ["ALT_LLM_BASE_URL"],
        llm_model=os.environ["ALT_LLM_MODEL"],
        llm_api_key=os.getenv("ALT_LLM_API_KEY", ""),
        llm_daily_usd=settings.llm_daily_usd,
        llm_monthly_usd=settings.llm_monthly_usd,
        llm_max_input_tokens=settings.llm_max_input_tokens,
        **values,
    )


async def replay(root, name, cfg, limit, db, client, profile, variant="standard", cases=None):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", name):
        raise ValueError("Nombre inválido")
    url = cfg.llm_base_url
    if url.scheme != "https" and url.host not in ("localhost", "127.0.0.1", "[::1]"):
        raise ValueError("Se requiere HTTPS para proveedores remotos")
    path = root / f"run-{name}.json"
    if cases is None:
        cases = load(root / "cases.json")
    root.mkdir(exist_ok=True, parents=True)
    result = dict(
        provider=url.host, model=cfg.llm_model, algorithm=VERSION, profile=fingerprint(profile.model_dump_json()), scores={}, errors={}
    )
    with path.open("x", encoding="utf8") as stream:
        json.dump(result, stream)
    result["cost_usd"] = 0.0
    result["latency_ms"] = {}
    for job in cases[:limit]:
        previous = db.execute("SELECT coalesce(max(id),0) FROM ai_calls").fetchone()[0]
        key = str(job["id"])
        start = perf_counter()
        try:
            with measure(db, job["id"], "evaluation"):
                prediction = await score(client, job, profile, config=cfg, **({"variant": variant} if variant != "standard" else {}))
        except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
            result["errors"][key] = type(exc).__name__
            if isinstance(exc, BudgetError) or len(result["errors"]) >= 3:
                break
        else:
            result["scores"][key] = prediction.match_score
            result["prompt"] = prediction._version["prompt_version"]
            result["resolved_model"] = prediction._version["resolved_model"]
        finally:
            result["latency_ms"][key] = round((perf_counter() - start) * 1000, 1)
            costs = [
                r[0]
                for r in db.execute(
                    "SELECT estimated_usd FROM ai_calls WHERE purpose='evaluation' AND id>? AND job_id=?", (previous, job["id"])
                )
            ]
            if not costs or None in costs:
                result["cost_usd"] = None
            elif result["cost_usd"] is not None:
                result["cost_usd"] += sum(costs)
            dump(path, result)
    return result


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("field").add_argument("--size", type=int, default=240)
    commands.add_parser("sample").add_argument("--size", type=int, default=120)
    summary = commands.add_parser("report")
    summary.add_argument("--reviewed", action="store_true")
    summary.add_argument("--field", action="store_true")
    summary.add_argument("--threshold", type=int, default=settings.min_match_score)
    commands.add_parser("list")
    commands.add_parser("show").add_argument("id", type=int)
    label = commands.add_parser("label")
    label.add_argument("id", type=int)
    label.add_argument("fit", choices=["yes", "no", "skip"])
    run = commands.add_parser("run")
    run.add_argument("name")
    run.add_argument("--limit", type=int, default=10)
    dataset = run.add_mutually_exclusive_group()
    dataset.add_argument("--validation", action="store_true")
    dataset.add_argument("--field", action="store_true")
    run.add_argument("--variant", choices=["standard", "evidence"], default="standard")
    run.add_argument("--alternate", action="store_true")
    run.add_argument("--send", action="store_true", required=True)
    args = parser.parse_args()
    root = folder()
    if args.action == "field":
        if not 1 <= args.size <= 500:
            parser.error("Tamaño fuera de 1–500")
        with closing(sqlite3.connect(settings.database_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            print(field_sample(db, root, args.size))
    elif args.action == "sample":
        if args.size < 1:
            parser.error("Tamaño inválido")
        with closing(sqlite3.connect(settings.database_path.as_uri() + "?mode=ro", uri=True)) as db:
            from backend.calibration import reserved

            print(sample(db, root, args.size, excluded=reserved(db)))
    elif args.action == "list":
        labels = load(root / "labels.json")
        for case in load(root / "cases.json"):
            source = labels.get(str(case["id"]), {}).get("source", "-")
            print(case["id"], source, case["title"])
    elif args.action in ("label", "show"):
        case = next((row for row in load(root / "cases.json") if row["id"] == args.id), None)
        if not case:
            parser.error("ID fuera de la muestra")
        if args.action == "show":
            print(json.dumps(case, ensure_ascii=False))
            return
        labels = load(root / "labels.json")
        if args.fit == "skip":
            labels.pop(str(args.id), None)
        else:
            labels[str(args.id)] = dict(fit=args.fit == "yes", source="human")
        dump(root / "labels.json", labels)
    elif args.action == "run":
        if args.limit < 1:
            parser.error("Límite inválido")
        cfg = provider(args.alternate)
        with closing(database()) as db:
            cases = None
            if args.field:
                root = root / "field"
            if args.validation:
                root = root / "validation"
                db.row_factory = sqlite3.Row
                cases = [
                    dict(r)
                    for r in db.execute("""SELECT job_id id,content_hash,title,location,description
                    FROM calibration_cases WHERE dataset='validation' ORDER BY rowid""")
                ]
                if not cases:
                    parser.error("Crea la muestra independiente en Calibración.")
            async with httpx.AsyncClient() as client:
                result = await replay(root, args.name, cfg, args.limit, db, client, load_profile(), args.variant, cases)
                print(len(result["scores"]), "evaluadas,", len(result["errors"]), "errores")
                if result["errors"]:
                    raise SystemExit(1)
    else:
        if not 0 <= args.threshold <= 100:
            parser.error("Umbral fuera de 0-100")
        print(json.dumps(report(root / "field" if args.field else root, args.threshold, args.reviewed), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
