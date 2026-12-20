"""Local coaching. Evidence and document quality are independent of hiring probability."""

import re
from collections import Counter

from . import ats6, taxonomy
from .assessment import technologies
from .ats3 import positive
from .ats_inventory import NOISE, WORD, fact_index
from .ats_keywords import ALIASES, GROUP, PHRASE, canonical, clauses, contextual, normalized, scan, segment_blocks, versionless
from .ghost_filter import clean
from .transfer import PAIRS

VERSION = "6.0"
DISPLAY = taxonomy.display_names()
# Unambiguous spelling aliases safe for case-insensitive canonical comparison.
AMBIGUOUS_SHORT = frozenset({"go", "js", "ts", "ai", "ml", "dl", "qa", "node", "k8", "css", "html"})
SPELLINGS = {
    variant: DISPLAY.get(target, target)
    for variant, target in ALIASES.items()
    if variant not in AMBIGUOUS_SHORT
    and (
        len(variant) >= 4
        or variant in ("k8s", "mcp", "rag", "llm", "iac", "tdd", "bdd", "e2e", "oop", "nlp", "orm")
        or "." in variant
        or "/" in variant
    )
}
SPELLING_RX = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(SPELLINGS, key=len, reverse=True))) + r")(?!\w)",
    re.I,
)
NOVEL_PHRASES = [(phrase, re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", re.I)) for phrase in taxonomy.novel_phrases()]
COMPOUND_RX = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(taxonomy.compound_slashes(), key=len, reverse=True))) + r")(?!\w)", re.I
)
TITLE_STOP = frozenset(
    {
        "senior",
        "sr",
        "junior",
        "jr",
        "mid",
        "middle",
        "staff",
        "principal",
        "lead",
        "manager",
        "director",
        "head",
        "chief",
        "intern",
        "internship",
        "trainee",
        "entry",
        "level",
        "associate",
        "i",
        "ii",
        "iii",
        "iv",
        "v",
        "remote",
        "remoto",
        "hybrid",
        "hibrido",
        "onsite",
        "mexico",
        "latam",
        "usa",
        "us",
        "uk",
        "eu",
        "global",
        "americas",
        "worldwide",
        "en",
        "de",
        "del",
        "la",
        "el",
        "the",
        "and",
        "or",
        "for",
        "of",
        "with",
        "in",
        "at",
        "to",
        "a",
        "an",
        "m",
        "f",
        "x",
    }
)


def canonical_claim(value):
    """Only compare equivalent spellings. Never rewrite the stored source."""
    value = re.sub(r"\bAPI REST\b", "REST API", value, flags=re.I)
    return SPELLING_RX.sub(lambda m: SPELLINGS[m.group().casefold()], value)


MEASURE = re.compile(
    r"\d[\d,.]*\s*(?:%|×|x\b|ms\b|fps\b|s\b|db\b|assets?|\b(?:unit and integration |duplicate |server |residual |SQL |FastAPI |CTest )?(?:tests?|errors?|endpoints?|webhooks?|requests?|users?|suites?|hours?|seconds?|records?|tables?|clients?|services?|files?|casos|pruebas|schemas?|outcomes?|solicitudes?|usuarios?|horas?|segundos?|registros?|clientes?|tablas?|fuentes?|archivos?|servicios?|m[oó]dulos?))",
    re.I,
)
WEAK = re.compile(
    r"^(?:helped|worked on|responsible for|assisted|participated|contributed to|involved in|"
    r"responsable de|ayud[eé]|particip[eé]|colabor[eé] en|apoy[eé] en)\b",
    re.I,
)


def inventory(profile, job):
    """Index observable signals. Related topics do not grant permission to claim a skill."""
    demand = normalized(clean(job.get("description")))
    result = {}
    for key, text in fact_index(profile).items():
        src = positive(text)
        result[key] = dict(
            technologies=sorted(set().union(*technologies(src))),
            related=[dict(topic=topic, limit=limit) for topic, need, proof, limit in PAIRS if need.search(demand) and proof.search(src)],
            measured=bool(MEASURE.search(text)),
        )
    return result


