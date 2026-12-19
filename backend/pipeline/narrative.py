"""Conservative edits and explainable editorial checks on the final selection."""

import hashlib
import re

from .cv_quality import achievements

ACTION = re.compile(
    r"^(built|wrote|led|developed|designed|implemented|tested|automated|"
    r"reduced|increased|improved|maintained|created|delivered|deployed|"
    r"optimized|integrated|migrated|refactored|debugged|evaluated|measured|"
    r"shipped|scaled|managed|analyzed|architected|configured|trained|used)\b",
    re.I,
)
IMPACT = re.compile(
    r"\b(?:reduced|improved|increased|cut|saved|eliminated|enabled|accelerated|"
    r"prevented|decreased|raised|lowered)\b|\d+(?:\.\d+)?\s*(?:%|ms\b|users\b|requests\b|hours\b|x\b)",
    re.I,
)
DEPTH = re.compile(r"\b(?:using|via|through|with|by|because|without|instead of|to avoid)\b", re.I)
EDIT_RULES = [
    (r"\bin order to\b", "to", "Propósito más directo"),
    (r"\butilized\b", "used", "Verbo más sencillo"),
    (r"\bfor the purpose of\b", "for", "Menos palabras"),
]


def fingerprints(cv):
    return {b.id: hashlib.sha256(b.text.encode()).hexdigest() for b in achievements(cv)}


def polish(cv):
    changes = {}
    for b in achievements(cv):
        old = b.text
        text = old
        edits = []
        for pattern, word, reason in EDIT_RULES:

            def replace(m):
                return word.capitalize() if m[0][0].isupper() else word

            text, n = re.subn(pattern, replace, text, flags=re.I)
            if n:
                edits.append(reason)
        if text.startswith("Successfully ") and ACTION.match(text[13:]):
            text = text[13:14].upper() + text[14:]
            edits.append("Acción al inicio")
        if edits and re.findall(r"\d+", old) == re.findall(r"\d+", text):
            b.text = text
            changes[b.id] = edits
    return changes


def evaluate(cv, report, changes):
    bullets = achievements(cv)
    ids = {b.id for b in bullets}

    def measure(test, weight):
        return round(weight * sum(bool(test(b)) for b in bullets) / max(1, len(bullets)))

    matrix = report["matrix"]
    relevance = round(25 * report["covered"] / len(matrix)) if matrix else None
    scores = {
        "relevance": relevance,
        "impact": measure(lambda b: IMPACT.search(b.text), 25),
        "clarity": measure(lambda b: ACTION.match(b.text), 15),
        "depth": measure(lambda b: DEPTH.search(b.text), 15),
        "wording": measure(lambda b: not re.search(r"\b([a-z]{3,})\s+\1\b|^(?:responsible for|worked on|helped)\b", b.text, re.I), 10),
        "readability": measure(lambda b: len(b.text.split()) <= 38, 10),
    }
    suggestions = []
    for b in bullets:
        if not ACTION.match(b.text):
            suggestions.append(f"{b.id} · Aclara tu responsabilidad con un verbo de acción.")
        if not IMPACT.search(b.text):
            suggestions.append(f"{b.id} · Explica qué cambió con tu trabajo, sin inventar métricas.")
        if not DEPTH.search(b.text):
            suggestions.append(f"{b.id} · Explica el método o la decisión técnica.")
        if len(b.text.split()) > 38:
            suggestions.append(f"{b.id} · Acorta el logro y conserva la acción y el resultado.")
    return {
        "scores": scores,
        "total": sum(scores.values()) if relevance is not None else None,
        "changes": {key: items for key, items in changes.items() if key in ids},
        "suggestions": suggestions,
    }
