"""Evidence for demonstrable abilities, independent of employer, title and job ID."""

import re

from .ats3 import positive
from .semantics import normalize


def capability(quote, facts, education):
    """Require all evidence facets. Each tuple of patterns must hold in the same achievement."""
    q = normalize(quote).strip(" .")
    if re.search(r"\d+\s*\+?\s*(?:years?|anos?)|certifi|senior|production|enterprise|liderazgo|leadership", q):
        return None

    def prove(reason, *facets):
        ids = []
        for facet in facets:
            key = next((k for k, v in facts.items() if all(re.search(rx, positive(v)) for rx in facet)), None)
            if key is None:
                return None
            ids.append(key)
        return "equivalent", list(dict.fromkeys(ids)), reason

    if re.fullmatch(
        r"(?:a )?(?:technical |academic )?background in (?:mathematics|physics|engineering|computer science)(?:(?:, | or )\w+(?: science)?)*,? or (?:a )?related technical field",
        q,
    ):
        from .profile_evidence import degree

        return degree("bachelor in computer science or related field", education)
    if re.fullmatch(r"(?:strong |excellent )?(?:analytical,? |logical reasoning |critical thinking |and )*problem.solving skills", q):
        return prove(
            "Comparó errores contra una línea base en una prueba cuantificada.",
            (r"\bbaseline\b", r"\b(?:errors?|failures?)\b", r"\d", r"test|verified|measured|benchmark"),
        )
    if re.fullmatch(
        r"(?:strong )?mathematical and technical background(?:,? (?:with (?:the )?ability to )?(?:understand and )?test complex computational (?:functionality|systems))?",
        q,
    ):
        return prove(
            "Implementó métodos numéricos y verificó la precisión de un sistema computacional con pruebas.",
            (r"automatic differentiation|fourier|numerical integration", r"engine|algorithm|implement|inference"),
            (r"psnr|numerical error|relative error", r"\d", r"ctest|test suite|reference solution"),
        )
    if re.fullmatch(
        r"(?:experience (?:in|with) )?software development (?:life ?)?cycles? and (?:software )?testing (?:methods|methodologies)", q
    ):
        return prove(
            "Integración continua y pruebas de integración documentadas en un mismo logro.",
            (r"\bci\b|continuous integration", r"integration tests?", r"playwright|e2e|end.to.end|unit tests?"),
        )
    return None


def partial_evidence(rows, original, visible, cv):
    """Only transfer evidence grounded in both the original and displayed achievement."""
    from .transfer import analogies

    source = {t["index"]: t for t in analogies(rows, original)}
    matches = {}
    for t in analogies(rows, visible):
        i = t["index"]
        prior = source.get(i)
        if not prior or prior["competency"] != t["competency"]:
            continue
        keys = [key for key in t["evidence_ids"] if key in prior["evidence_ids"]]
        if keys:
            matches[i] = dict(topic=t["competency"], evidence_ids=keys, limit=t["limit"])
    roles = [
        (normalize(job.role), b.id)
        for job in getattr(cv, "experiences", [])
        for b in job.bullets
        if b.id in visible and b.id in original and b.verified
    ]
    for i, row in enumerate(rows):
        if not row["quote_verified"] or row["status"] != "unknown" or row["kind"] == "contract":
            continue
        q = positive(row["quote"])
        if "independently" in q and re.search(r"collaborat|team", q):
            ids = [key for title, key in roles if re.search(r"\b(?:independent|freelance)\b", title)]
            if ids:
                matches[i] = dict(
                    topic="Trabajo independiente",
                    evidence_ids=ids[:1],
                    limit="El puesto acredita autonomía. Falta un ejemplo de comunicación y trabajo en equipo.",
                )
        if re.search(r"early.stage|startup", q) and re.search(r"metrics|iteration|feedback", q):
            ids = [
                key
                for title, key in roles
                if re.search(r"\b(?:founder|cofounder)\b", title)
                and all(re.search(r"\d+(?:\.\d+)? *(?:ms|%|seconds?)", positive(value)) for value in (visible[key], original[key]))
            ]
            if ids:
                matches[i] = dict(
                    topic="Producto en etapa inicial",
                    evidence_ids=ids[:1],
                    limit="El rol fundador y las métricas técnicas no prueban iteración con usuarios ni sus resultados.",
                )
        languages = getattr(cv, "languages", {})
        has_english = any(normalize(k) in ("en", "english", "ingles") and v for k, v in languages.items())
        skills = {normalize(item) for group in getattr(cv, "skills", []) for item in group.items}
        if re.search(r"\benglish\b", q) and "communication" in q and has_english:
            matches[i] = dict(
                topic="Inglés",
                evidence_ids=["languages"],
                limit="El nivel declarado no acredita comunicación escrita y oral con otros equipos.",
            )
        if "linux" in q and "operating systems" in q and "linux" in skills:
            matches[i] = dict(
                topic="Linux",
                evidence_ids=["skills"],
                limit="Linux figura en habilidades. Faltan ejemplos de distribuciones y otros sistemas.",
            )
    return matches
