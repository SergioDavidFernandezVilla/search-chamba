"""Read-only technical evidence simulation. No application or eligibility state changes."""

import json
import re
from collections import Counter
from functools import lru_cache
from itertools import combinations
from statistics import mean

from .pipeline import taxonomy
from .pipeline.assessment import versionless
from .pipeline.ats_inventory import fact_index
from .pipeline.ats_keywords import canonical, contextual, normalized, vocabulary
from .pipeline.ghost_filter import clean

# The catalog describes experiments, never achievements.
PROJECTS = [
    (
        "Operación de modelos",
        "Python|PyTorch|LangChain|AWS|Kubernetes|CI/CD|GitHub",
        "Publica un servicio de inferencia con versiones, validación de calidad y reversión de modelos desde CI.",
    ),
    (
        "Entrega continua de webhook-guard",
        "AWS|Kubernetes|Linux|CI/CD|GitHub Actions|Terraform|Docker",
        "Construye una entrega reproducible en Linux, prueba un despliegue real en AWS y una reversión automática. Documenta el entorno de Kubernetes por separado.",
    ),
    (
        "API de pedidos en Java",
        "Java|Spring Boot|REST|AWS|Kubernetes|CI/CD|Kafka",
        "Expón pedidos por REST, procesa eventos idempotentes y valida el despliegue con una prueba de fallo en CI/CD.",
    ),
    (
        "Cliente móvil de incidencias",
        "React Native|TypeScript|JavaScript|REST|Node.js|CI/CD",
        "Sincroniza incidencias sin conexión. Prueba reintentos, conflictos y publicación de builds desde CI.",
    ),
    (
        "Panel de operación en Linux",
        "JavaScript|Node.js|REST|Linux|GitHub|CI/CD|GCP",
        "Publica una API con contratos versionados y un panel. Documenta despliegues en Linux, alertas y recuperación.",
    ),
    (
        "Pedidos y conciliación",
        "Java|Spring Boot|Kafka|PostgreSQL|AWS|Kubernetes",
        "Amplía webhook-guard con un consumidor Java. Reproduce eventos duplicados y mide pérdidas, latencia y recuperación.",
    ),
    (
        "Operación de servicios",
        "AWS|Kubernetes|Terraform|Linux|Docker|Helm|Prometheus|Grafana",
        "Despliega un servicio con infraestructura reproducible. Registra coste, caída de réplicas y tiempo de recuperación.",
    ),
    (
        "Colaboración en tiempo real",
        "Node.js|TypeScript|React|GraphQL|Redis|GCP|WebSockets",
        "Implementa sesiones concurrentes y permisos. Mide conflictos, reconexiones y latencia p95.",
    ),
    (
        "Backend de pagos",
        "C#|.NET|SQL Server|Azure|Docker|RabbitMQ",
        "Construye un libro de movimientos con consumidores reintentables. Audita saldos y entregas duplicadas.",
    ),
    (
        "Plataforma de datos",
        "Python|SQL|Spark|Airflow|Kafka|Snowflake|dbt|AWS",
        "Reconstruye periodos desde eventos. Mide retrasos, calidad y coste por lote.",
    ),
    (
        "Evaluación de búsqueda",
        "Python|FastAPI|RAG|LLM|PyTorch|GCP|Docker|OpenTelemetry",
        "Amplía PixAssis con un conjunto etiquetado. Publica precisión, latencia, coste y ejemplos de error.",
    ),
    (
        "Automatización de pruebas",
        "JavaScript|TypeScript|Playwright|Cypress|GitHub Actions|Git",
        "Prueba flujos de Search Chamba con datos sintéticos. Documenta regresiones y pruebas inestables.",
    ),
    (
        "Observabilidad de API",
        "Go|gRPC|Linux|Kubernetes|OpenTelemetry|Prometheus|Grafana",
        "Instrumenta trazas de extremo a extremo y reproduce saturación y pérdida de disponibilidad.",
    ),
    (
        "Aplicación de soporte",
        "Python|Django|JavaScript|React|MySQL|AWS|Git",
        "Implementa tickets, control de acceso y una API. Publica pruebas de carga, consultas e incidencias resueltas.",
    ),
]
EXTRA = ["Git", "dbt", "CI/CD", "LLMs?", "RAG", "LangChain", "Power BI", "Databricks", "Tableau", "Selenium", "Jira"]
TECH = re.compile(r"(?<![\w+#])(?:" + "|".join(taxonomy.load()["tech"] + EXTRA) + r")(?![\w+#])", re.I)
NAMES = {canonical(k): k for k in taxonomy.load()["tech"] + EXTRA if re.fullmatch(r"[\w +#/-]+", k) and k.lower() == canonical(k)}
NAMES.update(taxonomy.display_names())
NAMES.update(
    {
        canonical(k): k
        for k in (
            "LLM",
            "RAG",
            "C++",
            ".NET",
            "ASP.NET",
            "Vue",
            "React",
            "WebSockets",
            "OAuth",
            "Express",
            "Angular",
            "WebGL",
            "Git",
            "CI/CD",
        )
    }
)
WEIGHT = {"mandatory": 4, "preferred": 2, "learnable": 1, "alternative": 1}


