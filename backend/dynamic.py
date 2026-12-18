"""Local job-specific project selection. A stack match is not evidence of authorship."""

from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
import json
import re
import sqlite3

from backend.pipeline.privacy import assistant_context, outbound
from backend.pipeline.positioning import contains, FOCUS


def fingerprint(profile):
    facts = assistant_context({}, profile)["profile"]
    return sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()


def legacy_fingerprint(profile):
    facts = outbound("Score", {}, profile)["profile"]
    return sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()


def inventory(cfg):
    """No network, tokens or source files. Deny ambiguous permissions across accounts."""
    path = cfg.database_path.with_suffix(".github.sqlite")
    if not path.exists():
        return {}
    records = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for name, private, policy, error, raw in db.execute("SELECT name,private,policy,error,snapshot FROM inventory ORDER BY checked"):
            key = "https://github.com/" + name.casefold()
            if private or policy != "public" or error or not raw or records.get(key, True) is None:
                records[key] = None
            else:
                records[key] = json.loads(raw)
    return records


def key(project):
    return project.url.casefold().rstrip("/").removesuffix(".git")


def usable(profile, records):
    result = profile.model_copy(deep=True)
    result.projects = []
    for p in profile.projects:
        snapshot = records.get(key(p))
        if p.confidential or (key(p) in records and not snapshot):
            continue
        bullets = [b for b in p.bullets if not b.source_sha or (snapshot and snapshot["sha"] == b.source_sha)]
        result.projects.append(p.model_copy(deep=True, update={"bullets": bullets}))
    return result


def local_metrics(path):
    if not path or not path.exists():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            boards = db.execute("SELECT count(*) FROM companies WHERE active").fetchone()[0]
            tables = db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]
            return [(r"(\d+) active company boards", boards, "fuentes activas"), (r"(\d+)-table", tables, "tablas")]
    except sqlite3.Error:
        return []


def suggestions(profile, records, database=None):
    rows = []
    for p in profile.projects:
        snapshot = records.get(key(p))
        warnings = []
        tips = []
        proposal = None
        if p.confidential or (key(p) in records and not snapshot):
            warnings.append("Excluido del CV y la IA por privacidad o falta de acceso.")
        elif snapshot:
            tests, bench = snapshot["tests"], snapshot["benchmarks"]
            facts = []
            if tests:
                facts.append(f"{tests} test files")
            else:
                tips.append("Añade pruebas reproducibles de los flujos principales.")
            if bench:
                facts.append(f"{bench} benchmark files")
            else:
                tips.append("Documenta un benchmark con carga, entorno y resultados.")
            if "CI" not in snapshot["architecture"]:
                tips.append("Comprueba si hay integración continua y documenta cómo ejecutar las pruebas.")
            if not snapshot["own"]:
                warnings.append("No se detectaron commits atribuidos a tu cuenta. Revisa tu contribución.")
            elif facts:
                proposal = "Maintained a repository with " + " and ".join(facts) + " on its default branch."
            for b in p.bullets:
                if re.search(r"\d+\s+(?:automated )?tests?\b", b.text, re.I):
                    warnings.append(f"{b.id} · Contrasta el número de pruebas con una ejecución real. GitHub cuenta archivos.")
                if b.source_sha and b.source_sha != snapshot["sha"]:
                    warnings.append(f"{b.id} · Cambió la revisión. Evidencia suspendida hasta reconfirmar.")
            if any(b.source_sha == snapshot["sha"] for b in p.bullets):
                proposal = None
        else:
            tips.append("Sincroniza el repositorio para contrastar tecnologías y métricas.")
            for b in p.bullets:
                if b.source_sha:
                    warnings.append(f"{b.id} · Sin referencia vigente. Evidencia suspendida.")
        if p.id == "proj_chamba" and not p.confidential and records.get(key(p), True):
            for pattern, value, label in local_metrics(database):
                for b in p.bullets:
                    match = re.search(pattern, b.text, re.I)
                    if match and int(match[1]) != value:
                        warnings.append(f"{b.id} · Revisa {label}. El CV indica {match[1]} y la instalación actual tiene {value}.")
        if not any(b.verified for b in p.bullets):
            tips.append("Describe tu aportación y confirma al menos un logro antes de usar este proyecto.")
        rows.append(
            dict(id=p.id, proposal=proposal, tips=tips, warnings=warnings, sha=snapshot["sha"] if snapshot and not p.confidential else None)
        )
    return rows


