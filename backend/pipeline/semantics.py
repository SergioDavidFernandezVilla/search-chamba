"""Conservative bilingual evidence relationships, evaluated entirely offline."""

import re
import unicodedata

CONCEPTS = {
    "llm": r"llms?|large language models?|modelos? de lenguaje",
    "rag": r"rag|retrieval.augmented generation|generacion aumentada por recuperacion",
    "evaluation": r"evals?|benchmark(?:s|ing)?|recall@\d|mrr@\d|f1|evaluacion de modelos|model evaluation",
    "payments": r"payments?|pagos?|stripe|webhooks? de pago",
    "webhook": r"webhooks?",
    "auth": r"oauth|jwt|authentication|autenticacion",
    "mcp": r"mcp|model context protocol",
    "concurrency": r"concurren(?:t|cy|cia|te)|row.lock(?:ed|ing)?|per.charge locks|race.checked",
    "async": r"asincron[oa]s?|asynchronous|async(?:io)?",
    "idempotency": r"idempoten(?:t|cia|cy|te)|deduplication|deduplicacion",
    "ingestion": r"ingestion|ingesta|ingest",
    "vector": r"vector search|busqueda vectorial|faiss|pgvector|dense search|retrieval system|sistema de recuperacion",
    "fullstack": r"full[ -]?stack",
    "frontend": r"front.end|frontend|react|interfaces? web|web ui",
    "backend": r"back.end|backend|fastapi|developed apis|built apis",
    "cloud": r"cloud|nube|azure|aws|gcp",
    "iac": r"iac|infraestructura como codigo|infrastructure as code|terraform",
    "transactions": r"transaccional(?:es)?|transaction(?:al|s)?",
    "graphics": r"gpu|vulkan|rendering|renderizado",
    "api": r"apis?|restful|rest|graphql|fastapi",
    "testing": r"pruebas? (?:unitarias?|automatizadas?)|(?:unit|integration) tests?|test automation|automated testing|pytest|junit|jest|testcontainers|playwright",
    "ci_cd": r"ci[/ -]?cd|continuous integration|integracion continua|github actions|gitlab ci|jenkins",
    "containers": r"containers?|contenedores|docker|podman",
    "orchestration": r"container orchestration|orquestacion de contenedores|kubernetes|k8s",
    "nosql": r"nosql|mongodb|dynamodb",
    "relational": r"relational databases?|bases? de datos relacionales|postgres(?:ql)?|mysql|sqlite",
    "distributed": r"distributed systems?|sistemas? distribuidos?",
    "microservices": r"microservices?|microservicios?",
    "leadership": r"led a team|team leadership|liderazgo de equipos?|lidere (?:un |el )?equipo|managed a team",
    "mentoring": r"mentoring|mentored|mentoria|tutoria|mentorear",
    "observability": r"observability|observabilidad|opentelemetry|prometheus|grafana",
    "ml": r"machine learning|aprendizaje automatico|entrenamiento de modelos|model training",
    "performance": r"performance tuning|optimizacion de rendimiento|latency reduction|reduccion de latencia|speedup|tuned .{0,45}queries",
}
PATTERNS = {key: re.compile(r"\b(?:" + value + r")\b") for key, value in CONCEPTS.items()}
NEGATION = re.compile(r"\b(?:without|never|no experience|did not|not familiar|sin|nunca|no use|no utilice|no tengo|not using|no)\b[^.;\n]*")
YEARS = re.compile(r"\b(\d{1,2})\+?\s*(?:years?|anos?)\b")
STOP = set(
    "experience expertise knowledge working ability required strong skills years experiencia conocimientos trabajo habilidad manejo dominio capacidad requisitos anos desarrollador software development desarrollo engineering using with para como".split()
)


def normalize(value):
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c))


def concepts(text):
    return {name for name, pattern in PATTERNS.items() if pattern.search(text)}


def words(text):
    return set(re.findall(r"[a-z]{4,}", text)) - STOP