def label(k):
    return NAMES.get(k, k)


def tokens(text):
    text = re.sub(
        r"(?i)\b(?:go[- ](?:live|to|beyond|green|through|further)|as you go|react to|rest of|spark (?:capital|creativity))\b", " ", text
    )
    return {canonical(m.group()) for m in TECH.finditer(versionless(text))}


def inventory(profile):
    declared = tokens(" ".join(t for g in profile.skills for t in g.items))
    stacks = set()
    for p in profile.projects:
        if not p.confidential and any(b.verified for b in p.bullets):
            stacks.update(tokens(p.stack or ""))
    proven = set()
    partial = set()
    for text in fact_index(profile).values():
        terms = tokens(contextual(text))
        if re.search(r"localstack|emulat|simulat|simulad|emulad|targeting (?:aws|azure|gcp)|without a live deployment", text, re.I):
            # A workflow target or emulator does not establish a cloud deployment.
            for provider in terms & {"aws", "gcp", "azure", "iam"}:
                if not any(
                    re.search(r"(?i)\b(?:provisioned|deployed|desplegue)\b", part)
                    and provider in tokens(part)
                    and not re.search(r"localstack|emulat|simulat|simulad|emulad", part, re.I)
                    for part in re.split(r"[,;]| and | y ", text)
                ):
                    partial.add(provider)
                    terms.remove(provider)
        if re.search(r"\bCI\b", text):
            partial.add("ci/cd")
        if "fastapi" in terms:
            partial.add("rest")
        proven.update(terms)
    if "github actions" in stacks:
        partial.add("github")
    return proven, stacks, declared, partial


@lru_cache(maxsize=4096)
def mentions(title, description):
    return frozenset(tokens(title + " " + clean(description)))


@lru_cache(maxsize=768)
def demands(quoted, overrides):
    reqs = [dict(quote=q, kind=kind, keywords=kw) for q, kind, kw in quoted]
    source = "; ".join(r["quote"] for r in reqs)
    groups, _ = vocabulary({"description": source}, reqs, overrides=dict(overrides))
    result = {}
    for group, kind in groups.items():
        if kind not in WEIGHT:
            continue
        options = frozenset(canonical(t) for t in group if TECH.fullmatch(t))
        if not options:
            continue
        if WEIGHT[kind] > result.get(options, 0):
            result[options] = WEIGHT[kind]
    return tuple(result.items())


