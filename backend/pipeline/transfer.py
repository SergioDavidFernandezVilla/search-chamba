"""Auditable analogies. No partial match authorizes an application or a CV claim."""

import re
from functools import lru_cache

from .ats3 import positive
from .semantics import normalize, words

# A demand, an independent evidence pattern and a boundary for each analogy.
RULES = (
    (
        "Validación de resultados",
        r"regression testing|test case design|pruebas de regresion|diseno de pruebas",
        r"reproduc\w* .{0,30}sql outcomes|ctest suites|test suites with ctest|silhouette accuracy",
        "Reproducir resultados o ejecutar suites no acredita diseñar casos ni mantener regresiones.",
    ),
    (
        "Integridad de datos",
        r"data integrity|data protection|integridad de datos|auditability",
        r"immutability triggers|sha-256 snapshots|reconciliation cli",
        "El mecanismo verificado no acredita una certificación ni cumplimiento normativo.",
    ),
    (
        "Fiabilidad",
        r"fault.toleran\w*|reliab\w*|resilien\w*|toleran\w* a fallos|fiabilidad|reintentos|partial failures",
        r"duplicate webhooks|idempoten\w*|crash.resilient|duplicate guard|deduplication|backoff",
        "Demostrar escala, disponibilidad y operación real por separado.",
    ),
    (
        "Concurrencia",
        r"concurren\w*|parallelism|multi.thread\w*|thread.safe|procesamiento asincrono|asynchronous (?:jobs|processing|programming|architecture|tasks|systems|workflows)",
        r"concurrent|per.charge locks|row.locked|thread pool|asyncio",
        "Comprobar el lenguaje, el modelo de ejecución y la carga exigidos.",
    ),
    (
        "Diseño de API",
        r"restful|rest apis?|apis? rest|api design|design\w* (?:and build\w* )?(?:\w+ ){0,3}apis|api integrations?|integracion de apis",
        r"fastapi (?:endpoints?|rag service|sse)|polling \d+ public|hmac stripe webhooks",
        "No acredita un protocolo, proveedor, framework ni escala concretos.",
    ),
    (
        "Pagos y transacciones",
        r"billing|payments?|facturacion|pagos|transacci\w*|transactional|subscriptions|suscripciones|consistency|consistencia",
        r"stripe webhooks?|append.only ledger|payment event|transactional river",
        "Distinguir consistencia e idempotencia del ciclo de facturación completo.",
    ),
    (
        "Seguridad de aplicaciones",
        r"(?:application|web|api|software|product) security|security (?:and design|best practices)|seguridad de (?:aplicaciones|apis)|authentication|authorization|identity and access|sso|access control|oauth|autenticacion|rbac|jwt|hmac",
        r"oauth|rbac|row.level security|jwt rotation|hmac checks|authorization gaps",
        "Confirmar estándares concretos y alcance de seguridad requerido.",
    ),
    (
        "Rendimiento",
        r"performance (?:tuning|optimization|issues|bottlenecks)|low.latency|latencia|optimiza\w* (?:el |de )?rendimiento|query optimization",
        r"speedup|median keyset|latency|page load speed|ms p95",
        "Validar carga y entorno. Un benchmark local no prueba rendimiento en producción.",
    ),
    (
        "Recuperación de información",
        r"retrieval|information retrieval|search engine|busqueda vectorial|bm25|reranking|ranking|rag|vector search|semantic search",
        r"faiss|crossencoder|pgvector|recall@3|full.text search",
        "Comprobar método, tamaño del índice y tráfico. Recuperación vectorial no demuestra BM25.",
    ),
    (
        "Evaluación de IA",
        r"llm\w*|generative ai|ia generativa|ai agents?|agentic|agentes de (?:ia|inteligencia artificial)|ai evaluation|evaluacion de modelos",
        r"micro.f1|human.in.the.loop|anti.hallucination|crossencoder|llm baseline|hitl reviews",
        "Verificar despliegue, herramientas y responsabilidades sobre modelos.",
    ),
    (
        "Pipelines de datos",
        r"data pipelines?|data ingestion|ingesta|etl|stream processing|data processing|ingestion pipelines?",
        r"ingestion pipeline|pdf/web ingestion|asyncio",
        "Confirmar orquestación y volumen. No demuestra Spark ni Kafka.",
    ),
    (
        "Gráficos",
        r"rendering|renderizado|graphics programming|computer graphics|gpu programming|gpu compute",
        r"vulkan|rendering speedup|webgpu|shader graph",
        "Confirmar motor, API y plataforma exigidos.",
    ),
    (
        "Persistencia de datos",
        r"data model(?:l?ing)?|database design|modelado de datos|diseno de bases de datos|database schemas?|esquemas de datos|schema design",
        r"table sqlite wal schema|append.only ledger|ephemeral schemas",
        "Comprobar el modelo, el motor y la responsabilidad de diseño solicitados.",
    ),
    (
        "Pruebas de software",
        r"test suites?|test case design|regression testing|software testing principles|diseno de casos de prueba|pruebas de regresion",
        r"ctest|unit and integration tests|reproduc\w+ \d+/\d+ sql outcomes",
        "Ejecutar pruebas no demuestra por sí solo diseño y mantenimiento de suites, regresión o reporte de defectos.",
    ),
    (
        "Validación de software",
        r"automated testing|test automation|testing automatizado|automatizacion de pruebas|integration tests?|pruebas de integracion|quality assurance",
        r"testcontainers|integration testing|verified in ci|unit tests?",
        "Las pruebas de integración no acreditan un puesto de QA ni una plataforma de pruebas específica.",
    ),
    (
        "Arquitectura",
        r"software architecture|system design|arquitectura de software|diseno de sistemas|architectural decisions",
        r"architected|modular vulkan|saas backend",
        "El diseño técnico de un proyecto no implica liderazgo de equipos ni escala empresarial.",
    ),
    (
        "Trabajo con clientes",
        r"client.facing|customer.facing|clientes|customer requirements|customer needs",
        r"delivered client web applications|delivered .{1,30} for clients",
        "Una entrega a clientes no demuestra preventa, presentaciones ni dirección de cuentas.",
    ),
    (
        "Desarrollo web",
        r"web and mobile|web y movil|web applications|web apps|front.end development|frontend development|aplicaciones web",
        r"delivered (?:client )?web applications|react .{0,40}studio|web/desktop studio|web and desktop editor",
        "La experiencia web no demuestra desarrollo móvil nativo.",
    ),
    (
        "Infraestructura",
        r"infrastructure as code|infraestructura como codigo|cloud infrastructure|cloud provisioning|iac|terraform",
        r"provisioned cloud environments|terraform workflows",
        "Separar recursos reales de emulación y confirmar proveedor y entorno.",
    ),
)
PAIRS = [
    (name, re.compile(r"\b(?:" + demand + r")\b"), re.compile(r"\b(?:" + proof + r")\b"), limit) for name, demand, proof, limit in RULES
]


