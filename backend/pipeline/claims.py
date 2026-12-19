"""Local bilingual consistency checks. Findings contain labels, never source prose."""

import re
from dataclasses import dataclass
from decimal import Decimal

from .positioning import FOCUS, contains

METRICS = {
    "latencia": r"latency|latencia",
    "tiempo de respuesta": r"response time|tiempo de respuesta",
    "memoria": r"memory(?: usage| consumption)?|memoria|ram",
    "tiempo por cuadro": r"frame time|tiempo por cuadro",
    "FPS": r"fps|frames per second|cuadros por segundo",
    "rendimiento": r"throughput|rendimiento",
    "costos": r"costs?|cost[eo]s?|gastos?",
    "errores": r"errors?|error rate|errores|tasa de errores",
    "precisión": r"precision|precisión",
    "exactitud": r"accuracy|exactitud",
    "cobertura": r"(?:test )?coverage|cobertura",
    "disponibilidad": r"uptime|availability|disponibilidad",
    "usuarios": r"users?|usuarios?",
    "experiencia": r"years?|años?",
    "consumo de CPU": r"cpu(?: usage)?|uso de cpu",
    "tiempo de ejecución": r"runtime|execution time|tiempo de ejecución",
}
METRIC = re.compile(r"\b(?:" + "|".join(f"(?P<m{i}>{p})" for i, p in enumerate(METRICS.values())) + r")\b", re.I)
NUMBER = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)\s*(%|percent\b|por ciento\b|"
    r"(?:ms|milliseconds?|milisegundos?|seconds?|segundos?|s|gb|mb|tb|kb|fps|x|years?|años?|hours?|horas?)\b)?",
    re.I,
)
DOWN = r"reduce[ds]?|reducing|reduction|cut|decreas\w*|lowered|saved|reduje|redujimos|redujo|reducción|disminu\w*|baj[óé]"
UP = r"increas\w*|raised|grew|boosted|aument\w*|increment\w*|subi[óí]"
DIRECTION = re.compile(rf"\b(?:(?P<down>{DOWN})|(?P<up>{UP}))\b", re.I)
LIMIT = re.compile(r"\b(up to|at most|about|roughly|approximately|estimated|hasta|aproximadamente|estimad[oa]s?|cerca de)\b|[~≈]", re.I)
SCOPES = re.compile(r"\b(api|inference|inferencia|query|consultas?|p50|p95|p99)\b", re.I)
TOOL_NAMES = sorted(
    {t for spec in FOCUS.values() for t in spec["terms"]}
    | {"AWS", "Kubernetes", "Azure", "GCP", "Kafka", "MongoDB", "C#", "Linux", "CMake", "Terraform"},
    key=str.casefold,
)
QUALITIES = [
    ("liderazgo", r"led|managed (?:a |the )?team|spearheaded|lideré|dirigí|encabecé|estuve a cargo"),
    ("autoría exclusiva", r"single-handedly|solely|by myself|sole developer|alone|por mi cuenta|yo solo|en solitario"),
    ("uso en producción", r"in production|to production|production-grade|production workloads|en producción|a producción"),
    ("nivel profesional", r"senior (?:software |backend )?engineer|tech lead|principal engineer|ingeniero senior"),
]
NEG = re.compile(r"\b(no|not|never|without|didn't|sin|nunca|failed to|unable to|could not)\b", re.I)
FUTURE = re.compile(r"\b(would|hope to|aim to|plan to|want to|goal is|me gustaría|quiero|mi objetivo|planeo)\b", re.I)


@dataclass(frozen=True)
class Measure:
    number: Decimal
    unit: str
    metric: str
    scope: frozenset
    direction: str
    relation: str
    limit: str
    negative: bool
    tools: frozenset


def tools(text):
    return frozenset(t for t in TOOL_NAMES if contains(text, t))


def clauses(text):
    return re.split(r"(?<=[.!?;])\s+|\n+|(?:,\s*|\s+(?:and|but|y|pero)\s+)(?=(?:I |we )?(?:" + DOWN + "|" + UP + r")\b)", text, flags=re.I)


def parse_number(raw):
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", raw):
        return Decimal(raw.replace(",", ""))
    return Decimal(raw.replace(",", "."))


def unit(value):
    u = (value or "").casefold()
    for label, pattern in [
        ("%", "percent|por ciento"),
        ("ms", "milliseconds?|milisegundos?"),
        ("s", "seconds?|segundos?"),
        ("years", "years?|años?"),
        ("h", "hours?|horas?"),
    ]:
        if re.fullmatch(pattern, u):
            return label
    return u


def measures(sentence):
    metrics = list(METRIC.finditer(sentence))
    directions = list(DIRECTION.finditer(sentence))
    tech = tools(sentence)
    previous = 0
    for n in NUMBER.finditer(sentence):
        prefix = sentence[: n.start()]
        before = [m for m in metrics if m.end() <= n.start()]
        after = [m for m in metrics if m.start() >= n.start()]
        m = before[-1] if before else None
        if after and (not m or (m.end() <= previous and after[0].start() - n.end() < 14)):
            m = after[0]
        name = list(METRICS)[int(m.lastgroup[1:])] if m else ""
        u = unit(n[2])
        if u == "years":
            name = "experiencia"
        if u == "fps" and not name:
            name = "FPS"
        direction = next((d.lastgroup for d in reversed(directions) if d.start() < n.start()), "")
        relation = ""
        if re.search(r"\b(from|desde|de)\s*$", prefix, re.I) and re.match(r"\s*(to|a)\s+\d", sentence[n.end() :], re.I):
            relation = "from"
        elif re.search(r"\b(to|a|al)\s*$", prefix, re.I):
            relation = "to"
        elif re.search(r"\b(by|en|un|una)\s*$", prefix, re.I) or (direction and u == "%"):
            relation = "by"
        qualifier = LIMIT.search(sentence[previous : n.start()])
        limit = "" if not qualifier else ("max" if qualifier[0].lower() in ("up to", "at most", "hasta") else "approx")
        local = sentence[max(0, m.start() - 20) : m.end() + 12] if m else ""
        scope = frozenset(
            {"inferencia": "inference", "consulta": "query", "consultas": "query"}.get(x.lower(), x.lower()) for x in SCOPES.findall(local)
        )
        yield Measure(parse_number(n[1]), u, name, scope, direction, relation, limit, bool(NEG.search(prefix)), tech)
        previous = n.end()


