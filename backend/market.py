"""Local vacancy trends, salary ranges and monthly application cohorts."""

import html
import re
from collections import Counter, OrderedDict, defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median
from threading import Lock
from typing import Any

from backend import conversions
from backend.job_queries import VISIBLE
from backend.learning import MATURITY
from backend.pipeline.ghost_filter import clean

ALIASES = {
    "AWS": ["Amazon Web Services"],
    "GCP": ["Google Cloud Platform", "Google Cloud"],
    "Azure": ["Microsoft Azure"],
    "Go": ["Golang"],
    "Kubernetes": ["K8s"],
    "Node.js": ["NodeJS", "Node JS"],
    "React": ["React.js", "ReactJS"],
    "PostgreSQL": ["Postgres"],
    "Next.js": ["NextJS"],
    "Vue": ["Vue.js", "VueJS"],
    "RAG": ["retrieval augmented generation", "retrieval-augmented generation"],
    "LLM": ["LLMs", "large language models", "large language model"],
    "CI/CD": ["CI CD"],
    "C++": ["C++17", "C++20", "C++23"],
}
for name in (
    "Python Java JavaScript TypeScript PHP Ruby Rust Swift Kotlin Scala C# .NET Angular "
    "FastAPI Django Flask Spring Rails GraphQL SQL MySQL Redis MongoDB Kafka Spark "
    "Docker Terraform Linux PyTorch TensorFlow LangChain LangGraph OpenAI MCP "
    "Vulkan GLSL WebGPU CUDA Unity Unreal Airflow Snowflake Databricks BigQuery "
    "Elasticsearch Git GitHub Prometheus Grafana Figma Salesforce"
).split():
    ALIASES[name] = []
NAMES = {alias.casefold(): key for key, aliases in ALIASES.items() for alias in (key, *aliases)}
TECH = re.compile(r"(?<![\w])(?:" + "|".join(map(re.escape, sorted(NAMES, key=len, reverse=True))) + r")(?![\w])", re.I)
GO_CONTEXT = re.compile(r"\b(?:python|golang|java|rust|typescript|c\+\+|backend|language|programming)\b", re.I)


def technologies(text):
    result = set()
    for hit in TECH.finditer(text):
        value = hit.group()
        if value.lower() == "go":
            if value != "Go" or not GO_CONTEXT.search(text[max(0, hit.start() - 65) : hit.end() + 65]):
                continue
            if re.match(r"-(?:to|live|getter)", text[hit.end() :], re.I):
                continue
        result.add(NAMES[value.casefold()])
    return result


ROLES = {
    "IA y aprendizaje automático": r"\b(?:AI|IA|ML|LLMs?|NLP|machine learning|artificial intelligence|computer vision|MLOps)\b",
    "Gráficos y GPU": r"\b(?:rendering|GPU|graphics|Vulkan|CUDA|shaders?|gameplay)\b",
    "Seguridad": r"security|ciberseguridad|seguridad|appsec",
    "Datos": r"\b(?:datos|data|analytics|BI|ETL|database)\b",
    "Plataforma y nube": r"\b(?:SRE|DevOps|platform|cloud|infrastructure|reliability|infraestructura)\b",
    "Móvil": r"\b(?:iOS|android|mobile|móvil)\b",
    "Calidad": r"\b(?:qa|sdet|testing|quality assurance)\b",
    "Full stack": r"full[ -]?stack",
    "Frontend": r"front[ -]?end|\breact\b",
    "Backend": r"back[ -]?end|\bAPI\b",
    "Ingeniería de software": r"software|developer|desarrollador|programador",
}
ROLE_PATTERNS = [(name, re.compile(pattern, re.I)) for name, pattern in ROLES.items()]
OTHER = "Otras funciones"


def specialty(title):
    return next((name for name, pattern in ROLE_PATTERNS if pattern.search(title)), OTHER)


CURRENCY = r"(?:USD|MXN|CHF|PEN|UYU|INR|NZD|SGD|JPY|PLN|EUR|GBP|CAD|AUD|BRL|COP|ARS|CLP|US\$|MX\$|CA\$|R\$|€|£|\$)"
CODES = {"US$": "USD", "MX$": "MXN", "CA$": "CAD", "R$": "BRL", "€": "EUR", "£": "GBP"}
AMOUNT = r"(?:\d{1,3}(?:[.,]\d{3})+|\d{1,8})(?:[.,]\d{1,2})?[kK]?"
RANGE = re.compile(
    rf"(?<![\w.,])(?P<c1>{CURRENCY})?\s*\$?\s*(?P<low>{AMOUNT})\s*(?P<c2>{CURRENCY})?"
    rf"\s*(?:[-–—]|to|hasta|and|y|a)\s*(?P<c3>{CURRENCY})?\s*\$?\s*(?P<high>{AMOUNT})"
    rf"(?!\d|[.,]\d)\s*(?P<c4>{CURRENCY})?",
    re.I,
)
PERIOD = re.compile(
    r"\b(annual(?:ly)?|year(?:ly)?|anual(?:es)?|año|annum|mensual(?:es)?|mes|month(?:ly)?|"
    r"horas?|hour(?:ly)?|hr|weekly|semana(?:l)?)\b",
    re.I,
)
PAY = re.compile(r"salary|sueldo|salario|remuneraci[oó]n|base pay|compensation|pay range|pay scale", re.I)


