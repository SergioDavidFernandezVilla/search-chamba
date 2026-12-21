"""Corroborate profile fields separately from keyword matches in achievement text."""

import re
from datetime import date
from types import SimpleNamespace

from .semantics import NEGATION, constraints_match, evidence_text, normalize, verify

MONTHS = {
    m: i
    for names in ("jan feb mar apr may jun jul aug sep oct nov dec", "ene feb mar abr may jun jul ago sep oct nov dic")
    for i, m in enumerate(names.split(), 1)
}
RANGE = re.compile(r"\b(\d{1,2})(?:\s*(?:[-–—]|to|a)\s*(\d{1,2}))?\s*\+?\s*(?:years?|anos?)\b")
DEGREE = r"\b(?:b\.?s\.?|bachelor(?:'s)?|licenciatura)\b"
CS = r"\b(?:computer science|ciencias de la computacion)\b"
IT = r"\b(?:informatics|informatica|software engineering|ingenieria de software|information technology|computer engineering)\b"


def interval(value, today):
    def month(s):
        match = re.fullmatch(r"([a-z]+)\.?\s+(?:de\s+)?(\d{4})", s)
        if match and match[1][:3] in MONTHS:
            return int(match[2]) * 12 + MONTHS[match[1][:3]]

    parts = re.split(r"\s*[-–—]+\s*|\s+(?:to|a)\s+", normalize(value).strip())
    if len(parts) != 2:
        return None
    now = today.year * 12 + today.month
    start = month(parts[0])
    end = now if parts[1] in {"present", "current", "actualidad", "presente", "actual"} else month(parts[1])
    if start and end and start <= end <= now:
        return range(start, end)
    return None


def degree(quote, education):
    quote = quote.replace("’", "'")
    if re.fullmatch(r"formacion ingenieria informatica(?:, ingenieria de [a-z]+)*(?:, ingenieria electronica)?,? o afin\.?", quote):
        return degree("bachelor in computer science or related field", education)
    level = re.search(DEGREE, quote) or re.search(r"\bundergraduate (?:or graduate )?degree\b", quote)
    generic = re.search(r"\bdegree (?:in computer science|in informatics)|computer science degree", quote)
    if not (level or generic) or not re.search(CS + "|" + IT, quote):
        return None
    text = normalize(education)
    related = re.search(r"related (?:field|discipline|degree|major)|campo afin|carrera afin", quote)
    direct = any(
        re.search(pattern, quote) and re.search(pattern, text)
        for pattern in (
            CS,
            r"\b(?:informatics|informatica)\b",
            r"\b(?:software engineering|ingenieria de software)\b",
            r"\binformation technology\b",
            r"\bcomputer engineering\b",
        )
    )
    ok = bool(re.search(DEGREE, text) and (direct or (related and re.search(CS + "|" + IT, text))))
    strict = re.sub(r"bachelor(?:'s)?(?: degree)? or master(?:'s)?", "bachelor", quote)
    if re.search(
        r"gpa|promedio|accredited|years|anos|master|m\.s\.|ph\.?d|doctoral|graduate degree|and experience",
        strict.replace("undergraduate or graduate degree", "bachelor").replace("undergraduate degree", "bachelor"),
    ) or re.search(r"in progress|expected|incomplete|en curso|inconclus|sin terminar|cursando|no degree|unfinished", text):
        ok = False
    return (
        "equivalent" if ok and not direct else "met" if ok else "unknown",
        [],
        "Formación universitaria afín acreditada en Educación." if ok else "Revisa el grado, área y condiciones académicas en Educación.",
    )


FULL_STACK = r"full[ -]?stack"
MIX = r"(?:some|any) combination of|combinacion de"
GENERAL = re.compile(
    r"(?:at least |al menos )?\d{1,2}\+? (?:years? (?:of )?(?:professional )?experience in software (?:engineering|development)"
    r"|anos? de experiencia (?:profesional )?en desarrollo de software)[. ]*$"
)