def snapshot(db, revision=None):
    from backend.pipeline.assessment import current_revision, outdated

    revision = current_revision() if revision is None else revision
    market = Counter()
    unique = Counter()
    data = []
    total = dupes = evaluated = 0
    for row in db.execute("""SELECT j.id,j.title,j.description,j.location,j.match_score,j.remote_eligible,j.duplicate_of,
        j.status,j.llm_rationale_json,c.name AS company,c.active company_active,v.state,a.submitted_at FROM jobs j JOIN companies c ON c.id=j.company_id
        LEFT JOIN vacancy_checks v ON j.id=v.job_id LEFT JOIN applications a ON j.id=a.job_id ORDER BY j.id"""):
        total += 1
        found = mentions(row["title"] or "", row["description"] or "")
        market.update(found)
        if row["duplicate_of"] is not None:
            dupes += 1
            continue
        unique.update(found)
        analysis = json.loads(row["llm_rationale_json"] or "{}")
        reqs = analysis.get("requirements") or []
        if not reqs:
            continue
        evaluated += 1
        sources = [normalized(clean(row[k])) for k in ("title", "description", "location")]
        quoted = tuple(
            (r["quote"], r["kind"], tuple(r.get("keywords") or []))
            for r in reqs
            if r.get("quote_verified")
            and r.get("quote")
            and r.get("kind") in WEIGHT
            and any(normalized(r["quote"]) in src for src in sources)
        )
        groups = demands(quoted, tuple(sorted((analysis.get("keyword_overrides") or {}).items())))
        active = (
            row["status"] in ("scored", "ready_for_review")
            and row["company_active"]
            and revision is not None
            and not outdated(analysis, revision)
            and row["state"] == "active"
            and not row["submitted_at"]
            and row["remote_eligible"] in ("confirmed", "likely")
        )
        data.append(
            dict(
                id=row["id"],
                title=row["title"],
                company=row["company"],
                groups=groups,
                track=analysis.get("track"),
                active=active,
                remote=row["remote_eligible"],
                score=row["match_score"],
                decision=analysis.get("decision"),
                pending=[
                    r["name"]
                    for r in reqs
                    if r.get("name") and r.get("kind") in ("mandatory", "contract") and r.get("status") in ("missing", "unknown")
                ],
            )
        )
    return dict(total=total, duplicates=dupes, market=market, unique=unique, evaluated=evaluated, jobs=data)


def project_pairs(jobs, allowed):
    demand = Counter()
    for job, _, gaps, _ in jobs:
        if not job["active"] or job["decision"] == "blocked":
            continue
        missing = {next(iter(group)) for group, weight in gaps if weight == 4 and len(group) == 1}
        demand.update(combinations(sorted(missing & allowed), 2))
    return sorted((pair for pair in demand if demand[pair] >= 2), key=lambda pair: (-demand[pair], pair))[:3]