@lru_cache(maxsize=512)
def domains(value):
    text = positive(value)
    return tuple(name for name, _, pattern, _ in PAIRS if pattern.search(text))


def analogies(rows, facts):
    by_topic = {}
    tokens = {k: words(positive(v)) for k, v in facts.items()}
    for key, text in facts.items():
        for topic in domains(text):
            by_topic.setdefault(topic, []).append(key)
    result = []
    for i, row in enumerate(rows):
        if row["kind"] == "contract" or row["status"] != "unknown" or not row["quote_verified"]:
            continue
        label, quote = normalize(row["name"]), positive(row["quote"])
        if re.search(
            r"\b(?:not required|not necessary|no se requiere|no es necesario|nice to have but not required)\b", normalize(row["quote"])
        ):
            continue
        for topic, demand, _, limit in PAIRS:
            if topic in by_topic and demand.search(label) and demand.search(quote):
                # Prefer overlap with the actual task, then specificity within the evidence.
                terms = words(label) | words(quote)
                pattern = next(rx for name, _, rx, _ in PAIRS if topic == name)

                def relevance(key):
                    overlap = tokens[key] & terms
                    return -len(overlap), -len(set(pattern.findall(positive(facts[key])))), key

                candidates = sorted(by_topic[topic], key=relevance)
                result.append(dict(index=i, competency=topic, evidence_ids=candidates[:2], limit=limit))
                break
    return result


def corroborate(entry, quote, facts):
    """Only bounded, independently sufficient combinations earn equivalence."""
    label = normalize(entry["name"])
    if re.fullmatch(r"experience with relational databases(?: \(e\.g\.,? (?:ms )?sql server\))?\.?", quote):
        if not re.search(r"relational databases|bases de datos relacionales", label):
            return None
        groups = [r"postgres(?:ql)?|sqlite|mysql"]
        reason = "Base relacional acreditada. El producto citado como ejemplo no es obligatorio."
    elif re.fullmatch(r"experiencia con bases de datos sql, particularmente postgresql, y bases de datos nosql\.?", quote):
        if label != "nosql":
            return None
        groups = [r"postgresql", r"mongodb|dynamodb"]
        reason = "Hay logros verificables tanto con PostgreSQL como con una base documental."
    elif re.fullmatch(r"(?:hands.on )?experience (?:working )?with restful apis\.?", quote):
        groups = [r"restful apis?|rest apis?"]
        reason = "La evidencia documenta el uso de APIs REST."
    elif re.fullmatch(r"(?:experience with |experiencia en )?(?:fault.tolerant systems|sistemas tolerantes a fallos)\.?", quote):
        groups = [r"crash.resilient|fault.tolerant|recuperacion ante fallos"]
        reason = "El logro documenta recuperación ante fallos."
    else:
        return None
    selected = []
    for pattern in groups:
        key = next((k for k, text in facts.items() if re.search(r"\b(?:" + pattern + r")\b", positive(text))), None)
        if key is None:
            return None
        selected.append(key)
    return "equivalent", list(dict.fromkeys(selected)), reason