def novel(job, requirements):
    cited_raw = " ".join(r.get("quote") or "" for r in requirements)
    cited = normalized(cited_raw)
    cited_canon = {canonical(w) for w in re.findall(r"[a-z0-9+#.-]{2,}", cited)}
    candidates = {}
    for line, section in segment_blocks(job.get("description") or ""):
        if section == "background":
            continue
        for clause, kind in clauses(line, "review"):
            if kind == "excluded":
                continue
            # Mask compound slash terms such as CI/CD so "CD" is not extracted alone.
            masked = COMPOUND_RX.sub(" ", clause)
            for m in WORD.finditer(masked):
                word = m.group()
                low = word.casefold()
                if low in NOISE or low in cited or canonical(low) in cited_canon or GROUP.fullmatch(word) or PHRASE.fullmatch(word):
                    continue
                candidates[low] = word
            low_clause = normalized(clause)
            for phrase, rx in NOVEL_PHRASES:
                if phrase not in cited and canonical(phrase) not in cited_canon and rx.search(low_clause):
                    candidates.setdefault(phrase, phrase)
    return sorted(candidates.values(), key=str.casefold)[:20]


def title_match(job, draft):
    raw_title = normalized(clean(job.get("title") or ""))
    tokens = [canonical(t) for t in re.findall(r"[a-z0-9+#.-]{2,}", raw_title) if t not in TITLE_STOP and not t.isdigit()]
    tokens = list(dict.fromkeys(tokens))
    if not tokens:
        return dict(percent=None, matched=[], missing=[])
    headline = normalized(getattr(draft, "headline", "") or "")
    summary = normalized(getattr(draft, "summary", "") or "")
    matched, missing = [], []
    for tok in tokens:
        rx = re.compile(r"(?<!\w)" + re.escape(tok) + r"(?!\w)")
        if rx.search(headline) or canonical(tok) in {canonical(w) for w in re.findall(r"[a-z0-9+#.-]{2,}", headline)}:
            matched.append(tok)
        elif rx.search(summary):
            matched.append(tok)
        else:
            missing.append(tok)
    return dict(percent=round(100 * len(matched) / len(tokens)), matched=matched, missing=missing)


def literal(value, term):
    return bool(re.search(r"(?<!\w)" + re.escape(term) + (r"(?![\w+#])" if term == "c" else r"(?!\w)"), versionless(contextual(value))))


def sections(draft, visible):
    return dict(
        headline=draft.headline,
        summary=draft.summary,
        skills=" ".join(draft.skills),
        first_three=" ".join(list(visible.values())[:3]),
        achievements=" ".join(visible.values()),
    )


TEST_COUNT = re.compile(r"\b(\d{1,6}) unit(?: and |/)integration tests\b", re.I)


def test_suite_phrase(value):
    """Describe an existing collection, without asserting design, ownership or regression coverage."""
    return TEST_COUNT.sub(r"a test suite of \g<0>", value, count=1) if "test suite" not in value.lower() else value


