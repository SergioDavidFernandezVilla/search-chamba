"""Explicit model input contracts. Never serialize an entire profile."""
import re

KEYS = {"languages", "availability", "why_us", "professional_summary", "complex_project",
        "distributed_systems", "backend", "ai_systems"}

CATEGORIES = {
    "FormDraft": ["Empresa, puesto y descripción", "Pregunta aprobada, idioma y límites",
                  "Logros verificados del CV y restricciones profesionales"],
    "Score": ["Puesto, ubicación y descripción", "Especialidades, habilidades e idiomas",
              "Roles, fechas, tecnologías y logros verificados", "Restricciones profesionales"],
    "Plan": ["Puesto, ubicación y descripción", "Habilidades, roles y logros verificados",
             "Preguntas de la candidatura y restricciones profesionales"],
    "Mappings": ["Referencia, etiqueta y tipo de pregunta", "Claves de respuesta disponibles, sin valores"],
}


def redact(value):
    if isinstance(value, dict):
        return {k:redact(v) for k,v in value.items()}
    if isinstance(value, (tuple,list)):
        return [redact(v) for v in value]
    if not isinstance(value,str):
        return value
    return re.sub(r"(?i)https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+\.[\w-]+|(?<!\w)\+?\d[\d ().-]{8,}\d(?!\w)",
                  "[omitido]", value)


def outbound(operation, job, profile, questions=None):
    if operation not in CATEGORIES:
        raise ValueError("Operación sin contrato de privacidad")
    if operation == "FormDraft":
        from .cv_quality import achievements
        question, selected = questions
        facts = {b.id:b.text for b in achievements(profile) if b.id in selected}
        return redact({"job":{k:job.get(k,"") for k in ("title","company","description")},
                       "question":question.public(),"evidence":facts,
                       "do_not_claim":profile.do_not_claim})
    if operation == "Mappings":
        labels = [{k:q[k] for k in ("ref","label","type")} for q in questions["questions"]]
        return redact({"questions":labels, "available_keys":sorted(KEYS.intersection(questions["available_keys"]))})

    facts = {"skills":[dict(category=g.category,items=g.items) for g in profile.skills],
             "do_not_claim":profile.do_not_claim}
    if operation == "Score":
        facts["tracks"] = {k:getattr(profile.tracks,k) for k in ("backend_fullstack","ai_systems","graphics_gpu")}
        facts["languages"] = profile.languages
    for kind in ("experiences","projects"):
        facts[kind] = []
        for block in getattr(profile,kind):
            bullets = [dict(id=b.id,text=b.text) for b in block.bullets if b.verified]
            if not bullets:
                continue
            item = dict(id=block.id,bullets=bullets)
            if kind=="experiences":
                item["role"] = block.role
                if operation=="Score":
                    item["dates"] = block.dates
            else:
                item["stack"] = block.stack
            facts[kind].append(item)
    payload = {"profile":facts,"job":{k:job.get(k,"") for k in ("title","location","description")}}
    if operation=="Plan":
        if not isinstance(questions,list) or not all(isinstance(q,str) for q in questions):
            raise ValueError("Preguntas inválidas")
        payload["questions"] = questions
    return redact(payload)

