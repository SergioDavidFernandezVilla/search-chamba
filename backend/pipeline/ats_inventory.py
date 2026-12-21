"""Versioned extraction and evidence retrieval for existing assessments."""

import json
import re
from hashlib import sha256

from . import taxonomy
from .assessment import GROUP, Requirement, assessment, audit, fit_metrics, technologies
from .ats3 import DOMAIN_RX, VERSION, positive, signals
from .ats_keywords import OPTIONAL, REQUIRED, apply_group_override, canonical, clauses, normalized, scan, term_groups
from .ghost_filter import clean
from .semantics import concepts, normalize, words
from .transfer import analogies

SKIP = re.compile(r"(?i)\b(?:no .{0,70} experience (?:needed|required)|not required|no se requiere|no es necesario)\b")
CUE = re.compile(
    r"(?i)\b(?:experience with|proficiency in|experiencia en|conocimientos de|you have|you will|responsibilities|deberas|responsabilidades)\b"
)
WORD = re.compile(r"(?<!\w)(?:[A-Z]+[a-z]+[A-Z][a-zA-Z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]+|[A-Z]{2,8})(?!\w)")
NOISE = taxonomy.novel_noise()


def locate(name, sources):
    # Restore verbatim text only when a sufficiently specific literal fragment is present.
    candidate = " ".join(name.split()).strip(" .…")
    if len(candidate) < 12:
        return ""
    for src in sources:
        match = re.search(r"(?<!\w)" + re.escape(candidate) + r"(?!\w)", src, re.I)
        if match:
            return match.group()
    return ""


def gaps(job, requirements):
    """Candidate clauses only. An assistant must approve their scope and priority."""
    description = clean(job["description"])
    # A row naming one technology does not classify every technology in its
    # quoted clause (e.g. a Python row citing "Python and Rust required").
    represented = set()
    mandatory = set()
    for r in requirements:
        names = list(technologies(r["name"]))
        terms = set().union(*(names or list(technologies(r.get("quote", "")))))
        represented.update(terms)
        if r["kind"] == "mandatory" and r.get("quote_verified"):
            mandatory.update(terms)
    snippets = []
    for clause in re.split(r"(?<=[.;!?])\s+|[•●]", description):
        clause = clause.strip()
        if not 8 <= len(clause) <= 600 or SKIP.search(clause):
            continue
        value = normalized(clause)
        if not (REQUIRED.search(value) or CUE.search(value) or OPTIONAL.search(value)):
            continue
        required = [part for part, kind in clauses(value, "review") if kind == "mandatory"]
        tags = sorted(
            {
                m.group()
                for m in GROUP.finditer(clause)
                if not (
                    set().union(*technologies(m.group()))
                    & (mandatory if any(normalized(m.group()) in part for part in required) else represented)
                )
            }
        )
        if tags and clause in description:
            snippets.append(dict(quote=clause, keywords=tags[:12], suggested="preferred" if OPTIONAL.search(value) else "review"))
    return snippets[:20]


def pending_mandatory_terms(analysis):
    """Only explicit required clauses trigger a review; optional/ambiguous terms remain advisory."""
    overrides = {canonical(k): v for k, v in (analysis.get("keyword_overrides") or {}).items()}
    pending = []
    for gap in (analysis.get("ats3") or {}).get("unreviewed", []):
        quote = gap.get("quote", "")
        if SKIP.search(quote):
            continue
        required = [part for part, kind in clauses(normalized(quote), "review") if kind == "mandatory"]
        tags = []
        for term in gap.get("keywords", []):
            if not any(re.search(r"(?<!\w)" + re.escape(normalized(term)) + r"(?!\w)", part) for part in required):
                continue
            for options in term_groups(term):
                active, kind = apply_group_override(options, "mandatory", overrides)
                if active and kind == "mandatory":
                    tags.append(term if active == options else " / ".join(active))
        if tags:
            pending.append("Requisito obligatorio por clasificar: " + ", ".join(tags))
    return pending


def fact_index(profile):
    return {
        b.id: b.text
        for block in profile.experiences + profile.projects
        if not getattr(block, "confidential", False)
        for b in block.bullets
        if b.verified
    }


def features(text):
    norm = positive(text)
    tech = set().union(*technologies(norm))
    if tech & {"postgresql", "sqlite", "mysql"}:
        tech.add("sql")
    if tech & {"django", "fastapi", "flask"}:
        tech.add("python")
    return tech, concepts(norm), signals(norm, DOMAIN_RX), words(norm)


def related(req, index):
    target = features(req["name"])
    if not any(target[:3]):
        target = features(req["quote"])
    rank = []
    for key, features_ in index.items():
        parts = [len(a & b) for a, b in zip(target, features_)]
        value = sum(x * w for x, w in zip(parts, (6, 4, 3, 1)))
        if sum(parts[:3]) or parts[3] >= 2:
            rank.append((-value, key))
    return [k for _, k in sorted(rank)[:4]]