def mismatch(c, e):
    if c.unit != e.unit:
        return "La unidad de la cifra no coincide con la evidencia."
    if c.metric and e.metric and c.metric != e.metric:
        return "La cifra corresponde a otra métrica. Revisa " + c.metric + "."
    if c.scope and e.scope and c.scope.isdisjoint(e.scope):
        return "El contexto de la medición no coincide."
    if c.direction and e.direction and c.direction != e.direction:
        return "El sentido del cambio es opuesto al de la evidencia."
    if c.relation and e.relation and c.relation != e.relation:
        return "Distingue la variación del valor inicial o final."
    if e.limit and c.limit != e.limit:
        return "Conserva el límite o la aproximación de la cifra original."
    if e.negative != c.negative:
        return "Se cambió la negación de un resultado."
    return ""


def negated_tool(sentence, tool):
    return bool(
        re.search(
            r"\b(?:without|sin|never used|did not use|didn't use|no usé|nunca usé|"
            r"no utilicé|instead of|en lugar de)\s+(?:using |usar )?" + re.escape(tool) + r"(?![\w+#])",
            sentence,
            re.I,
        )
    )


def audit(text, facts):
    errors, warnings = [], []
    evidence = [s for fact in facts.values() for s in clauses(fact) if s.strip()]
    source = [m for s in evidence for m in measures(s)]
    known = tools(" ".join(evidence))
    # Preserve checks for embedded version numbers such as GPT4 or v2.
    versions = r"(?<=[a-zA-Z])\d+(?:\.\d+)*"
    if set(re.findall(versions, text)) - set(re.findall(versions, " ".join(evidence))):
        errors.append("Revisa la versión o identificador numérico citado.")
    count = 0
    for sentence in clauses(text):
        if not sentence.strip():
            continue
        mentioned = tools(sentence)
        if not FUTURE.search(sentence) and not NEG.search(sentence):
            for tool in sorted(mentioned - known):
                warnings.append(tool + " no aparece en los logros citados. Verifica la afirmación.")
            for tool in sorted(mentioned & known):
                relevant = [s for s in evidence if contains(s, tool)]
                if relevant and all(negated_tool(s, tool) for s in relevant):
                    errors.append("La evidencia excluye el uso de " + tool + ".")
                elif relevant and all(FUTURE.search(s) for s in relevant):
                    warnings.append(tool + " solo figura como objetivo. Comprueba la experiencia real.")
            if (
                re.search(r"\b(I (?:built|implemented|designed)|implementé|desarrollé|diseñé)\b", sentence, re.I)
                and evidence
                and all(
                    re.search(r"\b(assisted|helped|supported|collaborated|contributed|team|apoyé|colaboré|equipo)\b", s, re.I)
                    for s in evidence
                )
            ):
                warnings.append("Distingue tu aportación del trabajo del equipo.")
            for label, pattern in QUALITIES:
                pattern = rf"\b(?:{pattern})\b"
                if re.search(pattern, sentence, re.I) and not any(
                    re.search(pattern, s, re.I) and not NEG.search(s) and not FUTURE.search(s) for s in evidence
                ):
                    errors.append("Falta evidencia de " + label + ". Ajusta el alcance de tu afirmación.")
        for c in measures(sentence):
            count += 1
            candidates = [m for m in source if m.number == c.number]
            if not candidates:
                errors.append("Hay una cifra ausente de los logros citados.")
                continue
            matching = [m for m in candidates if m.metric and m.metric == c.metric]
            same = [m for m in matching or candidates if not mismatch(c, m)]
            if not same:
                closest = max(candidates, key=lambda m: (m.metric == c.metric, m.unit == c.unit))
                errors.append(mismatch(c, closest))
                continue
            if not c.metric or not any(m.metric == c.metric for m in same):
                warnings.append("No se pudo identificar la métrica de una cifra. Contrasta el contexto.")
            related = mentioned & known
            if related and not any(related <= m.tools for m in same):
                warnings.append("Las herramientas y la cifra aparecen en evidencias distintas. Verifica la atribución.")
    return dict(errors=list(dict.fromkeys(errors)), warnings=list(dict.fromkeys(warnings)), measurements=count)


def presentation(position, facts):
    """Check bilingual introductions against referenced evidence, with numbers scoped to the lead."""
    proof = position.get("proof", {})
    subset = {i: facts[i] for i in proof.values() if i in facts}
    lead = (position.get("story") or {}).get("lead")
    result = dict(errors=[], warnings=[], measurements=0)
    seen = set()
    for field in ("summary", "pitch_en", "pitch_es"):
        text = position.get(field)
        if not text or text in seen:
            continue
        seen.add(text)
        source = {lead: facts[lead]} if lead in subset and NUMBER.search(text) else subset
        check = audit(text, source)
        result["measurements"] += check["measurements"]
        for k in ("errors", "warnings"):
            result[k].extend(s for s in check[k] if s not in result[k])
    return result
