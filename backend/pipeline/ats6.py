"""Evidence discovery, placement and variant generation. Never promote a related signal to a verified claim."""

import re

from .ats3 import positive
from .ats_inventory import fact_index
from .ats_keywords import normalized, scan
from .ghost_filter import clean

WEIGHTS = {"experience": 35, "projects": 25, "summary": 20, "skills": 15, "headline": 5}
TOPICS = (
    (
        "Sistemas distribuidos",
        r"distributed systems?|sistemas distribuidos|event.driven architecture",
        r"transactional (?:river )?queues?|message brokers?|event.driven|kafka|distributed locks?|asyncio",
        "Confirma la comunicación entre servicios y cómo se gestionaron fallos parciales.",
    ),
    (
        "Fiabilidad",
        r"reliability|fault.toleran\w*|resilien\w*|fiabilidad|tolerancia a fallos",
        r"idempoten\w*|duplicate webhooks?|backoff|retries|reintentos|failover",
        "Comprueba el escenario de fallo y las garantías medidas.",
    ),
    (
        "Rendimiento",
        r"performance (?:optimization|tuning|engineering)|low.latency|optimizacion de rendimiento",
        r"benchmarks?|latency|speedup|keyset pagination|median|p9[59]|query optimization",
        "Identifica entorno, carga y línea base.",
    ),
    (
        "Pruebas automatizadas",
        r"automated testing|test automation|automation testing|testing frameworks?|pruebas automatizadas",
        r"playwright|ctest|pytest|unit tests?|integration tests?|pruebas unitarias",
        "Distingue ejecución, autoría y mantenimiento de las pruebas.",
    ),
    (
        "Operación en producción",
        r"production ownership|on.call|production operations|operacion en produccion|production support",
        r"deployment|monitoring|observability|alerting|telemetry|incident response|despliegue",
        "Confirma responsabilidades reales de operación y guardias.",
    ),
)


def discovery(job, requirements, facts):
    """Use only cited model clauses or the listing. Return identifiers, never raw private facts."""
    source = normalized(clean(job.get("description")))
    cited = [
        (i, normalized(r["quote"]))
        for i, r in enumerate(requirements)
        if r.get("quote") and r.get("kind") != "contract" and normalized(r["quote"]) in source
    ]
    result = []
    for topic, demand, proof, question in TOPICS:
        if not re.search(r"\b(?:" + demand + r")\b", source):
            continue
        refs = [i for i, q in cited if re.search(demand, q)]
        candidates = [key for key, text in facts.items() if re.search(r"\b(?:" + proof + r")\b", positive(text))]
        result.append(
            dict(
                topic=topic,
                requirements=refs,
                candidates=candidates[:5],
                question=question,
                status="review",
                source="citation" if refs else "listing",
            )
        )
    return result


def placement(core, visible, project_ids, draft, literal):
    sections = dict(
        experience=[v for k, v in visible.items() if k not in project_ids],
        projects=[v for k, v in visible.items() if k in project_ids],
        summary=[draft.summary],
        skills=draft.skills,
        headline=[draft.headline],
    )
    counts = dict.fromkeys(WEIGHTS, 0)
    backed = [r for r in core if r["backed"]]
    for row in core:
        terms = row["term"].split(" / ")
        found = [key for key, lines in sections.items() if any(literal(line, t) for line in lines for t in terms)]
        row["sections"] = found
        if row["backed"]:
            for key in found:
                counts[key] += 1
    # Count each term at most once per section, independent of occurrence frequency.
    return dict(
        weights=WEIGHTS,
        counts=counts,
        total=len(backed),
        score=round(sum(counts[k] * v for k, v in WEIGHTS.items()) / len(backed), 1) if backed else None,
    )


def strategy_prior(learning, version):
    """Use only mature non-overlapping groups, and only to resolve equal CV scores."""
    return {
        row["label"]: row["delta"]
        for row in learning
        if row["dimension"] == "Estrategia" and row["version"] == version and row["signal"] in ("higher", "lower")
    }


def variants(base, improved, profile, job, requirements, literal, measure):
    facts = fact_index(profile)
    projects = {b.id for p in profile.projects if not p.confidential for b in p.bullets}
    terms = [r["term"].split(" / ") for r in scan(job, requirements, "")["terms"] if r["kind"] == "mandatory"]
    related = {key for signal in discovery(job, requirements, facts) for key in signal["candidates"]}

    def features(line):
        text = line.wording or facts[line.id]
        support = sum(
            4 if r["kind"] == "mandatory" else 1
            for r in requirements
            if r.get("status") in ("met", "equivalent") and line.id in r.get("evidence_ids", [])
        )
        hits = sum(any(literal(text, t) for t in group) for group in terms)
        return support, hits, bool(measure.search(text)), line.id in related

    data = {line.id: features(line) for line in improved.bullets}
    modes = {
        "specialist": lambda a, b, c, d: (d, a, b, c),
        "impact": lambda a, b, c, d: (c, a, b, d),
        "experience": lambda a, b, c, d: (a, c, b, d),
        "projects": lambda a, b, c, d: (a, d, b, c),
        "keywords": lambda a, b, c, d: (b, a, d, c),
        "balanced": lambda a, b, c, d: (a + b + int(c) + int(d), a, c),
    }
    seen = {base.model_dump_json(exclude={"strategy"})}
    signature = improved.model_dump_json(exclude={"strategy"})
    if signature not in seen:
        yield improved
        seen.add(signature)
    for mode, order in modes.items():
        first = True if mode == "projects" else False if mode == "experience" else base.projects_first
        lines = sorted(improved.bullets, key=lambda line: order(*data[line.id]), reverse=True)
        if mode in ("projects", "experience"):
            lines.sort(key=lambda line: (line.id in projects) != first)
        candidate = improved.model_copy(update=dict(strategy=mode, projects_first=first, bullets=lines))
        signature = candidate.model_dump_json(exclude={"strategy"})
        if signature not in seen:
            yield candidate
        seen.add(signature)
