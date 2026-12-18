"""Shared local ATS 3.0 language rules. Untrusted offer terms are never model instructions."""

import re
from functools import lru_cache
from .semantics import normalize

VERSION = "3.0"
NEGATIVE = re.compile(
    r"\b(?:not(?: using)?|never|without|no(?: experience)?|didn't|did not|lack(?:ing)?|unfamiliar with|would like|interested in|plan(?:ning|ned)?|eager to|(?<!machine )(?<!deep )learning|hoping|aspiring|want to|future|sin|nunca|quisiera|aprendiendo|planeo|me gustaria)\b[^.;\n]*",
    re.I,
)
SCOPES = {
    "regression_testing": r"regression test\w*|pruebas de regresion",
    "bug_reporting": r"bug reporting|reported bugs|reported defects|reporte de errores",
    "test_design": r"test case design|designed test cases|diseno de casos de prueba",
    "suite_ownership": r"(?:developed|maintained|created|authored|wrote) (?:automated )?test suites?|mantenimiento de suites",
    "mobile_apps": r"(?:android|ios|mobile) (?:apps?|applications?)|aplicaciones moviles",
    "db_backup": r"backups?|respaldos?|copias de seguridad",
    "failover": r"failover|conmutacion por error",
    "modelling": r"data modell?ing|modelado de datos",
    "automation": r"automation|automat(?:ed|ing|izar|izacion)",
    "stored_procedures": r"stored procedures?|procedimientos? almacenados?",
    "threads": r"multi.threading|multithreading|threads?|multihilo",
    "compatibility": r"without breaking|backward.{0,3}compatib\w*|retrocompatib\w*",
    "secrets": r"secrets management|gestion de secretos",
    "privileges": r"least.privilege|minimo privilegio",
    "model_scaling": r"scaling (?:ml )?models|escalado de modelos",
    "processing": r"data processing|procesamiento de datos",
    "advanced": r"avanzad[oa]|advanced level",
    "multiple_clouds": r"multi.cloud|multicloud|multiple cloud providers",
    "native_cloud": r"cloud.native|nativ[oa]s? de nube",
    "managed_mongo": r"mongodb atlas|database.as.a.service|db[a]+s",
    "nonrelational": r"nosql|mongodb|dynamodb|cassandra",
    "principal_language": r"primary language|lenguaje principal",
    "third_party": r"third.party apis?|external apis?|apis? de terceros|public apis?",
    "protect_apps": r"securing applications|application security|security countermeasures|seguridad de aplicaciones",
    "integration": r"api integrations?|integracion de apis?",
    "mutex": r"mutex(?:es)?|mutual exclusion",
    "atomic": r"atomics?|atomic operations",
    "technical_direction": r"lead (?:end.to.end )?technical decisions|technical direction|direccion tecnica",
    "preference": r"enjoys?|passionate|pasion por",
    "proficiency": r"intermedio|intermediate level|advanced knowledge|expert.level",
    "production": r"production|produccion|live environment",
    "leadership": r"leadership|led (?:a |the )?team|managed (?:a |the )?team|liderazgo|lider[eó] (?:un )?equipo",
    "mentoring": r"mentoring|mentored|mentoria|tutoria",
    "management": r"engineering management|people management|managed engineers|managing engineers|gestion de equipos",
    "strategy": r"roadmap|strategy|hoja de ruta|estrategia",
    "ownership": r"owned|ownership|owner of|a cargo de|responsable de",
    "enterprise": r"enterprise|large.scale|corporate|empresarial|gran escala",
    "clients": r"customers?|clients?|clientes?",
    "sectors": r"banking|banca|fintech|healthcare|medical|salud|insurance|logistics|manufacturing|supply chain|government|education sector",
    "scale": r"international|global|worldwide|million[s]?|billions?|millones",
    "certification": r"certified|certification[s]?|certificad[oa]|certificacion",
    "operations": r"on.call|incident response|guardias|respuesta a incidentes",
    "tenancy": r"multi.tenant|multi.inquilino",
    "monitoring": r"monitoring|monitoreo|observability|monitorizacion",
    "governance": r"governance|gobernanza",
    "administration": r"platform administration|administracion de plataformas",
    "public_api": r"public apis?|apis? publicas?|external.facing",
    "metering": r"usage.metering|billing|facturacion",
    "sql_joins": r"joins?|uniones sql",
    "replication": r"replication|replicacion",
    "classical_model": r"classical model|modelo clasico",
    "integrations": r"integration architectures?|arquitectura de integracion",
    "seniority": r"staff engineer|principal engineer|senior|director|head of|chief|manager|team lead",
    "education": r"degree|bachelor|master.s degree|doctorate|phd|licenciatura|maestria|doctorado",
}
SCOPE = {k: re.compile(r"\b(?:" + v + r")\b") for k, v in SCOPES.items()}
DOMAIN = {
    "payments": r"payments?|pagos?|stripe",
    "billing": r"billing|facturacion",
    "subscriptions": r"subscriptions?|suscripciones?",
    "idempotency": r"idempoten\w*|deduplication|deduplicacion",
    "reconciliation": r"reconciliation|conciliacion",
    "retries": r"retries|retry|reintentos?",
    "migrations": r"migrations?|migraciones?",
    "data modeling": r"data model(?:s|ing)?|modelado de datos",
    "stateful workflows": r"stateful workflows?|flujos con estado",
    "retrieval": r"retrieval|recuperacion de informacion",
    "embeddings": r"embeddings?",
    "reranking": r"re.?ranking|rerankers?",
    "latency": r"latency|latencia",
    "indexing": r"indexing|indexacion",
    "GPU": r"gpu|gpus",
    "rendering": r"rendering|renderizado",
    "graphics": r"graphics|graficos",
    "debugging": r"debugging|depuracion",
    "replication": r"replication|replicacion",
    "vacuum": r"vacuum",
    "query plans": r"query plans?|planes de ejecucion",
    "edge computing": r"edge computing",
    "testing": r"automated testing|pruebas automatizadas",
    "REST API": r"rest apis?",
}
DOMAIN_RX = {k: re.compile(r"\b(?:" + v + r")\b") for k, v in DOMAIN.items()}


