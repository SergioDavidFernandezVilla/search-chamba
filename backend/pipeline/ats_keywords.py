"""Deterministic vocabulary scan. Count a concept once, regardless of repetitions."""

import re
from collections import Counter

from . import taxonomy
from .assessment import ALIASES as ALIASES
from .assessment import SEP, TECH, alternatives, versionless
from .ats3 import DOMAIN_RX, positive
from .ghost_filter import blocks, clean
from .semantics import normalize

# Closed vocabulary: never echo arbitrary text or instructions from an external job.
PHRASES = taxonomy.phrase_pattern()
PHRASE = re.compile(r"(?<!\w)" + PHRASES + r"(?!\w)", re.I)
OTHER = re.compile(
    r"(?<!\w)(?:communication|collaborat(?:e|ion|ing)|cross-functional|"
    r"teamwork|mentoring|leadership|problem solving|computer science|gpa|"
    r"comunicacion|colaboracion|liderazgo|trabajo en equipo)(?!\w)",
    re.I,
)
COMPOUND = taxonomy.compound_slashes()
CONJUNCTIVE = taxonomy.conjunctive_slashes()
KEYWORD_TECH = rf"(?:{TECH}|c(?![+#])|r|spring)"
GROUP = re.compile(rf"(?<!\w){KEYWORD_TECH}(?:{SEP}{KEYWORD_TECH})*(?!\w)", re.I)
STUFFING_EXEMPT = frozenset({"api", "apis", "data", "sql", "web", "software", "systems", "testing", "cloud", "code"})


def normalized(text):
    return " ".join(normalize(text).replace("–", "-").replace("—", "-").replace("‑", "-").replace("−", "-").split())


OPTIONAL = re.compile(r"\b(?:nice.to.have|preferred|a plus|desirable|deseable|opcional|optional|ideally|bonus|preferible)\b")
EXCLUDED = re.compile(r"\b(?:not (?:required|needed|necessary)|no .{0,40} (?:needed|required)|no se requiere|no es necesario)\b")
REQUIRED = re.compile(r"\b(?:must(?: have)?|mandatory|required|requirements?|requisitos?|obligatorio|imprescindible)\b")
BG_HEADING = re.compile(
    r"^(?:about (?:us|the company|the team|our company|\w[\w\s&-]{0,24})|who we are|our (?:company|mission|story|values|culture)|"
    r"company overview|why (?:join us|work (?:here|with us|at \w+))|what we offer|benefits(?: (?:&|and) perks)?|perks(?: (?:&|and) benefits)?|"
    r"compensation(?: (?:&|and) benefits)?|salary(?: range)?|equal (?:employment )?opportunity|diversity(?:,| &| and).*|"
    r"eeo|interview process|hiring process|application process|how we hire|life at \w[\w\s]{0,20}|"
    r"acerca de nosotros|sobre (?:nosotros|la empresa)|quienes somos|nuestra mision|nuestra cultura|"
    r"que ofrecemos|beneficios|compensacion|proceso de seleccion|igualdad de oportunidades)[:\s]*$"
)
OPT_HEADING = re.compile(
    r"^(?:nice[- ]to[- ]haves?|bonus(?: points| skills| qualifications)?|preferred(?: qualifications| skills| experience)?|"
    r"plus(?:es)?|good to have|desired(?: skills| qualifications)?|optional|extra credit|it(?:'s| is) a plus if|"
    r"deseables?|opcional(?:es)?|se valorara|puntos extra|sera un plus)[:\s]*$"
)
CORE_HEADING = re.compile(
    r"^(?:requirements?|qualifications?|minimum qualifications?|basic qualifications?|what you(?:'ll| will) (?:do|bring|need)|"
    r"what we(?:'re| are) looking for|responsibilities|key responsibilities|your (?:role|impact|responsibilities)|"
    r"about (?:the role|you)|the role|the opportunity|who you are|you (?:have|will|should)|must[- ]haves?|"
    r"skills(?: (?:&|and) experience)?|technical skills|experience|"
    r"requisitos?|responsabilidades|lo que haras|lo que buscamos|perfil buscado|sobre el puesto|tu rol)[:\s]*$"
)


