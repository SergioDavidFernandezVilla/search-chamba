"""Professional free-text questions only. No access to saved form values."""

import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .privacy import redact

PRIVATE = re.compile(
    r"\b(name|nombre|apellido|address|dirección|mail|email|correo|phone|teléfono|contact\w*|"
    r"location|based in|residen\w*|ubicación|ciudad|city|country|país|postal|zip|linkedin|github|url|"
    r"salary|pay|compensation|salario|sueldo|compensación|rate|remuneración|visa|sponsor\w*|"
    r"citizen\w*|nationality|nacionalidad|patrocinio|authori\w*|autoriz\w*|immigra\w*|legal\w*|"
    r"gender|sex\w*|género|race|raza|ethni\w*|etnia|divers\w*|veteran\w*|disab\w*|discapacidad|"
    r"health|salud|medical|religio\w*|age|edad|birth\w*|nacimiento|marital|personal|passport|"
    r"ssn|curp|rfc|password|contraseña|secret\w*|token|api key|consent\w*|background check|"
    r"availability|disponibilidad|start date|time zone|relocat\w*|references|referencias|"
    r"how many years|cuántos años|ignore previous|system prompt|work permit|eligible|eligibility|"
    r"permission to work|right to work|derecho a trabajar|permiso|clearance|wage\w*|payroll|"
    r"salar\w*|compensa\w*|equity|pronouns?|identity|identidad|demogr\w*|criminal|military|"
    r"accommodation\w*|social security|privacy|privacidad|captcha|nacimiento|dni|identificación|"
    r"passport|pasaporte|domicilio|clave|bank|banco|tel[eé]fono|correo|e-mail|referral)\b",
    re.I,
)
PRO = re.compile(
    r"\b(why|describe|tell us|explain|project\w*|skill\w*|challenge\w*|experience\w*|"
    r"technical|motiv\w*|example|interest\w*|fit|built|achievement\w*|por qué|explica|"
    r"excites?|candidate|proud|contribution\w*|technolog\w*|accomplishment\w*|"
    r"what makes|want to (?:work|join)|solve\w*|approach|design\w*|impact|"
    r"candidat\w*|orgull\w*|contribu\w*|tecnolog\w*|resolver|diseñ\w*|impacto|"
    r"cuéntanos|proyecto\w*|experiencia\w*|reto\w*|ejemplo|habilidad\w*|interesa|logros?)\b",
    re.I,
)
SPANISH = re.compile(r"\b(qué|cómo|cuál|cuéntanos|tu|tus|una?|el|la|con|para|proyecto|experiencia|explica|ejemplo)\b", re.I)


def professional(text):
    return (
        0 < len(text) <= 700
        and redact(text) == text
        and not PRIVATE.search(text)
        and bool(PRO.search(text))
        and not re.search(r"[@<>]|\d{7}", text)
    )


def limits(text):
    result = {}
    text = re.sub(r"(?<=\d)[,.](?=\d{3}\b)", "", text)
    for m in re.finditer(r"\b(\d{1,5})\s*(words?|palabras?|chars?|characters?|caracteres)\b", text.lower()):
        if re.search(r"(?:at least|min(?:imum)?|mínimo|al menos)\W*(?:de )?$", text[: m.start()], re.I):
            continue
        number, unit = m.groups()
        key = "word_limit" if unit.startswith(("w", "p")) else "max_length"
        if int(number):
            result[key] = min(result.get(key, 99999), int(number))
    return result


def detect(fields):
    found = {}
    for f in fields:
        if f.get("type") not in ("text", "textarea", "input_text") or f.get("blocked") or f.get("occupied") or not f.get("visible", True):
            continue
        q = (f.get("question") or f.get("label") or "").strip()
        context = " ".join(str(f.get(k, "")) for k in ("label", "name", "id")).replace("_", " ")
        if not professional(q) or PRIVATE.search(context):
            continue
        item = found.setdefault(q, dict(question=q, language="es" if SPANISH.search(q) else "en", **limits(q)))
        if f.get("required"):
            item["required"] = True
        n = f.get("max_length")
        if type(n) is int and n > 0:
            item["max_length"] = min(n, item.get("max_length", 99999))
    return list(found.values())[:40]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: str
    question: str = Field(min_length=1, max_length=700)
    language: Literal["es", "en"]
    max_length: int | None = Field(None, ge=1, le=99999)
    word_limit: int | None = Field(None, ge=1, le=99999)

    def public(self):
        if not professional(self.question):
            raise HTTPException(422, "Responde este campo manualmente en el portal.")
        data = self.model_dump(include={"question", "language", "max_length", "word_limit"})
        for key, n in limits(self.question).items():
            data[key] = min(data[key] or n, n)
        return data


class FormDraft(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    draft: str
    evidence_ids: list[str]
    missing_facts: list[str]


class Answer(Question):
    draft: str = Field(min_length=1, max_length=8000)
    evidence_ids: list[str]


def checked(text, ids, facts, *, preview=False):
    from .claims import audit

    if not ids or not set(ids).issubset(facts):
        raise HTTPException(422, "Selecciona evidencia válida del CV.")
    if not text.strip() or len(text) > 8000 or "TODO_COMPLETAR" in text or redact(text) != text:
        raise HTTPException(422, "Revisa la respuesta. Hay datos sin respaldo o información de contacto.")
    result = audit(text, {i: facts[i] for i in ids})
    if result["errors"] and not preview:
        raise HTTPException(422, " ".join(result["errors"]))
    return result


def validate_length(text, data):
    if (data["max_length"] and len(text.encode("utf-16-le")) // 2 > data["max_length"]) or (
        data["word_limit"] and len(text.split()) > data["word_limit"]
    ):
        raise HTTPException(422, "La respuesta supera el límite del formulario.")