def amount(value):
    raw = re.sub(r"[.,](?=\d{3}(?:[.,]|$))", "", value.lower().rstrip("k"))
    return float(raw.replace(",", ".")) * (1000 if value.lower().endswith("k") else 1)


def salary(text):
    text = re.sub(r"(?i)\bpesos mexicanos\b", "MXN", text)
    text = re.sub(r"(?i)\bdólares estadounidenses\b", "USD", text)
    text = re.sub(r"(?i)\bper annum\b", "annual", text)
    ranges = set()
    for hit in RANGE.finditer(text):
        if re.search(r"(?i)\s(?:and|y)\s", hit.group()) and not re.search(
            r"(?i)\b(between|entre)\s*$", text[max(0, hit.start() - 15) : hit.start()]
        ):
            continue
        symbols = {hit[k].upper() for k in ("c1", "c2", "c3", "c4") if hit[k]}
        currencies = {CODES.get(c, c) for c in symbols if c != "$"}
        if len(currencies) != 1:
            continue
        before = text[max(0, hit.start() - 100) : hit.start()]
        after = text[hit.end() : hit.end() + 32].split(".")[0]
        after = re.sub(r"^[ /,(-]*(?:per |al |a |por )?", "", after, flags=re.I)
        if re.search(r"\b(?:OTE|on.target earnings|bonus|bono|equity|commission)\b", before[-50:] + " " + after[:6], re.I):
            continue
        if not PAY.search(before) and not PERIOD.match(after[:20]):
            continue
        low, high = amount(hit["low"]), amount(hit["high"])
        if not 0 < low <= high:
            continue
        unit = PERIOD.match(after[:20])
        previous = list(PERIOD.finditer(before[-60:]))
        unit = unit or (previous[-1] if previous else None)
        factor = None
        if unit:
            name = unit.group().lower()
            if name.startswith(("mes", "mens", "month")):
                factor = 12
            elif name.startswith(("annual", "year", "anual", "año", "annum")):
                factor = 1
        if factor and low * factor >= 1000:
            ranges.add((next(iter(currencies)), low * factor, high * factor))
    return ranges.pop() if len(ranges) == 1 else None


# Cache only derived attributes, never descriptions or applicant data.
_cache: OrderedDict[Any, Any] = OrderedDict()
_lock = Lock()


def extract(row):
    key = row["content_hash"], row["title"]
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    text = html.unescape(clean(row["description"]))
    value = (technologies(row["title"] + " " + text), salary(text))
    with _lock:
        _cache[key] = value
        if len(_cache) > 10000:
            _cache.popitem(last=False)
    return value


