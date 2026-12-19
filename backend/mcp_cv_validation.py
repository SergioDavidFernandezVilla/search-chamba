"""Draft schemas, wording validation, and skill resolution for MCP CV generation."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.pipeline import ats4, claims
from backend.pipeline.assessment import technologies
from backend.pipeline.ats_keywords import canonical


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=150)
    wording: str = Field(default="", max_length=520, description="Resumen o traducción fiel. Vacío conserva el logro exacto.")


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["en", "es"]
    headline: str = Field(min_length=5, max_length=95)
    summary: str = Field(min_length=30, max_length=480)
    skills: list[str] = Field(min_length=1, max_length=35)
    bullets: list[Line] = Field(min_length=1, max_length=16)
    projects_first: bool = False
    strategy: Literal["impact", "experience", "keywords", "balanced", "specialist", "product", "systems", "projects"] = "balanced"


def _check_do_not_claim(value, do_not_claim):
    if not do_not_claim:
        return
    low = value.casefold()
    for forbidden in do_not_claim:
        term = (forbidden or "").strip().casefold()
        if len(term) >= 2 and re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", low):
            raise LookupError("El texto propuesto incluye un elemento excluido en do_not_claim.")


def validate_wording(value, facts, *, title=False, summary=False, extra_terms=(), do_not_claim=()):
    if (
        not value.strip()
        or any(not c.isprintable() for c in value)
        or re.search(r"@|https?://|www\.|\[omitido\]|TODO_COMPLETAR", value, re.I)
    ):
        raise LookupError("El texto propuesto contiene marcadores, enlaces o caracteres inválidos.")
    _check_do_not_claim(value, do_not_claim)
    value = ats4.canonical_claim(value)
    facts = {key: ats4.canonical_claim(text) for key, text in facts.items()}
    source = " ".join(facts.values())
    extra_blob = ats4.canonical_claim(" ".join(str(t) for t in extra_terms if t)) if (summary or title) and extra_terms else ""

    def terms(s):
        return set().union(*technologies(s))

    errors = claims.audit(value, facts)["errors"]
    if errors:
        raise LookupError(errors[0])
    allowed_tech = terms(source) | (terms(extra_blob) if extra_blob else set())
    allowed_tools = claims.tools(source) | (claims.tools(extra_blob) if extra_blob else set())
    if terms(value) - allowed_tech or claims.tools(value) - allowed_tools:
        raise LookupError("Hay tecnologías sin respaldo en los logros elegidos. Usa otra redacción.")
    from backend.pipeline.ats3 import verify_sentence

    verify_sentence(
        value, facts, (lambda _: []) if title else technologies, summary=summary, extra_terms=extra_terms if (summary or title) else ()
    )


def _resolve_skills(profile, requested):
    """Match requested skills against profile skills, allowing verified aliases and dual-form A (B)."""
    by_exact = {}
    by_canon = {}
    for group in profile.skills:
        for item in group.items:
            by_exact[item.casefold()] = (group.category, item)
            by_canon.setdefault(canonical(item), (group.category, item))
    resolved = []
    seen_canon = set()
    seen_exact = set()
    for raw in requested:
        label = " ".join((raw or "").split()).strip()
        if not label:
            raise LookupError("Usa habilidades exactas o alias verificados del perfil y sin duplicados.")
        low = label.casefold()
        dual = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", label)
        match = by_exact.get(low) or by_canon.get(canonical(label))
        canon_key = canonical(match[1]) if match else canonical(label)
        if not match and dual:
            left, right = dual.group(1).strip(), dual.group(2).strip()
            c_left, c_right = canonical(left), canonical(right)
            if c_left == c_right:
                match = by_exact.get(left.casefold()) or by_exact.get(right.casefold()) or by_canon.get(c_left)
                canon_key = c_left
        if not match or low in seen_exact or canon_key in seen_canon:
            raise LookupError("Usa habilidades exactas o alias verificados del perfil y sin duplicados.")
        seen_exact.add(low)
        seen_canon.add(canon_key)
        resolved.append((match[0], label))
    groups = {g.category: g for g in profile.skills}
    return [
        groups[cat].model_copy(update={"items": [lbl for c, lbl in resolved if c == cat]}) for cat in dict.fromkeys(c for c, _ in resolved)
    ]