def stack_history(quote, profile, facts, technologies, today):
    """Count roles once. A project can corroborate a tool, never months of employment."""
    from .ats3 import positive

    mix = re.search(MIX, quote)
    years = RANGE.search(quote)
    if not re.search(FULL_STACK, quote):
        return None
    if mix and years:
        if not re.fullmatch(
            r"(?:you have )?\d{1,2}\+? years? (?:of )?experience in full[ -]?stack development with (?:some|any) combination of .+",
            quote,
        ):
            return None
        options = quote[mix.end() :]
        from .assessment import GROUP

        remaining = re.sub(r"\b(?:and|or|ios|android|development)\b|[,\s.]", "", GROUP.sub(" ", options))
        if remaining:
            return None
        choices = set().union(*technologies(options))
    elif (
        years
        or mix
        or not re.fullmatch(
            r"(?:strong |solid |experiencia solida como |experience in )?full[ -]?stack"
            r"(?: software engineering skills| development| developer, fullstack engineer o software engineer| web development)?[. ]*",
            quote,
        )
    ):
        return None
    months, ids, proven = set(), [], set()
    for job in profile.experiences:
        lines = {b.id: positive(facts[b.id]) for b in job.bullets if b.verified and b.id in facts}
        front = [k for k, s in lines.items() if re.search(r"\b(?:react|frontend|front-end|ui/ux|web ui|interfaz web)\b", s)]
        back = [k for k, s in lines.items() if re.search(r"\b(?:backend|back-end|fastapi|webhook handlers|server.side)\b", s)]
        span = interval(job.dates, today)
        if not front or not back or not span:
            continue
        months.update(span)
        ids.extend(front + back)
        for key in front + back:
            proven.update(*technologies(lines[key]))
    if not ids:
        return "unknown", [], "Falta evidencia de ambas capas dentro del mismo empleo."
    if years:
        # Require at least one listed technology on the job and a second verified example.
        used = proven & choices
        if used:
            for key, text in facts.items():
                if len(used) >= 2:
                    break
                terms = set().union(*technologies(positive(text)))
                if terms & {"fastapi", "django", "flask"}:
                    terms.add("python")
                if (choices & terms) - used:
                    ids.append(key)
                    used.update(choices & terms)
        if len(months) < 12 * int(years[1]) or len(used) < 2:
            return "unknown", [], f"{len(months)} meses relacionados. Falta acreditar duración o combinación de tecnologías."
    return (
        "equivalent",
        list(dict.fromkeys(ids)),
        (
            f"{len(months)} meses con evidencia de frontend y backend por empleo, sin duplicar periodos. "
            + (f"Combinación acreditada: {', '.join(sorted(used))}. " if years else "")
            + "No acredita esa antigüedad en cada herramienta."
        ),
    )


def tenure(quote, match, profile, facts, technologies, today, *, metadata=None):
    lo = int(match[1]) * 12
    hi = int(match[2]) * 12 if match[2] else None
    if hi is None and re.search(r"up to|at most|hasta|maximo", quote):
        lo, hi = 0, lo
    required = list(technologies(quote))
    web = bool(re.search(r"\bweb\b", quote))
    engineering = bool(GENERAL.search(quote)) or bool(re.search(r"software engineer|desarrollador|ingenier[oa] de software", quote))
    if (
        not required
        and not web
        and not engineering
        and not re.fullmatch(
            r"[\d\s+–—-]+(?:years?|anos?)(?: of| de)?(?: professional| laboral| industry)?(?: experience| experiencia)?", quote
        )
    ) or re.search(r"leadership|management|managing|liderazgo|senior|fintech|healthcare|production|enterprise|mentoring", quote):
        return None
    months = set()
    role_months = set()
    durations = []
    ids = []
    for job in profile.experiences:
        if engineering and not re.search(
            r"software engineer|full.stack engineer|desarrollador|ingenier[oa] de software", normalize(job.role)
        ):
            continue
        span = interval(job.dates, today)
        if span is None:
            continue
        role_months.update(span)
        for bullet in job.bullets:
            if not bullet.verified or bullet.id not in facts:
                continue
            text = evidence_text(facts[bullet.id])
            if not constraints_match(quote, text):
                continue
            if web and not re.search(r"\bweb\b", text):
                continue
            terms = set().union(*technologies(text))
            if any(not group & terms for group in required):
                continue
            if required:
                # A dated role bounds a skill's duration but cannot establish it.
                # Only count an explicit duration tied to a single required technology.
                if len(required) == 1:
                    for claim in re.split(r"(?<=[.!?])\s+|[;\n]", text):
                        terms = set().union(*technologies(claim))
                        if not required[0] & terms or terms - required[0]:
                            continue
                        duration = RANGE.search(claim)
                        if (
                            duration
                            and not duration[2]
                            and re.search(r"\b(?:for|durante|por)\s+\d+|\b\d+\+?\s*(?:years?|anos?)\s+(?:of|de)\b", claim)
                        ):
                            durations.append((min(len(span), int(duration[1]) * 12), bullet.id))
            else:
                months.update(span)
                ids.append(bullet.id)
    if required:
        count = max((n for n, _ in durations), default=None)
        ids = [key for n, key in durations if n == count]
        if metadata is not None:
            metadata.update(
                role_tenure_months=len(role_months),
                skill_tenure_months=count,
                project_evidence_ids=[
                    bullet.id
                    for project in getattr(profile, "projects", [])
                    for bullet in project.bullets
                    if bullet.verified
                    and bullet.id in facts
                    and all(group & set().union(*technologies(evidence_text(facts[bullet.id]))) for group in required)
                ],
            )
        if count is None:
            return "unknown", [], f"{len(role_months)} meses de antigüedad laboral; duración tecnológica no acreditada."
    else:
        count = len(months)
        if metadata is not None:
            metadata.update(role_tenure_months=len(role_months), skill_tenure_months=None, project_evidence_ids=[])
    ok = bool(ids and lo <= count and (hi is None or count <= hi))
    return (
        "met" if ok else "unknown",
        ids if ok else [],
        f"{count} meses en puestos relacionados, sin duplicar periodos. "
        + ("Dentro del rango solicitado." if ok else "No se acredita el rango solicitado."),
    )