def segment_blocks(raw_description):
    """Classify JD lines into (line, section) where section is core, optional, or background."""
    section = "core"
    for line in blocks(raw_description):
        low = normalized(line).strip(" *#•●:-")
        if 2 <= len(low) <= 72 and not re.search(r"[.!?]\s+\w", low):
            if BG_HEADING.fullmatch(low):
                section = "background"
                continue
            if OPT_HEADING.fullmatch(low):
                section = "optional"
                continue
            if CORE_HEADING.fullmatch(low):
                section = "core"
                continue
        if section != "core" and re.match(r"^(?:requirements?|qualifications?|responsibilities|requisitos?|responsabilidades)\s*:", low):
            section = "core"
        yield line, section


def clauses(value, default):
    # Preserve the parent requirement around local qualifications.
    value = re.sub(r"\(([^()]*\b(?:preferred|optional|a plus|deseable|not required)\b[^()]*)\)", r"; \1; ", value)
    value = re.sub(r"\b(preferred|deseable):\s+", r"\1; ", value)
    # Separate explicit changes in priority without splitting "Python or Go".
    value = re.sub(
        r"\s+(?:and|y|with|con)\s+(?=(?:(?:\S+ ){1,3}(?:is |es )?(?:optional|preferred|not required|opcional|obligatorio|required)\b|(?:optional|preferred|bonus|must have|se requiere)\b))",
        "; ",
        value,
    )
    for part in re.split(
        r"(?<=[.!?;])\s+|[•●]|\n+|\s+(?:but|pero|whereas)\s+|,\s+(?=(?:\S+ ){1,3}(?:is |es )?(?:optional|preferred|not required|opcional)\b)|,\s+(?=(?:optional|preferred|nice.to.have|bonus)\b)",
        value,
    ):
        part = part.strip()
        if not part:
            continue
        if EXCLUDED.search(part):
            yield part, "excluded"
        elif OPTIONAL.search(part):
            yield part, "preferred"
        elif REQUIRED.search(part):
            yield part, "mandatory"
        else:
            yield part, default


def canonical(term):
    return taxonomy.canonical_term(term)


def _split_term(term):
    compact_slash = re.sub(r"\s*/\s*", "/", term.strip())
    if compact_slash in COMPOUND:
        return [(compact_slash,)]
    if compact_slash in CONJUNCTIVE:
        return [(part,) for part in compact_slash.split("/") if part]
    if "/" in compact_slash and not re.search(r"\b(?:and/or|or|o)\b", term):
        parts = [p for p in compact_slash.split("/") if p]
        if len(parts) == 2 and f"{canonical(parts[0])}/{canonical(parts[1])}" in CONJUNCTIVE:
            return [(p,) for p in parts]
    return [tuple(sorted(set(p.strip() for p in re.split(SEP, term) if p.strip())))]


def contextual(text):
    text = re.sub(r"(?i)\bgrafana\s+k6\b", "k6", text)
    text = re.sub(r"(?i)\b(?:series [cr]|[cr]&d|[cr]-suite|drive [cr]:|[cr] level|spring break)\b", " ", text)
    # A period inside a technology is not the end of a negation.
    text = re.sub(r"(?<=\w)\.(?=[a-zA-Z])|(?i:\.(?=net\b))", "\ue000", text)
    # Keep clause boundaries until negations have been removed.
    text = re.sub(r"(?i)\b(?:but|pero|however|aunque)\b", ";", text)
    text = re.sub(r"(?i)\b(?:not only|no solo)\b", " ", text)
    text = re.sub(
        r"(?i)\b(?:spring (?:of |semester|season|20\d\d)|(?:vitamin|grade|plan) [cr]|[cr] (?:level|grade)|go (?:on|into|home|forward)|react (?:with|against)|rest assured)\b",
        " ",
        text,
    )
    return normalized(positive(text).replace("\ue000", "."))


