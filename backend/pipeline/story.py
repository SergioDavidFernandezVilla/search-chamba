"""Bilingual, closed-vocabulary CV narrative grounded in the current PDF selection."""

import re
from typing import Literal

from .narrative import ACTION, DEPTH, IMPACT

Mode = Literal["auto", "impact", "technical"]

# Match complete phrases rather than inventing verbs, metrics or roles.
TOPICS = {
    "backend_fullstack": [
        (r"\b(latency|response time|throughput)\b", "service performance", "rendimiento de servicios"),
        (r"\b(SQL|PostgreSQL|databases?|queries|transactions?)\b", "database systems", "bases de datos"),
        (r"\b(React|Next\.js|interfaces?|frontend)\b", "web interfaces", "interfaces web"),
        (r"\b(APIs?|FastAPI|REST|GraphQL)\b", "API development", "desarrollo de APIs"),
    ],
    "ai_systems": [
        (r"\b(RAG|embeddings|retrieval|vector search)\b", "information retrieval", "recuperación de información"),
        (r"\b(model evaluation|precision|recall|F1)\b", "model evaluation", "evaluación de modelos"),
        (r"\b(inference|ONNX)\b", "model inference", "inferencia de modelos"),
        (r"\b(PyTorch|TensorFlow|transformers|LLM)\b", "machine learning", "aprendizaje automático"),
    ],
    "graphics_gpu": [
        (r"\b(CUDA|SIMD|compute shaders?)\b", "parallel computing", "cómputo paralelo"),
        (r"\b(frame time|FPS|profiling)\b", "graphics performance", "rendimiento gráfico"),
        (r"\b(shaders?|GLSL|HLSL)\b", "shader development", "desarrollo de shaders"),
        (r"\b(rendering|Vulkan|OpenGL|WebGL|WebGPU|ray tracing)\b", "rendering", "renderizado"),
    ],
}
CAUTION = re.compile(
    r"\b(no|not|never|without|instead of|unlike|avoided|removed|replaced|"
    r"planned|proposed|considered|would|could|might|failed|studying|replacement|"
    r"migrated from|as opposed to|versus|vs|except|excluding)\b",
    re.I,
)
RESULT = re.compile(r"\b(reduced|increased|improved|accelerated|saved|decreased|cut|eliminated|lowered)\b", re.I)
VERBS = {
    "tested": "Probé",
    "evaluated": "Evalué",
    "integrated": "Integré",
    "used": "Usé",
    "configured": "Configuré",
    "deployed": "Desplegué",
    "optimized": "Optimicé",
}
OBJECTS = {
    "api latency": "la latencia de la API",
    "response time": "el tiempo de respuesta",
    "memory usage": "el uso de memoria",
    "frame time": "el tiempo por cuadro",
    "inference latency": "la latencia de inferencia",
    "query latency": "la latencia de las consultas",
    "throughput": "el rendimiento",
    "test coverage": "la cobertura de pruebas",
    "model accuracy": "la precisión del modelo",
    "rest apis": "APIs REST",
    "data pipelines": "flujos de datos",
    "compute shaders": "shaders de cómputo",
    "vector search": "búsqueda vectorial",
    "web interfaces": "interfaces web",
}
WORK = {
    "reduced": "reduje",
    "improved": "mejoré",
    "increased": "aumenté",
    "built": "desarrollé",
    "implemented": "implementé",
    "optimized": "optimicé",
    "tested": "probé",
    "evaluated": "evalué",
}


def contribution(text, tools):
    """Reorder only a complete, unqualified action-object-method sentence."""
    for tool in tools:
        m = re.fullmatch(r"(\w+) ([A-Za-z ]+?)(?: by (\d+(?:\.\d+)?%))? (?:using|with) " + re.escape(tool) + r"\.?", text, re.I)
        if not m:
            continue
        verb, obj, number = m.groups()
        verb = verb.lower()
        if verb not in WORK or obj.lower() not in OBJECTS:
            continue
        amount = " by " + number if number else ""
        cantidad = " en un " + number if number else ""
        return (f"With {tool}, I {verb} {obj}{amount}. ", f"Con {tool}, {WORK[verb]} {OBJECTS[obj.lower()]}{cantidad}. ")