def interpersonal(quote, facts):
    needs = []
    if re.search(r"\bcommunication\b|\bcomunicacion\b", quote):
        written = r"\b(?:documented|documente)\b|\b(?:wrote|authored|drafted|redacte|escribi)\b.{0,60}\b(?:documentation|docs|guides?|reports?|proposals?|specifications?|rfcs?|documentacion|guias?|informes?|propuestas?)\b"
        oral = r"\b(?:presented|explained|presente|explique|gave talks|led workshops)\b"
        if re.search(r"written|escrita", quote):
            needs.append(written)
        if re.search(r"verbal|oral|spoken", quote):
            needs.append(oral)
        if not needs:
            needs.append(written + "|" + oral + r"|\b(?:communicated|comunique)\b")
    if re.search(r"collaborat|colabora|teamwork|trabajo en equipo", quote):
        action = r"\b(?:collaborated|coordinated|partnered|worked with|colabore|coordine|trabaje con)\b"
        if re.search(r"cross.functional|interdisciplin|multidisciplin", quote):
            action += r".{0,100}\b(?:cross.functional|multidisciplin\w+|interdisciplin\w+|designers|product managers|disenadores|equipo de producto)\b"
        needs.append(action)
    if not needs:
        return None
    groups = [[k for k, v in facts.items() if re.search(pattern, NEGATION.sub("", normalize(v)))] for pattern in needs]
    if all(groups):
        return "met", list(dict.fromkeys(k for group in groups for k in group)), "Acciones explícitas en logros verificados."
    clients = any(re.search(r"\b(?:clients?|clientes?)\b", normalize(v)) for v in facts.values())
    return (
        "unknown",
        [],
        ("Hay entregas para clientes. " if clients else "")
        + "Falta un ejemplo explícito de "
        + ("colaboración entre áreas." if "functional" in quote else "la habilidad solicitada."),
    )


def enrich(entry, profile, facts, technologies, today=None):
    if not entry["quote_verified"] or entry["kind"] == "contract" or entry["status"] == "missing":
        return
    quote = normalize(entry["quote"])
    result = degree(quote, profile.education)
    source = "education"
    if result is not None and (list(technologies(entry["name"])) or list(technologies(quote))):
        # A mixed clause requires independent proof of each component.
        technical_ids, _ = verify(SimpleNamespace(name=entry["name"], quote=entry["quote"]), entry["evidence_ids"], facts, technologies)
        if result[0] in ("met", "equivalent") and technical_ids:
            result = (result[0], technical_ids, result[2] + " Tecnologías acreditadas por evidencia independiente.")
        else:
            result = ("unknown", [], "La formación no acredita las tecnologías de este requisito compuesto.")
    years = RANGE.search(quote)
    if result is None and re.search(FULL_STACK, quote):
        source = "employment"
        result = stack_history(quote, profile, facts, technologies, today or date.today())
    if result is None and years:
        source = "employment"
        metadata = {}
        result = tenure(quote, years, profile, facts, technologies, today or date.today(), metadata=metadata)
        entry.update(metadata)
    if result is None and not years and not list(technologies(quote)):
        source = "interpersonal"
        result = interpersonal(quote, facts)
    if result is None and entry["status"] == "unknown":
        from .transfer import corroborate

        source = "competency"
        from .capabilities import capability

        result = corroborate(entry, quote, facts) or capability(quote, facts, profile.education)
    if result:
        status, ids, reason = result
        entry.update(status=status, evidence_ids=ids, evidence_relation=source, explanation=reason)
