"""Explicit model input contracts. Never serialize an entire profile."""

import re

KEYS = {"languages", "availability", "why_us", "professional_summary", "complex_project", "distributed_systems", "backend", "ai_systems"}

CATEGORIES = {
    "FormDraft": [
        "Empresa, puesto y descripción",
        "Pregunta aprobada, idioma y límites",
        "Logros verificados del CV y restricciones profesionales",
    ],
    "Score": [
        "Puesto, ubicación y descripción",
        "País, zona horaria, puestos y tecnologías preferidos, especialidades, habilidades e idiomas",
        "Roles, fechas, tecnologías y logros verificados",
        "Restricciones profesionales",
    ],
    "Plan": [
        "Puesto, ubicación y descripción",
        "Habilidades, roles y logros verificados",
        "Preguntas de la candidatura y restricciones profesionales",
    ],
    "Mappings": ["Referencia, etiqueta y tipo de pregunta", "Claves de respuesta disponibles, sin valores"],
}


def sensitive_names(profile):
    personal = getattr(profile, "personal", {})
    names = set()
    if isinstance(personal, dict):
        names.update(personal.get(k, "") for k in ("name", "full_name", "first_name", "last_name"))
    names.update(getattr(e, "company", "") for e in getattr(profile, "experiences", []))
    names.update(p.name for p in getattr(profile, "projects", []) if getattr(p, "confidential", False))
    terms = [re.escape(v.strip()) for v in names if v and v.strip()]
    return re.compile(r"(?<!\w)(?:" + "|".join(sorted(terms, key=len, reverse=True)) + r")(?!\w)", re.I) if terms else None


_TECH_TERMS = frozenset({"asp.net", "draw.io", "fly.io", "socket.io"})


def _redact_match(match):
    token = match.group(0)
    return token if token.casefold() in _TECH_TERMS else "[omitido]"


def redact(value, names=None):
    if isinstance(value, dict):
        return {k: redact(v, names) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [redact(v, names) for v in value]
    if not isinstance(value, str):
        return value
    value = re.sub(
        r"(?i)https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+\.[\w-]+|(?<!\w)\+?\d[\d ().-]{8,}\d(?!\w)"
        r"|\b(?:[\w-]+\.)+(?:com|org|net|io|dev|me|mx|app|ai|co|tech)\b(?:/\S*)?",
        _redact_match,
        value,
    )
    return names.sub("[omitido]", value) if names else value


def assistant_context(job, profile):
    """Local chamba_eval only. Keep the provider payload unchanged."""
    payload = outbound("Score", job, profile)
    facts = payload["profile"]
    names = sensitive_names(profile)
    facts.update(redact(dict(summary=profile.summary, education=profile.education), names))
    for kind in ("experiences", "projects"):
        existing = {item["id"]: item for item in facts[kind]}
        for block in getattr(profile, kind):
            if getattr(block, "confidential", False):
                continue
            item = existing.get(block.id)
            if item is None:
                item = dict(id=block.id, bullets=[])
                facts[kind].append(item)
            if kind == "experiences":
                item.update(redact(dict(role=block.role, dates=block.dates, location=block.location), names))
            else:
                item.update(redact(dict(name=block.name, stack=block.stack), names))
            # Expose optional verified translations/variants only when populated so existing fingerprints remain stable.
            extras = {
                b.id: {k: v for k, v in (("es", getattr(b, "es", None)), ("variants", getattr(b, "variants", None) or None)) if v}
                for b in block.bullets
                if b.verified
            }
            for entry in item["bullets"]:
                if extras.get(entry["id"]):
                    entry.update(redact(extras[entry["id"]], names))
    return payload


def outbound(operation, job, profile, questions=None):
    if operation not in CATEGORIES:
        raise ValueError("Operación sin contrato de privacidad")
    if operation == "FormDraft":
        question, selected = questions
        facts = {
            b.id: b.text
            for block in [*profile.experiences, *profile.projects]
            if not getattr(block, "confidential", False)
            for b in block.bullets
            if b.verified and b.id in selected
        }
        return redact(
            {
                "job": {k: job.get(k, "") for k in ("title", "company", "description")},
                "question": question.public(),
                "evidence": facts,
                "do_not_claim": profile.do_not_claim,
            },
            sensitive_names(profile),
        )
    if operation == "Mappings":
        labels = [{k: q[k] for k in ("ref", "label", "type")} for q in questions["questions"]]
        return {
            "questions": redact(labels, sensitive_names(profile)),
            "available_keys": sorted(KEYS.intersection(questions["available_keys"])),
        }

    facts = {"skills": [dict(category=g.category, items=g.items) for g in profile.skills], "do_not_claim": profile.do_not_claim}
    if operation == "Score":
        from backend.preferences import candidate

        if hasattr(profile, "preferences"):
            facts["preferences"] = candidate(profile)
        facts["tracks"] = {k: getattr(profile.tracks, k) for k in ("backend_fullstack", "ai_systems", "graphics_gpu")}
        facts["languages"] = profile.languages
    for kind in ("experiences", "projects"):
        facts[kind] = []
        for block in getattr(profile, kind):
            if getattr(block, "confidential", False):
                continue
            bullets = [dict(id=b.id, text=b.text) for b in block.bullets if b.verified]
            if not bullets:
                continue
            item = dict(id=block.id, bullets=bullets)
            if kind == "experiences":
                item["role"] = block.role
                if operation == "Score":
                    item["dates"] = block.dates
            else:
                item["stack"] = block.stack
            facts[kind].append(item)
    payload = {"profile": facts, "job": {k: job.get(k, "") for k in ("title", "location", "description")}}
    if operation == "Plan":
        if not isinstance(questions, list) or not all(isinstance(q, str) for q in questions):
            raise ValueError("Preguntas inválidas")
        payload["questions"] = questions
    return redact(payload, sensitive_names(profile))