def recover(job, analysis, profile, index=None):
    sources = [clean(job.get(k)) for k in ("title", "location", "description")]
    facts = fact_index(profile)
    if index is None:
        index = {key: features(value) for key, value in facts.items()}
    requests = []
    proposals = {}
    restored = 0
    for i, old in enumerate(analysis["requirements"]):
        item = {k: old[k] for k in Requirement.model_fields if k in old}
        quote = " ".join(item["quote"].split())
        if not quote or not any(quote in s for s in sources):
            quote = locate(item["name"], sources)
            restored += int(bool(quote))
        item["quote"] = quote
        keywords = [t for t in item.get("keywords", []) if t in quote]
        keywords.extend(
            m.group() for m in WORD.finditer(quote) if m.group().casefold() not in NOISE and m.group().casefold() in item["name"].casefold()
        )
        item["keywords"] = list(dict.fromkeys(keywords))[:12]
        if quote and item["kind"] != "contract" and item["status"] != "missing":
            candidates = related(item, index)
            proposals[i] = candidates
            if (
                item["status"] == "unknown"
                and re.fullmatch(
                    r"(?:experience with |experiencia con )?(?:bases de datos |databases? )?nosql(?: databases?)?(?: \(e\.g\.,? mongodb\))?\.?",
                    normalize(quote),
                )
                and normalize(item["name"]) == "nosql"
            ):
                item.update(
                    status="met",
                    evidence_ids=[k for k, f in index.items() if f[0] & {"mongodb", "dynamodb"}],
                    explanation="Uso de una base de datos NoSQL acreditado en logros verificados.",
                )
            elif item["status"] == "unknown" and not old.get("evidence_relation"):
                # Never turn soft criteria, dates or scope into a match by keyword retrieval alone.
                label = normalize(item["name"])
                residue = GROUP.sub(" ", label)
                residue = re.sub(
                    r"(?i)\b(proficien(?:t|cy)|in|with|skills?|experience|familiarity|language[s]?|and|or|o|y|de|en|con|strong|manejo|dominio|conocimientos?|basicos?|experiencia|programming)\b",
                    "",
                    residue,
                )
                if (
                    not re.search(r"\w", residue)
                    and len(label) <= 58
                    and list(technologies(label))
                    and not signals(label)
                    and not re.search(
                        r"\b(years?|anos?|advanced|expert|production|profund\w*|native|scale|troubleshoot\w*|senior|large|design|experience with|domain|platforms?|paises|must|hands.on|services?|reimplementations?)\b",
                        normalize(quote),
                    )
                    and len(quote) <= 110
                    and not SKIP.search(quote)
                ):
                    item.update(status="met", evidence_ids=candidates, explanation="Coincidencia técnica recuperada de logros verificados.")
            elif item["status"] in ("met", "equivalent") and not item["evidence_ids"] and not old.get("evidence_relation"):
                item["evidence_ids"] = candidates
        requests.append(Requirement.model_validate(item))
    checked = audit(requests, sources, facts, profile)
    # Full rescoring also supplies the previous saved analysis on the job.
    # Carry an unresolved manual decision only for the same profile and exact
    # criterion; a changed citation or independent proof supersedes it.
    prior_overrides = {}
    try:
        previous = json.loads(job.get("llm_rationale_json") or "{}") or {}
    except (ValueError, TypeError):
        previous = {}
    if isinstance(previous, dict) and previous.get("profile_revision") and previous["profile_revision"] == analysis.get("profile_revision"):
        for past in previous.get("requirements") or []:
            if past.get("manual_override"):
                prior_overrides[(past["name"], past["kind"], past["quote"])] = past
    for i, (old, row) in enumerate(zip(analysis["requirements"], checked, strict=True)):
        manual = old if old.get("manual_override") else prior_overrides.get((row["name"], row["kind"], row["quote"]), {})
        if (
            manual.get("manual_override")
            and manual.get("reviewed_at")
            and row["quote_verified"]
            and row["quote"] == " ".join(manual.get("quote", "").split())
            and row["status"] == "unknown"
            and manual.get("evidence_ids")
            and all(key in facts for key in manual["evidence_ids"])
        ):
            row.update(status="met", evidence_ids=manual["evidence_ids"], manual_override=True, reviewed_at=manual["reviewed_at"])
        if row["status"] == "unknown" and old.get("evidence_relation"):
            row.setdefault("evidence_relation", old["evidence_relation"])
        if row["kind"] == "contract" and old.get("reviewed_at"):
            row.update(old)
        if row["status"] == "unknown" and old["status"] in ("met", "equivalent"):
            row["explanation"] = "El verificador actual no pudo corroborar todos los criterios. Revisa la fuente."
        if row["quote"]:
            row["offset"] = next(
                ((k, src.index(row["quote"])) for k, src in zip(("title", "location", "description"), sources) if row["quote"] in src), None
            )
        row["suggested_ids"] = proposals.get(i, []) if row["status"] == "unknown" else []
    kw = scan(job, checked, "")
    data = dict(analysis, requirements=checked)
    data["ats3"] = dict(
        version=VERSION,
        evidence_revision="3.2",
        transferable=analogies(checked, facts),
        recovered_quotes=restored,
        missing_quotes=sum(not x.get("quote") for x in checked),
        terms=kw["total"],
        uncertain=kw["low_confidence"],
        unreviewed=gaps(job, checked),
        requirement_hash=sha256(json.dumps(checked, sort_keys=True).encode()).hexdigest(),
    )
    data.update(assessment(data))
    initial = job.get("match_score")
    data.update(fit_metrics(data.get("initial_fit_score") if initial is None else initial, data))
    data["requires_review"] = data["decision"] in ("review", "blocked")
    data["matched_requirements"] = [r["name"] for r in checked if r["status"] in ("met", "equivalent") and not r.get("manual_override")]
    data["summary"] = ", ".join(data["matched_requirements"]) or "Sin coincidencias verificadas"
    return data