def month_key(index):
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def outcomes(db, now, months):
    first = now.year * 12 + now.month - months
    since = datetime(first // 12, first % 12 + 1, 1, tzinfo=UTC)
    cases = {}
    query = """SELECT a.job_id,strftime('%Y-%m',a.submitted_at) cohort,
        julianday(:now)-julianday(a.submitted_at) age,e.stage,
        (julianday(e.recorded_at)-julianday(a.submitted_at))*24 hours
        FROM applications a JOIN jobs j ON j.id=a.job_id
        LEFT JOIN application_events e ON e.job_id=a.job_id
            AND julianday(e.recorded_at) BETWEEN julianday(a.submitted_at) AND julianday(:now)
        WHERE j.status='submitted' AND julianday(a.submitted_at) BETWEEN julianday(:since) AND julianday(:now)
        ORDER BY a.job_id,julianday(e.recorded_at),e.id"""
    for row in db.execute(query, dict(now=now.isoformat(), since=since.isoformat())):
        key, age, events = cases.setdefault(row["job_id"], (row["cohort"], row["age"], []))
        if row["stage"]:
            events.append((row["stage"], row["hours"]))
    values = {month_key(i): dict(total=0, recent=0, reply=0, interview=0, offer=0, hired=0) for i in range(first, first + months)}
    for key, age, events in cases.values():
        bucket = values.get(key)
        if bucket is None:
            continue
        bucket["total"] += 1
        bucket["recent"] += int(age < MATURITY)
        hits, _, _ = conversions.milestones(events)
        for stage in ("reply", "interview", "offer", "hired"):
            bucket[stage] += int(stage in hits)
    return [{"month": k, **v} for k, v in values.items()]


def report(db, profile, days=7, mexico=False, role="", months=12, now=None):
    now = now or datetime.now(UTC)
    start = now - timedelta(days=days)
    earlier = start - timedelta(days=days)
    totals = [0, 0]
    counts = [Counter(), Counter()]
    roles = [Counter(), Counter()]
    known = set()
    if profile:
        for group in profile.skills:
            for skill in group.items:
                known.update(technologies("language " + skill))
                if re.search(r"(?i)github actions|gitlab ci|jenkins", skill):
                    known.add("CI/CD")
    previous_pay = defaultdict(list)
    pay = defaultdict(list)
    examples = defaultdict(list)
    opportunities = defaultdict(list)
    fallback = eligible = 0
    oldest = None
    seen = set()
    db.execute("BEGIN")
    query = (
        """SELECT j.id,j.title,j.content_hash,j.description,c.name company,j.remote_eligible,j.match_score,j.status,
        v.state,coalesce(julianday(j.published_at),julianday(j.first_seen_at)) stamp,julianday(j.published_at) published_at
        FROM jobs j JOIN companies c ON c.id=j.company_id LEFT JOIN vacancy_checks v ON v.job_id=j.id
        WHERE """
        + VISIBLE
        + """ AND stamp>julianday(?) AND stamp<=julianday(?)
        ORDER BY j.match_score DESC,j.id"""
    )
    split = db.execute("SELECT julianday(?)", (start.isoformat(),)).fetchone()[0]
    for row in db.execute(query, (earlier.isoformat(), now.isoformat())):
        if row["content_hash"] in seen:
            continue
        seen.add(row["content_hash"])
        mx = row["remote_eligible"] in ("confirmed", "likely")
        if mexico and not mx:
            continue
        index = int(row["stamp"] <= split)
        category = specialty(row["title"])
        roles[index][category] += 1
        if role and role != category:
            continue
        totals[index] += 1
        if oldest is None or oldest > row["stamp"]:
            oldest = row["stamp"]
        skills, band = extract(row)
        counts[index].update(skills)
        if index:
            if band:
                previous_pay[band[0]].append((band[1] + band[2]) / 2)
            continue
        fallback += int(not row["published_at"])
        eligible += int(mx)
        if band:
            code, low, high = band
            pay[code].append((low, high))
            if len(examples[code]) < 3:
                examples[code].append(dict(id=row["id"], company=row["company"], title=row["title"], low=low, high=high))
        if (
            profile
            and mx
            and row["status"] in ("scored", "ready_for_review")
            and row["state"] in (None, "unknown", "active")
            and (row["match_score"] or 0) >= 55
        ):
            for skill in skills - known:
                opportunities[skill].append(
                    dict(
                        id=row["id"],
                        company=row["company"],
                        title=row["title"],
                        score=row["match_score"],
                        verified=row["state"] == "active",
                    )
                )

    def trends(pair, bases):
        rows = []
        for key in sorted(pair[0].keys() | pair[1].keys()):
            n, prior = pair[0][key], pair[1][key]
            share = 100 * n / bases[0] if bases[0] else None
            delta = share - 100 * prior / bases[1] if bases[0] and bases[1] else None
            rows.append(dict(name=key, count=n, previous=prior, share=share, delta=delta))
        return sorted(rows, key=lambda r: (-r["count"], -r["previous"]))

    salary_rows = [
        dict(
            currency=code,
            n=len(pairs),
            examples=examples[code],
            low=median(a for a, b in pairs),
            high=median(b for a, b in pairs),
            mid=median((a + b) / 2 for a, b in pairs),
        )
        for code, pairs in sorted(pay.items())
    ]
    for item in salary_rows:
        old = previous_pay[item["currency"]]
        item["prior_n"] = len(old)
        item["prior_mid"] = median(old) if old else None
        item["delta_pct"] = 100 * (item["mid"] / median(old) - 1) if min(len(old), item["n"]) >= 5 else None
    suggestions = sorted(
        (dict(name=k, count=len(v), examples=v[:3]) for k, v in opportunities.items()),
        key=lambda r: (-r["count"], -r["examples"][0]["score"], r["name"]),
    )
    return dict(
        days=days,
        as_of=now.date(),
        start=start.date(),
        earlier=earlier.date(),
        total=totals[0],
        previous=totals[1],
        fallback=fallback,
        eligible=eligible,
        oldest=db.execute("SELECT date(?)", (oldest,)).fetchone()[0],
        limited=oldest is None or oldest > split - days + 1,
        roles=trends(roles, [sum(c.values()) for c in roles]),
        technologies=trends(counts, totals),
        salaries=salary_rows,
        profile=bool(profile),
        recommendations=suggestions[:8],
        outcomes=outcomes(db, now, months),
    )