def supported(text, term, contains):
    return bool(ACTION.match(text) and not CAUTION.search(text) and contains(text, term))


def links(requirements, bullet):
    return [
        r
        for r in requirements
        if r["kind"] != "contract" and r.get("status", "met") in ("met", "equivalent") and bullet.id in r.get("evidence_ids", [])
    ]


def rank(b, requirements, terms, contains, mode):
    reqs = links(requirements, b)
    critical = any(r["kind"] == "mandatory" for r in reqs)
    weight = sum(3 if r["kind"] == "mandatory" else 2 if r["kind"] == "preferred" else 1 for r in reqs)
    text = b.text
    skills = [t for t in terms if supported(text, t, contains)]
    direct = sum(any(contains(r.get("name", ""), t) for r in reqs) for t in skills)
    impact = int(bool(RESULT.search(text))) + int(bool(IMPACT.search(text) and re.search(r"\d", text)))
    depth = int(bool(DEPTH.search(text))) + int(len(skills) > 1)
    emphasis = impact if mode == "impact" else depth if mode == "technical" else impact + depth
    return (not critical, not bool(reqs), not bool(skills), -emphasis, -weight, -direct, -len(skills))


def compose(spec, track, mode, proof, bullets, requirements):
    en, es = spec["en"], spec["es"]
    headline = spec["headline"]
    info = dict(version=21, mode=mode, lead=None, requirements=[], signals=[], topic=None)
    if not proof:
        return headline, en, es, info
    term, lead = next(iter(proof.items()))
    b = next(b for b in bullets if b.id == lead)
    reqs = links(requirements, b)
    info.update(lead=lead, requirements=[r["name"] for r in reqs if r.get("name")])
    if ACTION.match(b.text):
        info["signals"].append("Acción propia")
    if DEPTH.search(b.text):
        info["signals"].append("Método técnico")
    if RESULT.search(b.text):
        info["signals"].append("Resultado")
    topics = [(pattern, a, c) for pattern, a, c in TOPICS[track] if re.search(pattern, b.text, re.I)]
    topics.sort(key=lambda t: not any(re.search(t[0], r.get("name", ""), re.I) for r in reqs))
    if topics:
        _, topic, spanish = topics[0]
        info["topic"] = spanish
        if reqs:
            headline += " | " + term
        if mode == "impact" and RESULT.search(b.text):
            en = f"My focus is measurable improvements in {topic}."
            es = f"Mi enfoque es lograr mejoras medibles en {spanish}."
        elif mode == "technical" or DEPTH.search(b.text):
            en = f"I focus on implementation and testing in {topic}."
            es = f"Me enfoco en la implementación y las pruebas en {spanish}."
        else:
            en = f"My focus is {topic}."
            es = f"Me enfoco en {spanish}."
    # Attribute a specific action only to a direct object, never to a nearby tool.
    verb = b.text.split()[0].lower()
    pair = contribution(b.text, [k for k, v in proof.items() if v == lead])
    if pair:
        en, es = pair[0] + en, pair[1] + es
        info["signals"].append("Contribución contextualizada")
    elif verb in VERBS and re.match(r"^\w+\s+" + re.escape(term) + r"(?:[.]?$|\s+(?:under|in|on|for|with|to)\b)", b.text, re.I):
        en = f"I {verb} {term}. " + en
        es = f"{VERBS[verb]} {term}. " + es
    else:
        tools = list(proof)[:2]
        en = "I worked with " + " and ".join(tools) + ". " + en
        es = "Trabajé con " + " y ".join(tools) + ". " + es
    return headline, en, es, info