def terms(project):
    stack = re.sub(r"\([^)]*\)", "", project.stack)
    values = [re.sub(r"\s+v?\d+(?:\.\d+)*$", "", s.strip()) for s in stack.split(",")]
    values += [s for s in project.tags if s not in ("general", "backend", "frontend", "ai-systems", "fullstack")]
    return list({v.casefold(): ("Go" if v.casefold() == "go" else v) for v in values if len(v) > 1}.values())


def ranking(profile, job, requirements, track, records):
    text = job.get("title", "") + " " + re.sub("<[^>]+>", " ", job.get("description") or "")
    rows = []
    for project in usable(profile, records).projects:
        verified = [b for b in project.bullets if b.verified]
        if project.confidential or not verified:
            continue
        snapshot = records.get(key(project))
        skills = terms(project)
        matches = [t for t in skills if contains(text, t)]
        hits = []
        ids = {b.id for b in verified}
        for r in requirements:
            if not isinstance(r, dict) or not r.get("name") or r.get("kind") == "contract" or r.get("quote_verified") is False:
                continue
            linked = sorted(ids.intersection(r.get("evidence_ids", []))) if r.get("status") in ("met", "equivalent") else []
            tags = [t for t in skills if contains(r["name"], t)]
            if linked or tags:
                hits.append(dict(name=r["name"], mandatory=r.get("kind") == "mandatory", ids=linked, tags=tags))
        signals = {s.casefold(): 2 for s in matches}
        for h in hits:
            signals["req:" + h["name"].casefold()] = (12 if h["mandatory"] else 5) + (15 if h["ids"] else 0)
        proof = set(i for h in hits for i in h["ids"])
        impact = any(re.search(r"\d\s*(?:%|×|ms\b|fps\b|x\b)", b.text, re.I) for b in verified)
        focus = any(contains(project.stack, t) for t in FOCUS.get(track, {}).get("terms", ()))
        recent = False
        if snapshot and snapshot.get("latest"):
            recent = 0 <= (datetime.now(UTC) - datetime.fromisoformat(snapshot["latest"])).days <= 180
        parts = dict(
            mandatory=min(30, 10 * sum(h["mandatory"] for h in hits)),
            stack=min(20, len(matches) * 4),
            proof=min(15, len(proof) * 10 + 5),
            domain=10 * focus,
            impact=10 * impact,
            engineering=5 * int(bool(snapshot and snapshot["tests"])) + 5 * int(bool(snapshot and "CI" in snapshot["architecture"])),
            recent=5 * recent,
        )
        best = max(verified, key=lambda b: (b.id in proof, sum(contains(b.text, t) for t in matches), -b.priority))
        rows.append(
            dict(
                id=project.id,
                name=project.name,
                score=sum(parts.values()),
                parts=parts,
                matches=matches,
                hits=hits,
                bullet=best.id,
                text=best.text,
                signals=signals,
            )
        )
    rows.sort(key=lambda r: (-r["score"], r["id"]))
    covered = set()
    selected = []
    for _ in range(3):

        def gain(r):
            return sum(v for k, v in r["signals"].items() if k not in covered)

        best = max(rows, key=lambda r: (gain(r), r["score"]), default=None)
        if not best or not gain(best):
            break
        best["adds"] = [k.removeprefix("req:") for k in best["signals"] if k not in covered]
        covered.update(best["signals"])
        selected.append(best["id"])
    for row in rows:
        row.pop("signals")
    return dict(projects=rows, selected=selected)


def personalize(cv, profile, report):
    """Seed the best verified achievement per selected project before mandatory checks."""
    if not report["selected"]:
        return
    blocks = {p.id: p for p in profile.projects}
    existing = {p.id: p for p in cv.projects}
    chosen = {r["id"]: r["bullet"] for r in report["projects"]}
    cv.projects = []
    for project_id in report["selected"]:
        source = blocks[project_id]
        first = next(b for b in source.bullets if b.id == chosen[project_id] and b.verified)
        extras = [b for b in existing[project_id].bullets if b.id != first.id and b.verified] if project_id in existing else []
        cv.projects.append(source.model_copy(update={"bullets": [first.model_copy(deep=True), *extras]}))