def analyze(report, draft, visible, facts, job, requirements, *, fill_ratio=None):
    ats = report["ats"]
    kw = ats["keywords"]
    fields = sections(draft, visible)
    supported = " ".join(re.sub(r"\bctest suites\b", "ctest test suites", test_suite_phrase(positive(value))) for value in facts.values())
    supported = contextual(supported)
    source_terms = set().union(*technologies(supported))
    core = [row for row in kw["terms"] if row["kind"] == "mandatory"]
    preferred = [row for row in kw["terms"] if row["kind"] == "preferred"]
    for row in core:
        terms = row["term"].split(" / ")
        row["locations"] = [name for name, text in fields.items() if any(literal(text, t) for t in terms)]
        row["backed"] = any(
            literal(supported, t) or ALIASES.get(t, t) in source_terms or (t == "test suites" and literal(supported, "test suite"))
            for t in terms
        )
    backed = [r for r in core if r["backed"]]
    kw["supported_total"] = len(backed)
    kw["supported_found"] = sum(bool(r["locations"]) for r in backed)
    kw["supported_concepts"] = sum(bool(r["locations"] or r["equivalent"]) for r in backed)
    kw["skills_only"] = [r["term"] for r in core if r["locations"] == ["skills"]]
    kw["novel"] = novel(job, requirements)
    ats["placement"] = ats6.placement(core, visible, set(report.get("project_bullets", [])), draft, literal)
    ats["semantic_review"] = ats6.discovery(job, requirements, facts)
    ats["preferred_total"] = len(preferred)
    ats["preferred_found"] = sum(bool(r["hit"] or r["equivalent"]) for r in preferred)
    ats["title_match"] = title_match(job, draft)
    ats["stuffing"] = kw.get("stuffing", [])
    if fill_ratio is not None:
        ats["fill_ratio"] = fill_ratio
    starts = Counter(normalized(v).split()[0] for v in visible.values() if v.strip())
    measured = [key for key, value in visible.items() if MEASURE.search(value)]
    weak = [key for key, value in visible.items() if WEAK.search(value)]
    repeated = [word for word, count in starts.items() if count >= 3]
    top = set(list(visible)[:3])
    ats["top_evidence"] = sum(
        bool(set(r["evidence_ids"]) & top) for r in report["requirements"] if r["kind"] == "mandatory" and r["state"] == "included"
    )
    ats["writing"] = dict(
        measured=measured,
        weak=weak,
        repeated=repeated,
        early_metrics=sum(k in top for k in measured),
        long=[k for k, v in visible.items() if len(v.split()) > 35],
    )
    ats["document_pass"] = ats["order"] and ats["readability"] == 100
    ats["document_pass"] &= ats.get("docx_pages") in (None, 1) and ats.get("docx_engine") != "failed"
    ats["supported_target"] = (
        bool(backed)
        and not kw["low_confidence"]
        and (kw["supported_found"] * 100 >= 90 * len(backed) and kw["supported_concepts"] * 100 >= 95 * len(backed))
    )
    ats["keyword_target"] = not kw["low_confidence"] and kw["percent"] >= 90 and kw["conceptual_percent"] >= 95
    kw["unsupported"] = [r["term"] for r in core if not r["backed"]]
    ats["next_step"] = (
        "Reduce el documento Word a una página."
        if ats.get("docx_pages", 1) not in (1, None)
        else "No se pudo convertir el DOCX con LibreOffice."
        if ats.get("docx_engine") == "failed"
        else "Revisa el orden y los campos extraídos."
        if not ats["document_pass"]
        else "Recupera los logros omitidos."
        if ats["omitted"]
        else "Reduce la repetición excesiva de términos en el texto."
        if ats.get("stuffing")
        else "Clasifica los términos pendientes de la descripción."
        if kw["review"]
        else "Revisa el anuncio y sus requisitos antes de interpretar la cobertura."
        if kw["low_confidence"]
        else "Revisa equivalencias con respaldo."
        if kw["reformulate"]
        else "Comprueba las brechas con ejemplos verificables."
    )
    report["semantic_version"] = VERSION


def rank(report):
    a = report["ats"]
    kw = a["keywords"]
    tm = (a.get("title_match") or {}).get("percent")
    return (
        a["document_pass"],
        report["earned"],
        (report["diagnosis"].get("fit") or {}).get("score") or 0,
        -len(a.get("stuffing", [])),
        kw["supported_found"],
        report["diagnosis"]["quality"],
        (a.get("placement") or {}).get("score") or 0,
        tm if tm is not None else -1,
        -len(kw.get("skills_only") or ()),
        a.get("preferred_found", 0),
        a["top_evidence"],
        a["writing"]["early_metrics"],
        kw["found"],
        -len(a["edits"]),
    )


SENTENCE_LEAD = re.compile(
    r"^(?:Built|Designed|Verified|Developed|Delivered|Tested|Implemented|Audited|Measured|Configured|"
    r"Constru[ií]|Diseñ[eé]|Verifiqu[eé]|Desarroll[eé]|Entregu[eé]|Prob[eé]|Implement[eé]|Audit[eé]|Med[ií]|Configur[eé]) "
    r"(?:a |an |un |una |el |la |[A-ZÁÉÍÓÚÑ0-9])"
)