EXAMPLE = re.compile(
    r"\b(?:e\.g\.|i\.e\.|such as\b|for example\b|por ejemplo\b|ej(?:emplo)?[.:]|"
    r"languages? like\b|tools? like\b|technologies like\b|tecnologias como\b|lenguajes como\b)"
)
SUBSTITUTE = re.compile(
    r"\b(?:or (?:a |an )?(?:similar|equivalent|comparable|another|other)|o (?:similar|equivalente|otr[oa]s?)|u otr[oa]s?)\b"
)
STACK_CONTEXT = re.compile(
    r"\b(?:our (?:tech )?stack|ours is mostly|team (?:mainly |primarily )?(?:uses|works with)|we (?:primarily |mostly )?use)\b"
)


def priority_at(value, start, end, kind):
    """Scope examples to the current phrase. Preserve explicitly grouped OR requirements."""
    if kind != "mandatory":
        return kind
    left = value[:start].rsplit(")", 1)[-1]
    right = value[end:].split(")", 1)[0]
    if re.search(r"\b(?:isn.t|is not|isnt|aren.t|are not)\s+required\b", right):
        return "preferred"
    if re.search(r"\bor (?:strong )?(?:skills? in |experience with )?(?:another|a different)\b", value):
        return "alternative"
    if re.match(r"\s*,?\s+(?:or|o)\s+", right) or re.search(r"\b(?:or|o)\s+(?:(?:a|an|un|una)\s+\w+\s+)?$", left):
        return "alternative"
    if STACK_CONTEXT.search(left):
        return "preferred"
    if EXAMPLE.search(left) or SUBSTITUTE.search(right[:70].split(", and ")[0]):
        return "alternative"
    if re.match(r"\s*/[a-z][\w.-]+", right) and not GROUP.match(right.lstrip()[1:]):
        return "alternative"
    return kind


def apply_group_override(options, kind, overrides):
    """Apply the same explicit alternative/group classifications to every consumer."""
    group_override = overrides.get(canonical(" / ".join(sorted(options)))) if len(options) > 1 else None
    if group_override == "ignored":
        return (), kind
    active = tuple(t for t in options if overrides.get(canonical(t)) != "ignored")
    decisions = [overrides.get(canonical(t)) for t in active]
    if group_override == "mandatory" or "mandatory" in decisions:
        kind = "mandatory"
    elif group_override == "preferred" or all(v == "preferred" for v in decisions):
        kind = "preferred"
    return active, kind


def term_groups(term):
    return _split_term(alternatives(normalized(term)))


