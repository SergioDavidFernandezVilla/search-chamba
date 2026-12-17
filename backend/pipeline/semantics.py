"""Conservative bilingual evidence relationships, evaluated entirely offline."""

import re
import unicodedata

CONCEPTS = {
    "api": r"apis?|restful|rest|graphql|fastapi",
    "testing": r"pruebas? (?:unitarias?|automatizadas?)|unit tests?|test automation|automated testing|pytest|junit|jest",
    "ci_cd": r"ci[/ -]?cd|continuous integration|integracion continua|github actions|gitlab ci|jenkins",
    "containers": r"containers?|contenedores|docker|podman",
    "orchestration": r"container orchestration|orquestacion de contenedores|kubernetes|k8s",
    "relational": r"relational databases?|bases? de datos relacionales|postgres(?:ql)?|mysql|sqlite",
    "distributed": r"distributed systems?|sistemas? distribuidos?",
    "microservices": r"microservices?|microservicios?",
    "leadership": r"led a team|team leadership|liderazgo de equipos?|lidere (?:un |el )?equipo|managed a team",
    "mentoring": r"mentoring|mentored|mentoria|tutoria|mentorear",
    "observability": r"observability|observabilidad|opentelemetry|prometheus|grafana",
    "ml": r"machine learning|aprendizaje automatico|entrenamiento de modelos|model training",
    "performance": r"performance tuning|optimizacion de rendimiento|latency reduction|reduccion de latencia",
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


def verify(req, ids, facts, technologies):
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
    meaning = concepts(label) or concepts(quote)
    years = YEARS.search(label) or YEARS.search(quote)
    keywords = words(label) or words(quote)
    relevant = []
    covered = set()
    demonstrated = set()
    duration = 0
    for key in ids:
        text = NEGATION.sub("", normalize(facts[key]))
        tech = set().union(*technologies(text))
        if tech & {"postgresql", "mysql"} or "sqlite" in text:
            tech.add("sql")
        if "fastapi" in tech or "django" in tech or "flask" in tech:
            tech.add("python")
        matches = meaning & concepts(text)
        if required:
            linked = any(tech & group for group in required)
        elif meaning:
            linked = bool(matches)
        else:
            linked = bool(keywords & words(text))
        if linked:
            relevant.append(key)
            covered.update(tech)
            demonstrated.update(matches)
            for number in YEARS.findall(text):
                duration = max(duration, int(number))
    if not relevant:
        return [], "unsupported"
    if any(not group & covered for group in required) or (years and duration < int(years[1])):
        return [], "partial"
    if required and (concepts(label) - concepts(" ".join(set().union(*required)))) - demonstrated:
        return [], "partial"
    if not required and meaning - demonstrated:
        return [], "partial"
    return relevant, "technology" if required else "concept" if meaning else "keyword"