# Explicit contradictions must not disappear when the model shortens a citation.
INTENT = re.compile(
    r"\b(?:will learn|want to learn|looking to learn|intend to learn|intencion de aprender|"
    r"quiero aprender|voy a aprender|planeo aprender|esper[oa] aprender)\b[^.;\n]*"
)
GO_PROSE = re.compile(r"\bgo (?:home|on|into|forward|away|outside|inside|there|shopping|for a walk)\b")
SIMULATED = re.compile(r"\b(?:localstack|mock(?:ed|s)?|emulat\w*|simulat\w*|simulad\w*)\b")
PROTOTYPE = re.compile(r"\b(?:prototype|prototipo|poc|proof of concept|prueba de concepto|sandbox|tutorial)\b")
PRODUCTION = re.compile(r"\b(?:production|produccion|live environment)\b")
ADVANCED = re.compile(r"\b(?:advanced|avanzad[oa]|expert.level|nivel experto)\b")
BASIC = re.compile(r"\b(?:basic|basico|basica|beginner|introductory|introductorio|introductoria|principiante)\b")
VERSIONED = re.compile(
    r"(?<!\w)(python|java|react|node\.?js|typescript|postgres(?:ql)?|go|golang|"
    r"c\+\+|c#|webgl|vulkan)\s*v?(\d+(?:\.\d+)*)(?!\w)"
)


def evidence_text(value):
    from .ats3 import positive

    return GO_PROSE.sub(" ", INTENT.sub(" ", positive(value)))


def constraints_match(requirement, evidence):
    """Reject explicit contradictions; do not infer a version or level from a keyword."""
    if PRODUCTION.search(requirement) and (not PRODUCTION.search(evidence) or PROTOTYPE.search(evidence) or SIMULATED.search(evidence)):
        return False
    if ADVANCED.search(requirement) and BASIC.search(evidence):
        return False
    for tool, version in VERSIONED.findall(requirement):
        reported = [v for name, v in VERSIONED.findall(evidence) if name == tool]
        if reported and not any(
            v.split(".")[0] == version.split(".")[0]
            and (len(version.split(".")) == 1 or v == version or v.startswith(version + "."))
            for v in reported
        ):
            return False
    return True


def verify(req, ids, facts, technologies, companions=()):
    from .ats3 import compatible

    label = normalize(req.name)
    quote = normalize(req.quote)
    named = list(technologies(req.name))
    quoted = list(technologies(req.quote))
    required = named or quoted
    # A shortened label may omit alternatives or companion requirements.
    if len(quoted) == 1 and len(named) == 1 and named[0] <= quoted[0]:
        required = quoted
    if named and quoted and not any(group & term for group in named for term in quoted):
        return [], "unsupported"
    if len(quoted) > 1 and named:
        # A list can be split into independently audited rows. Do not require
        # the React bullet to also prove SQL when SQL has its own row.
        required = named + [g for g in quoted if not any(g & n for n in named) and not (g & set(companions))]
    meaning = concepts(label) or concepts(quote)
    years = YEARS.search(label) or YEARS.search(quote)
    keywords = words(label) or words(quote)
    relevant = []
    covered = set()
    demonstrated = set()
    duration = 0
    for key in ids:
        text = evidence_text(facts[key])
        if not constraints_match(quote, text):
            continue
        tech = set().union(*technologies(text))
        if re.search(r"\b(?:postgres(?:ql)?|mysql|sqlite)(?:\s*\d+)?\b", text):
            tech.add("sql")
        if SIMULATED.search(text):
            tech.discard("aws")
        if "fastapi" in tech or "django" in tech or "flask" in tech:
            tech.add("python")
        matches = meaning & concepts(text)
        if SIMULATED.search(text) and "aws" not in tech:
            matches.discard("cloud")
        if "fullstack" in meaning and concepts(text) >= {"frontend", "backend"}:
            matches.add("fullstack")
        if required:
            linked = any(tech & group for group in required) or bool(matches)
        elif meaning:
            linked = bool(matches)
        else:
            linked = bool(keywords) and keywords <= words(text)
        if linked:
            relevant.append(key)
            covered.update(tech)
            demonstrated.update(matches)
            for number in YEARS.findall(text):
                duration = max(duration, int(number))
    if not relevant:
        return [], "unsupported"
    if not compatible(label, " ".join(evidence_text(facts[k]) for k in relevant)):
        return [], "partial"
    if any(not group & covered for group in required) or (years and duration < int(years[1])):
        return [], "partial"
    if required and (concepts(label) - concepts(" ".join(set().union(*required)))) - demonstrated:
        return [], "partial"
    if not required and meaning - demonstrated:
        return [], "partial"
    return relevant, "technology" if required else "concept" if meaning else "keyword"