def vocabulary(job, requirements, overrides=None, *, preserve_groups=False):
    groups = {}
    other = set()
    sources = [normalized(clean(job.get(k))) for k in ("title", "description", "location")]

    def collect(value, kind):
        value = alternatives(contextual(value))
        if re.search(r"\bnode\b(?!\.?js)", value) and re.search(r"programming languages?|javascript|typescript|backend frameworks?", value):
            value = re.sub(r"\bnode\b(?!\.?js)", "node.js", value)
        for pattern in (GROUP, PHRASE):
            for m in pattern.finditer(value):
                for options in _split_term(m.group()):
                    if not options:
                        continue
                    local = priority_at(value, m.start(), m.end(), kind)
                    if options not in groups or local == "mandatory" or groups[options] == "review":
                        groups[options] = local
        for domain_name, pattern in DOMAIN_RX.items():
            for _ in pattern.finditer(value):
                key = (domain_name.casefold(),)
                if key not in groups or kind == "mandatory":
                    groups[key] = kind
                break

    collect(sources[0], "mandatory")
    # A technical title is a signal. A quoted qualifier can refine its priority.
    title_terms = set(groups)
    quoted = set()
    for r in requirements:
        quote = normalized(r.get("quote") or "")
        if r["kind"] == "contract" or not quote or not any(quote in s for s in sources):
            continue
        for key in title_terms - quoted:
            if any(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", quote) for t in key):
                groups.pop(key, None)
                quoted.add(key)
        for part, kind in clauses(quote, r["kind"]):
            if kind == "excluded":
                continue
            mix = re.search(r"\b(?:(?:some|any) combination of|one or more of|any of|una combinacion de)\b", part)
            if mix:
                collect(part[: mix.start()], kind)
                collect(part[mix.end() :], "alternative")
            else:
                collect(part, kind)
            for word in r.get("keywords", []):
                term = normalized(word)
                if term and term in part and not any(canonical(term) == canonical(t) for group in groups for t in group):
                    at = part.index(term)
                    groups[(term,)] = "alternative" if mix and term in part[mix.end() :] else priority_at(part, at, at + len(term), kind)
            other.update(OTHER.findall(part))

    # Independent pass with HTML block boundaries. Skip company/benefits/EEO boilerplate.
    cited = [normalized(r.get("quote") or "") for r in requirements]
    classified = {canonical(t) for group in groups for t in group}
    valid_quotes = sorted({q for q in cited if q and q in sources[1]}, key=len, reverse=True)
    raw_desc = job.get("description") or ""
    mandatory_quotes = [normalized(r.get("quote") or "") for r in requirements if r["kind"] == "mandatory"]
    anchors = [q for q in mandatory_quotes if len(q) >= 10 and q in sources[1] and GROUP.search(q)]
    for line, section in segment_blocks(raw_desc):
        if section == "background":
            continue
        masked = normalized(line)
        # Recover other members of a quoted skill list before masking the citation.
        for clause, priority in clauses(masked, "review"):
            if priority == "excluded":
                continue
            for q in anchors:
                if q in clause and re.match(r"\s*(?:and|y)\s+", clause.split(q, 1)[1]):
                    tail = clause.split(q, 1)[1].strip().split(",")[0]
                    match = GROUP.match(re.sub(r"^(?:and|y)\s+", "", tail))
                    if match:
                        collect(match.group(), "preferred" if section == "optional" or priority == "preferred" else "mandatory")
        for quote in valid_quotes:
            if quote in masked:
                masked = re.sub(r"(?<!\w)" + re.escape(quote) + r"(?!\w)", " ", masked)
            elif masked and masked in quote and len(masked) >= 12:
                masked = ""
                break
        if not masked.strip():
            continue
        default_kind = "preferred" if section == "optional" else "review"
        for part, kind in clauses(masked, default_kind):
            if kind == "excluded":
                continue
            if section == "optional" and kind == "review":
                kind = "preferred"
            before = set(groups)
            collect(part, kind)
            for key in set(groups) - before:
                if all(canonical(t) in classified for t in key):
                    if kind == "review":
                        del groups[key]
                elif kind == "review":
                    classified.update(canonical(t) for t in key)

    # Apply explicit user keyword overrides (mandatory / preferred / ignored).
    effective = overrides if overrides is not None else (job.get("keyword_overrides") or {})
    norm_overrides = {canonical(k): v for k, v in effective.items() if v in ("mandatory", "preferred", "ignored")}
    classified_rows = []
    for options, kind in groups.items():
        active, kind = apply_group_override(options, kind, norm_overrides)
        if not active:
            continue
        classified_rows.append((active, kind))
    if preserve_groups:
        # Retain each original denominator entry even if a reduced OR
        # now coincides with another singleton.
        return classified_rows, sorted(other)
    merged = {}
    for options, kind in classified_rows:
        if options not in merged or kind == "mandatory" or merged[options] == "review":
            merged[options] = kind
    return merged, sorted(other)


def scan(job, requirements, text, *, overrides=None):
    groups, other = vocabulary(job, requirements, overrides=overrides, preserve_groups=True)
    body = versionless(contextual(text))
    body_tokens = {canonical(m.group()) for m in GROUP.finditer(body)} | {canonical(m.group()) for m in PHRASE.finditer(body)}
    for m in GROUP.finditer(body):
        for part in re.split(SEP, m.group()):
            if part.strip():
                body_tokens.add(canonical(part))
    body_domains = {name.casefold() for name, rx in DOMAIN_RX.items() if rx.search(body)}
    body_words = {canonical(w) for w in re.findall(r"[a-z][a-z0-9+#.-]{2,}", body)}
    counts = Counter()
    seen = set()

    def present(term):
        matches = re.findall(r"(?<!\w)" + re.escape(term) + (r"(?![\w+#])" if term == "c" else r"(?!\w)"), body)
        if matches:
            if term not in seen:
                counts[canonical(term)] += len(matches)
                seen.add(term)
            return True
        return False

    rows = []
    for options, kind in groups:
        hits = [word for word in options if present(word)]
        equivalents = []
        for word in options:
            c = canonical(word)
            if (
                c in body_tokens
                or c in body_domains
                or (len(c) >= 4 and c in body_words)
                or (word in ("full stack", "full-stack", "fullstack") and bool(re.search(r"\bfull[- ]?stack\b", body)))
                or (word in ("front end", "front-end", "frontend") and bool(re.search(r"\bfront[- ]?end\b", body)))
                or (word in ("back end", "back-end", "backend") and bool(re.search(r"\bback[- ]?end\b", body)))
            ):
                equivalents.append(word)
        rows.append(dict(term=" / ".join(options), kind=kind, hit=hits, equivalent=not hits and bool(equivalents)))
    alternatives_found = [r for r in rows if r["kind"] == "alternative" and r["hit"]]
    core = [r for r in rows if r["kind"] == "mandatory"]
    found = sum(bool(r["hit"]) for r in core)
    conceptual = sum(bool(r["hit"] or r["equivalent"]) for r in core)
    review = sorted({r["term"] for r in rows if r["kind"] == "review"})
    clean_sources = [normalized(clean(job.get(k))) for k in ("description", "title", "location")]
    missing_quotes = sum(
        not r.get("quote") or not any(normalized(r["quote"]) in s for s in clean_sources) for r in requirements if r["kind"] == "mandatory"
    )
    quote_uncertain = missing_quotes > 0
    uncertain = len(core) < 3 or bool(review) or quote_uncertain
    # Distinguish distributed evidence from repeated lists in a single line.
    lines = [contextual(line) for line in re.split(r"\n|[;•]|(?<=[.!?])\s+", text)]
    stuffing = []
    for term, n in sorted(counts.items()):
        if term in STUFFING_EXEMPT:
            continue
        aliases = [word for word in seen if canonical(word) == term]
        rx = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, aliases)) + r")(?!\w)")
        peak = max((len(rx.findall(line)) for line in lines), default=0)
        if peak >= 3 or (n >= 6 and n * 100 > len(body.split()) * 2):
            stuffing.append(term)
    return dict(
        alternatives_found=[r["term"] for r in alternatives_found],
        review=review,
        review_count=len(review),
        missing_quotes_count=missing_quotes,
        quote_uncertain=quote_uncertain,
        stuffing=stuffing,
        conceptual=conceptual,
        conceptual_percent=100 * conceptual // len(core) if core else None,
        concepts_missing=[r["term"] for r in core if not r["hit"] and not r["equivalent"]],
        reformulate=[r["term"] for r in core if r["equivalent"]],
        low_confidence=uncertain,
        percent=100 * found // len(core) if core else None,
        found=found,
        total=len(core),
        terms=rows,
        context=[dict(term=t, found=present(t)) for t in other],
        missing=[r["term"] for r in core if not r["hit"]],
    )


def metrics(job, requirements, text, checked_fields, refs, facts, report, *, overrides=None):
    keywords = scan(job, requirements, text, overrides=overrides)
    linked = sum(bool(facts.get(key)) for key in refs)
    omitted = [r["name"] for r in report["requirements"] if r["state"] == "omitted"]
    # render_pdf rejects documents if any field fails extraction.
    trace = 100 * linked // len(refs) if refs else None
    target = not keywords["low_confidence"] and keywords["percent"] >= 90 and keywords["conceptual_percent"] >= 95
    return dict(
        keywords=keywords,
        readability=100 if checked_fields else None,
        checked_fields=checked_fields,
        traceability=trace,
        linked=linked,
        achievements=len(refs),
        omitted=omitted,
        keyword_target=target,
        goal=90,
        concept_goal=95,
        next_step="Recupera los logros omitidos."
        if omitted
        else "Revisa los términos ausentes y reformula solo si tienes respaldo."
        if keywords["missing"]
        else "No hay más términos técnicos obligatorios detectados que añadir. Revisa los requisitos sin evidencia.",
    )