def optimize_lines(draft, profile, job, requirements):
    """Return a candidate, never mutate the approved draft. Only literal aliases and whole sentences."""
    facts = fact_index(profile)
    terms = scan(job, requirements, "")["terms"]
    targets = [t for row in terms if row["kind"] == "mandatory" for t in row["term"].split(" / ")]
    preferred_targets = [t for row in terms if row["kind"] == "preferred" for t in row["term"].split(" / ")]
    names = DISPLAY
    lines = []
    role = normalized(job.get("title", ""))
    focus = (
        r"test|verif|validat|errors?|baseline|pruebas?"
        if re.search(r"\bqa\b|quality assurance|test engineer", role)
        else r"client|customer|user.facing|payment|feedback|page load|cliente|pago"
        if "product" in role or draft.strategy == "product"
        else r"latency|concurren|transaction|throughput|queries|latencia|transacci"
        if "backend" in role or draft.strategy == "systems"
        else r"editor|interface|page load|ui/ux|interfaz"
        if "frontend" in role
        else None
    )
    for line in draft.bullets:
        text = line.wording or facts[line.id]
        if draft.language == "en" and "test suites" in targets and literal(positive(facts[line.id]), "ctest suites"):
            text = re.sub(r"\bCTest suites\b", "test suites with CTest", text)
        src_pos = positive(facts[line.id])
        if draft.language == "en" and {"test suite", "test suites"}.intersection(targets):
            count = TEST_COUNT.search(text)
            if count and count[1] in TEST_COUNT.findall(src_pos) and re.search(r"\b(?:with|using) $", text[: count.start()]):
                text = test_suite_phrase(text)
        for term in targets:
            if term not in names:
                continue
            term_canon = ALIASES.get(term, term)
            if not any(literal(src_pos, k) for k in names if ALIASES.get(k, k) == term_canon):
                continue
            for alias, label in names.items():
                if (
                    term != alias
                    and ALIASES.get(alias, alias) == term_canon
                    and (literal(src_pos, alias) or literal(positive(text), alias))
                ):
                    flags = 0 if alias in AMBIGUOUS_SHORT else re.I
                    text = re.sub(r"(?<!\w)" + re.escape(label) + r"(?!\w)", names[term], text, flags=flags)
        # Move independently phrased results forward, never detach a condition or pronoun.
        parts = re.split(r"(?<=[.!?])\s+", text)
        if len(parts) > 1 and all(SENTENCE_LEAD.match(p) for p in parts):
            parts.sort(
                key=lambda s: (
                    bool(focus and re.search(focus, positive(s))),
                    sum(literal(s, t) for t in targets),
                    bool(MEASURE.search(s)),
                ),
                reverse=True,
            )
            text = " ".join(parts)
        lines.append(line.model_copy(update={"wording": text}) if text != (line.wording or facts[line.id]) else line)
    related = inventory(profile, job)

    def priority(line):
        direct = sum(
            4 if r["kind"] == "mandatory" else 2 if r["kind"] == "preferred" else 1
            for r in requirements
            if r["status"] in ("met", "equivalent") and line.id in r["evidence_ids"]
        )
        value = line.wording or facts[line.id]
        relevant = bool(focus and re.search(focus, positive(value)) and re.search(focus, positive(facts[line.id])))
        return direct, relevant, sum(literal(value, t) for t in targets), len(related[line.id]["related"]), bool(MEASURE.search(value))

    target_canon = {canonical(t) for t in targets}
    pref_canon = {canonical(t) for t in preferred_targets}

    def skill_key(item):
        idx, skill = item
        low = normalized(skill)
        c = canonical(low)
        return (0 if low in targets or c in target_canon else 1 if low in preferred_targets or c in pref_canon else 2, idx)

    reordered_skills = [skill for _, skill in sorted(enumerate(draft.skills), key=skill_key)]
    changes = {"bullets": sorted(lines, key=priority, reverse=True), "skills": reordered_skills}
    # Orthographic variants only, leaving employer names and historical job titles intact.
    for field in ("headline", "summary"):
        value = getattr(draft, field)
        for term in targets:
            if term in ("full stack", "front end", "back end"):
                value = re.sub(
                    r"\b" + term.replace(" ", "[-]?") + r"\b", lambda m: term.title() if m[0][0].isupper() else term, value, flags=re.I
                )
        if len(value) <= (95 if field == "headline" else 480):
            changes[field] = value
    return type(draft).model_validate({**draft.model_dump(), **changes})