def signals(value, patterns=SCOPE):
    text = normalize(value)
    return {k for k, pattern in patterns.items() if pattern.search(text)}


@lru_cache(maxsize=512)
def positive(value):
    # Remove non-experiential clauses, not just a single negated token.
    cleaned = NEGATIVE.sub(" ", value)
    cleaned = re.sub(r"(?i)\bgo[- ](?:to|live|ahead|back|out|further|through|beyond)\b|\breact (?:to|quickly)\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(?:swift (?:support|response|delivery)|rest (?:of|days?|periods?)|rust removal)\b", " ", cleaned)
    return normalize(cleaned)


def compatible(label, proof):
    # An example or an alternative is not an additional mandatory technology.
    if not re.search(r"\b(?:or|o|such as|e\.g|por ejemplo)\b", label):
        for term in ("saml", "oidc", "scim", "mtls", "sso", "pydantic", "gin", "pyside", "unreal", "qt"):
            pattern = rf"\b{term}\b"
            if re.search(pattern, label) and not re.search(pattern, proof):
                return False
    required = signals(label)
    supported = signals(proof)
    if required - supported:
        return False
    if "terraform" in label and re.search(r"\b(?:azure|aws|gcp|cloud infrastructure)\b", label):
        cloud = r"\b(?:azure|aws|gcp|cloud infrastructure)\b"
        tool = r"\b(?:terraform|iac)\b"
        linked = any(re.search(a + r"[^.;]{0,75}" + b, proof) for a, b in ((cloud, tool), (tool, cloud)))
        if not linked or re.search(
            r"\b(?:emulat\w+|localstack|simulat\w+)\b", proof
        ):
            return False
    if "production" in required and re.search(r"\b(?:sandbox|tutorial|mock|simulat\w*|emulat\w*|proof of concept)\b", proof):
        return False
    demands = signals(label, DOMAIN_RX)
    if len(demands) > 1 and not re.search(r"\b(?:or|o)\b", label) and demands - signals(proof, DOMAIN_RX):
        return False
    return True


def verify_sentence(value, facts, technologies, *, summary=False, extra_terms=()):
    """Check high-risk relations per sentence. Summaries may synthesize verified skills across blocks."""
    from . import taxonomy

    allowed_extra = set()
    for item in extra_terms:
        low = (item or "").strip().lower()
        if low:
            allowed_extra.add(low)
            allowed_extra.add(taxonomy.canonical_term(low))
    joined_facts = " ".join(facts.values()).lower()
    fact_canonicals = {taxonomy.canonical_term(w) for w in re.findall(r"[a-zA-Z0-9+#.-]{2,}", joined_facts)} | allowed_extra
    sources = [(positive(s), set().union(*technologies(positive(s)))) for s in facts.values()]
    all_scopes = set().union(*(signals(s) for s, _ in sources)) if sources else set()
    split_rx = (
        r"(?<=[.!?])\s+|[;\n]"
        r"|\s+and\s+(?=(?:developed|built|implemented|delivered|designed)\b)"
        r"|\s+y\s+(?=(?:desarroll[eé]|constru[ií]|implement[eé]|diseñ[eé]|entregu[eé]|cre[eé]|prob[eé]|optimic[eé])\b)"
    )
    for sentence in re.split(split_rx, value, flags=re.I):
        if not sentence.strip():
            continue
        wanted = signals(sentence)
        tokens = set().union(*technologies(sentence))
        for scope in wanted:
            if scope not in all_scopes:
                raise LookupError("El alcance o responsabilidad de la frase no figura en la fuente.")
        for pattern in ("sectors", "scale", "seniority"):
            if set(SCOPE[pattern].findall(normalize(sentence))) - set(SCOPE[pattern].findall(normalize(joined_facts))):
                raise LookupError("El sector, nivel o escala no consta en los logros.")
        if not summary:
            if len(tokens) > 1 and not any(tokens <= tech for _, tech in sources):
                # Multi-stack claims can join achievements from the same role only.
                if not any(
                    set().union(*(tech for (key, _), (_, tech) in zip(facts.items(), sources) if key.rsplit("_b", 1)[0] == group))
                    >= tokens
                    for group in {k.rsplit("_b", 1)[0] for k in facts if "_b" in k}
                ):
                    raise LookupError("La frase combina tecnologías de trabajos distintos. Separa las afirmaciones.")
            for scope in wanted - {"education"}:
                if tokens and not any(scope in signals(s) and tokens <= tech for s, tech in sources):
                    raise LookupError("Falta una fuente que vincule la responsabilidad con esas tecnologías.")
        for word in re.findall(r"\b(?:[A-Z][a-z]+[A-Z][\w]*|[A-Z]{3,})\b", sentence):
            low = word.lower()
            canon = taxonomy.canonical_term(low)
            if (
                low not in joined_facts
                and low not in allowed_extra
                and canon not in fact_canonicals
                and word not in ("SQL", "API", "REST", "UI", "GPU")
            ):
                raise LookupError("Herramienta o sigla no acreditada en el origen.")