def simulate(dataset, profile, *, scope="active", track="", minimum=0, selected=(), mandatory=False):
    proven, stack, declared, partial = inventory(profile)
    base = proven | stack
    plan = {canonical(t) for t in selected}
    cohort = [
        j
        for j in dataset["jobs"]
        if (scope == "evaluated" or j["active"])
        and (scope != "review" or j["decision"] == "review")
        and (scope != "confirmed" or j["remote"] == "confirmed")
        and (not track or track == j["track"])
        and (j["score"] or 0) >= minimum
    ]
    jobs = []
    relevant = Counter()
    required = Counter()
    for j in cohort:
        groups = [(opts, w) for opts, w in j["groups"] if not mandatory or w == 4]
        if not groups:
            continue
        relevant.update(set().union(*(g for g, _ in groups)))
        required.update(set().union(*(g for g, w in groups if w == 4 and len(g) == 1)))
        total = sum(w for _, w in groups)
        gaps = [(g, w) for g, w in groups if not g & base]
        current = 100 * (total - sum(w for g, w in gaps)) / total
        jobs.append((j, total, gaps, current))
    n = len(jobs)
    before = mean(j[3] for j in jobs) if n else 0

    def impact(keys, detail=False):
        gain = 0
        improved = completed = 0
        rows = []
        for j, total, gaps, current in jobs:
            hits = sum(w for g, w in gaps if g & keys)
            if not hits:
                continue
            diff = 100 * hits / total
            gain += diff
            improved += 1
            remaining = [g for g, w in gaps if w == 4 and not g & keys]
            completed += int(not remaining and any(w == 4 for _, w in gaps))
            if detail:
                rows.append(
                    {
                        **{k: j[k] for k in ("id", "title", "company", "pending", "decision", "score", "remote")},
                        "before": round(current, 1),
                        "after": round(current + diff, 1),
                        "covered": sorted({label(k) for g, _ in gaps for k in g & keys}),
                        "remaining": sorted(" / ".join(sorted(map(label, g))) for g in remaining),
                    }
                )
        response = dict(
            gain=round(gain / n, 2) if n else 0, after=round(before + gain / n, 2) if n else None, improved=improved, completed=completed
        )
        if detail:
            response["jobs"] = sorted(rows, key=lambda x: (-(x["score"] or 0), x["id"]))
        return response

    choices = []
    for k in set(dataset["market"]) | set(relevant) | declared | base | {canonical(t) for _, tech, _ in PROJECTS for t in tech.split("|")}:
        if not TECH.fullmatch(label(k)) and not TECH.fullmatch(k):
            continue
        choices.append(
            dict(
                key=k,
                label=label(k),
                market=dataset["market"][k],
                unique=dataset["unique"][k],
                demand=relevant[k],
                required=required[k],
                evidence="verified"
                if k in proven
                else "stack"
                if k in stack
                else "partial"
                if k in partial
                else "declared"
                if k in declared
                else "absent",
                **impact({k}),
            )
        )
    choices.sort(key=lambda x: (-x["gain"], -x["demand"], -x["unique"], x["key"]))
    # Forward selection recomputes marginal benefits after covering OR groups.
    path = []
    selected_keys = set()
    for _ in range(6):
        available = [q["key"] for q in choices if q["gain"] and q["key"] not in selected_keys]
        if not available:
            break
        pick = max(available, key=lambda k: impact(selected_keys | {k})["gain"])
        prior = impact(selected_keys)["gain"]
        selected_keys.add(pick)
        now = impact(selected_keys)
        if now["gain"] <= prior:
            break
        path.append(dict(key=pick, marginal=round(now["gain"] - prior, 2), **now))
    catalog = []
    for title, tech, proof in PROJECTS:
        keys = sorted(set(map(canonical, tech.split("|"))))
        catalog.append(dict(title=title, keys=keys, proof=proof, **impact(set(keys))))
    for pair in project_pairs(jobs, {q["key"] for q in choices}):
        if any(item["keys"] == list(pair) for item in catalog):
            continue
        first, second = map(label, pair)
        proof = (
            f"Procesa un lote de vacantes sintéticas con {first} y {second}. "
            "Documenta el papel de cada tecnología, prueba duplicados y fallos, y publica tiempos reproducibles."
        )
        catalog.append(dict(title=f"Laboratorio de vacantes con {first} y {second}", keys=list(pair), proof=proof, **impact(set(pair))))
    catalog.sort(key=lambda x: (-x["gain"], -x["improved"], x["title"]))
    best = []
    for size in (2, 3):
        combos = []
        for combo in combinations(catalog, size):
            keys = sorted(set().union(*(j["keys"] for j in combo)))
            combos.append(dict(titles=[j["title"] for j in combo], keys=keys, **impact(set(keys))))
        best.append(max(combos, key=lambda x: (x["gain"], x["improved"], -len(x["keys"]))))
    return dict(
        total=dataset["total"],
        duplicates=dataset["duplicates"],
        evaluated=dataset["evaluated"],
        cohort=len(cohort),
        analyzed=n,
        blocked=sum(j["decision"] == "blocked" for j in cohort),
        before=round(before, 2) if n else None,
        choices=choices,
        path=path,
        projects=catalog,
        combinations=best,
        scenario=impact(plan, True),
    )
