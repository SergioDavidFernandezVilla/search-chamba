"""Local ATS diagnostics, independent of hiring outcomes and any proprietary parser."""

import json
import re
from collections import defaultdict
from statistics import median
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from backend.conversions import interval, milestones
from backend.learning import MATURITY, MIN_GROUP
from backend.pipeline.semantics import normalize

PROVIDERS = {
    "Greenhouse": (("greenhouse.io", "greenhouse.com"), "Comprueba contacto y preguntas obligatorias antes de enviar."),
    "Lever": (("lever.co",), "Revisa términos literales en experiencia y competencias."),
    "Ashby": (("ashbyhq.com",), "Contrasta cada criterio con un logro y revisa el formulario."),
    "Workday": (("myworkdayjobs.com", "myworkdaysite.com"), "Revisa la importación de puestos, empresas y fechas."),
    "SmartRecruiters": (("smartrecruiters.com",), "Comprueba la ficha importada y los campos requeridos."),
    "iCIMS": (("icims.com",), "Revisa encabezados y experiencia en la vista importada."),
    "Workable": (("workable.com",), "Comprueba los campos importados y las preguntas obligatorias."),
    "Recruitee": (("recruitee.com",), "Verifica enlaces y respuestas del formulario antes de enviar."),
    "Teamtailor": (("teamtailor.com",), "Revisa perfil importado, idioma y preguntas de filtrado."),
    "Pinpoint": (("pinpointhq.com",), "Comprueba adjunto, datos de contacto y preguntas del portal."),
    "BambooHR": (("bamboohr.com",), "Revisa experiencia y fechas en el formulario de postulación."),
    "Rippling": (("rippling.com",), "Verifica los campos extraídos y preguntas eliminatorias."),
    "Dover": (("dover.com",), "Contrasta el CV con las preguntas específicas del rol."),
    "Gem": (("gem.com",), "Revisa enlaces públicos y preguntas obligatorias."),
    "BreezyHR": (("breezy.hr",), "Verifica la extracción de puestos y datos de contacto."),
    "JazzHR": (("applytojob.com",), "Comprueba experiencia y formación importadas."),
    "Taleo": (("taleo.net",), "Usa formato limpio y revisa cada empleo y fecha importados."),
    "SuccessFactors": (("successfactors.com", "successfactors.eu"), "Revisa títulos, fechas y campos obligatorios."),
    "Jobvite": (("jobvite.com",), "Comprueba la lectura de habilidades y experiencia."),
}
DEFAULT = {"technical": 25, "semantic": 25, "experience": 15, "education": 10, "readability": 10, "people": 5, "bonus": 5, "writing": 5}


def destination(url):
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        host = ""
    for name, (domains, hint) in PROVIDERS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return name, hint
    return None, "Confirma el portal final y revisa manualmente el formulario."


class PublicQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(
        min_length=1, max_length=250, description="Solo pregunta pública. Nunca incluyas respuestas ni información personal."
    )
    required: bool


class PublicForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: str = Field(pattern=r"^[a-zA-Z0-9.-]{2,180}$", description="Dominio observado del formulario final, sin ruta ni parámetros.")
    questions: list[PublicQuestion] = Field(max_length=100)


def screening_flags(description):
    """Signals for manual verification only. Never infer the candidate's legal status."""
    rules = {
        "Autorización laboral": r"authorized to work|work authori[sz]ation|right to work|permiso de trabajo",
        "Sin patrocinio de visa": r"(?:no|not|cannot|unable to|without).{0,35}sponsor|no (?:ofrecemos|hay) patrocinio",
        "Residencia obligatoria": r"must (?:reside|live|be (?:based|located)) in|solo residentes|debe residir",
        "Presencia obligatoria": r"(?:required|mandatory) (?:on.?site|in.office)|presencial obligatori|must (?:work|be) on.?site",
        "Habilitación de seguridad": r"(?:active|must hold|require[sd]?).{0,24}security clearance",
        "Ciudadanía": r"citizens? only|citizenship required|must be (?:a )?.{0,12}citizen",
    }
    body = normalize(description or "")
    return [label for label, pattern in rules.items() if re.search(pattern, body)]


def screening(db, job, analysis, form=None):
    provider, hint = destination(job["url"])
    row = db.execute(
        "SELECT questions_json FROM form_inventory WHERE job_id=? AND content_hash=?", (job["id"], job["content_hash"])
    ).fetchone()
    inventory = json.loads(row[0]) if row else {}
    if form:
        provider, hint = destination("https://" + form.host)
        inventory = {i: dict(required=q.required, risk=risk(q.label)) for i, q in enumerate(form.questions)}
    blockers = [r["name"] for r in analysis["requirements"] if r["kind"] == "contract" and not r.get("reviewed_at")]
    return dict(
        provider=provider,
        checklist={
            "Greenhouse": ["contact", "roles", "education"],
            "Workday": ["company", "role", "dates", "attribution"],
            "Lever": ["skills", "attribution", "projects"],
            "Ashby": ["attribution", "projects", "skills"],
            "SmartRecruiters": ["contact", "company", "dates"],
            "iCIMS": ["contact", "roles", "education", "skills"],
        }.get(provider, ["contact", "roles", "skills", "education", "projects"]),
        hint=hint,
        required=sum(bool(v.get("required")) for v in inventory.values())
        if (form and form.questions) or (not form and inventory)
        else None,
        source="public" if form else "professional" if row else "listing",
        restrictions=blockers,
        flags=screening_flags(job.get("description")),
        required_risks=sorted({v["risk"] for v in inventory.values() if v.get("required") and v.get("risk")}),
        geography=analysis.get("remote_eligible", "uncertain"),
        risks=sorted({v["risk"] for v in inventory.values() if v.get("risk")}),
    )


def risk(prompt):
    for label, pattern in (
        ("Permiso de trabajo", r"sponsor|work authori|visa\b|permiso de trabajo"),
        ("Residencia", r"located|based in|resid|relocal|relocat|ubicacion"),
        ("Disponibilidad", r"availability|start date|disponibilidad|horario|time zone"),
        ("Formación", r"degree|gpa|diploma|licenciatura|promedio"),
        ("Experiencia", r"years|anos de experiencia"),
        ("Idioma", r"fluen|language|idioma|ingles"),
    ):
        if re.search(pattern, normalize(prompt)):
            return label
    return None


def category(r):
    q = normalize(r.get("quote", "") + " " + r["name"])
    if r["kind"] != "mandatory":
        return "bonus"
    if re.search(r"licenciatura|degree|bachelor|b\.s\.|promedio|gpa|education|graduat|maestria", q):
        return "education"
    if re.search(
        r"comunicacion|communication|collaborat|colaboracion|teamwork|liderazgo|leadership|mentoring|learn, grow|apoyo a otros", q
    ):
        return "people"
    if re.search(
        r"years|anos|seniority|senior experience|track record|responsibilit|shipping|entrega|experiencia|industry experience|solving hard problems",
        q,
    ):
        return "experience"
    return "technical"


def questions(requirements):
    prompts = {
        "education": "¿Qué formación o promedio documentado aplica?",
        "experience": "¿Qué entregaste, en qué puesto y en qué fechas?",
        "people": "¿Con quién trabajaste, qué explicaste o documentaste y qué resultado hubo?",
        "technical": "¿Dónde utilizaste esta tecnología y con qué resultado?",
    }
    return [
        dict(requirement=r["name"], prompt=prompts[category(r)])
        for r in requirements
        if r["kind"] == "mandatory" and r["status"] not in ("met", "equivalent")
    ]


FIT_WEIGHTS = dict(mandatory=30, literal=15, concepts=10, experience=15, projects=10, writing=10, title=5, preferred=5)


def competitiveness(report, writing):
    ats = report["ats"]
    kw = ats["keywords"]
    core = [r for r in report["requirements"] if r["kind"] == "mandatory"]
    projects = set(report.get("project_bullets", []))

    def ratio(rows, match=lambda r: r["state"] == "included"):
        return round(100 * sum(bool(match(r)) for r in rows) / len(rows)) if rows else None

    # Use only evidence shown for the same requirement. Missing dimensions have no weight.
    technical = [r for r in core if r["category"] == "technical"]
    values = dict(
        mandatory=ratio(core),
        literal=None if kw["low_confidence"] else kw["percent"],
        concepts=None if kw["low_confidence"] else kw.get("conceptual_percent"),
        experience=ratio([r for r in core if r["category"] == "experience"]),
        projects=ratio(technical, lambda r: projects.intersection(r["evidence_ids"])) if projects else None,
        writing=writing,
        title=(ats.get("title_match") or {}).get("percent"),
        preferred=ratio([r for r in report["requirements"] if r["kind"] == "preferred"]),
    )
    active = {k: FIT_WEIGHTS[k] for k, value in values.items() if value is not None and k != "projects"}
    score = round(sum(values[k] * weight for k, weight in active.items()) / sum(active.values())) if core else None
    return dict(
        score=score,
        components=values,
        weights=active,
        provisional=kw["low_confidence"] or not core,
        missing=sum(r["state"] != "included" for r in core),
        total=len(core),
    )


def diagnose(report, analysis, draft, lines, weights=None):
    ats = report["ats"]
    groups = defaultdict(list)
    evaluated = [r for r in analysis["requirements"] if r["kind"] != "contract"]
    for row, req in zip(report["requirements"], evaluated, strict=True):
        group = category(req)
        groups[group].append(row["state"] == "included")
        row["category"] = group
        row["source"] = row.get("relation") or req.get("evidence_relation", "")
        row["match"] = (
            "equivalent"
            if row["state"] == "included" and (row.get("equivalent") or req["status"] == "equivalent")
            else "partial"
            if row.get("transfer") or row["source"] == "partial"
            else "missing"
            if req["status"] == "missing"
            else row["state"]
        )
        if row.get("transfer"):
            row["reason"] = row["transfer"]["topic"] + ". " + row["transfer"]["limit"]
        if not row.get("reason") and req["status"] == "unknown":
            row["reason"] = req.get("explanation", "")
        if not row.get("reason") and row["state"] == "included":
            row["reason"] = req.get("explanation", "")
    report["not_applicable"] = analysis.get("not_applicable", [])
    rubric = dict(DEFAULT)
    if weights:
        if set(weights) != set(DEFAULT) or sum(weights.values()) != 100 or any(type(v) is not int or v < 1 for v in weights.values()):
            raise LookupError("Los ocho pesos deben ser enteros positivos y sumar 100.")
        rubric.update(weights)
    kw = ats["keywords"]
    writing = [
        len(draft.summary.split()) <= 65,
        len(draft.headline) <= 80,
        all(len(text.split()) <= 45 for _, text in lines),
        all(len(text.split()) >= 5 for _, text in lines),
    ]
    values = {k: round(100 * sum(v) / len(v)) for k, v in groups.items()}
    values.update(semantic=report["percent"], readability=ats["readability"], writing=round(100 * sum(writing) / len(writing)))
    if kw["percent"] is not None and not kw.get("low_confidence"):
        values["technical"] = kw["percent"]
    technical_provisional = False
    if "writing" in ats:
        w = ats["writing"]
        writing.extend([not w["weak"], not w["repeated"], not w["long"], bool(w["measured"])])
        # Score presentation only. Fit is measured separately against all requirements.
        # Group breakdowns remain available on individual requirements.
        values = dict(writing=round(100 * sum(writing) / len(writing)), semantic=report["supported_percent"])
        quotes_ok = not kw.get("quote_uncertain", kw["low_confidence"])
        if kw["supported_total"] >= 3 and quotes_ok:
            values["technical"] = round(100 * kw["supported_found"] / kw["supported_total"])
            technical_provisional = bool(kw.get("review"))
        included = [r for r in report["requirements"] if r["kind"] == "mandatory" and r["state"] == "included" and r["evidence_ids"]]
        eligible = [r for r in included if set(r["evidence_ids"]) & set(report["bullet_ids"])]
        if eligible:
            values["experience"] = min(100, round(100 * ats["top_evidence"] / len(eligible)))
    active = {k: v for k, v in values.items() if v is not None}
    points = sum(rubric[k] * v for k, v in active.items())
    return dict(
        version=7 if "writing" in ats else 3,
        fit=competitiveness(report, values["writing"]),
        components=values,
        weights=rubric,
        effective_weights={k: round(100 * rubric[k] / sum(rubric[n] for n in active), 1) for k in active},
        quality=round(points / sum(rubric[k] for k in active), 1),
        technical_provisional=technical_provisional,
        questions=questions([r for r, row in zip(evaluated, report["requirements"]) if row["state"] != "included"]),
        writing_checks=writing,
        review_needed=not ats.get("document_pass", ats["order"])
        or bool(kw.get("review"))
        or any(r["kind"] == "mandatory" and r["state"] != "included" for r in report["requirements"]),
    )


def compare_bands(bands):
    """Compare with other bands of the same version, excluding the focal sample."""
    for row in bands:
        others = [b for b in bands if b["version"] == row["version"] and b["band"] != row["band"]]
        n = sum(b["n"] for b in others)
        row["needed"] = max(0, MIN_GROUP - row["n"])
        row["comparison_n"] = n
        row["difference_pp"] = None
        if n >= MIN_GROUP and not row["needed"]:
            baseline = sum(b["interviews"] for b in others) / n
            row["difference_pp"] = round(100 * (row["interviews"] / row["n"] - baseline), 1)


def mapping(value):
    return value if isinstance(value, dict) else {}


def percentage(value):
    return value if type(value) in (int, float) and 0 <= value <= 100 else None


def outcomes(db):
    rows = db.execute(
        """SELECT v.job_id,r.report,a.format,e.stage,(julianday(e.recorded_at)-julianday(b.submitted_at))*24 hours,v.track,
             j.company_id,julianday(b.submitted_at)-julianday(j.published_at)
      FROM ats_outcomes a JOIN applications b ON b.job_id=a.job_id
      JOIN jobs j ON j.id=a.job_id
      JOIN cv_versions v ON v.id=a.version_id AND v.job_id=a.job_id JOIN tailored_cv_reports r ON r.version_id=v.id
      LEFT JOIN application_events e ON e.job_id=b.job_id AND julianday(e.recorded_at)>=julianday(b.submitted_at)
      WHERE julianday('now')-julianday(b.submitted_at)>=? ORDER BY b.job_id,julianday(e.recorded_at),e.id""",
        (MATURITY,),
    )
    jobs = {}
    segments = {}
    fit_bands = {}
    for key, raw, fmt, stage, hours, track, company, age in rows:
        if key not in jobs:
            try:
                report = json.loads(raw or "{}")
            except json.JSONDecodeError:
                continue
            if not isinstance(report, dict):
                continue
            diagnosis = report.get("diagnosis")
            if not isinstance(diagnosis, dict):
                continue
            score = diagnosis.get("quality")
            if type(score) not in (int, float) or not 0 <= score <= 100:
                continue
            version = diagnosis.get("version", 3)
            if type(version) is not int:
                continue
            provider = mapping(report.get("screening")).get("provider")
            name = provider if isinstance(provider, str) and provider else "Sin confirmar"
            fit = percentage(report.get("percent"))
            ats = mapping(report.get("ats"))
            kw = mapping(ats.get("keywords"))
            kw_pct = percentage(kw.get("percent"))
            index = mapping(diagnosis.get("fit"))
            value = percentage(index.get("score"))
            if value is not None and not index.get("provisional"):
                band = next(
                    (label for floor, label in [(90, "90–100"), (80, "80–89"), (70, "70–79"), (60, "60–69"), (0, "<60")] if value >= floor)
                )
                fit_bands[key] = (version, band)
            placement = mapping(ats.get("placement"))
            locations = mapping(placement.get("counts"))
            words = ats.get("summary_words")
            if type(words) is not int or words < 0:
                words = None
            projects = report.get("project_ids")
            if not isinstance(projects, list) or not all(isinstance(p, str) for p in projects):
                projects = []
            language = report.get("language")
            segments[key] = {
                "Resumen": None if words is None else "Hasta 45 palabras" if words <= 45 else "Más de 45 palabras",
                "Ubicación de evidencia": None
                if not placement.get("total") or not all(type(locations.get(k, 0)) is int for k in ("experience", "projects"))
                else (
                    "Experiencia"
                    if locations.get("experience", 0) > locations.get("projects", 0)
                    else "Proyectos"
                    if locations.get("projects", 0) > locations.get("experience", 0)
                    else "Equilibrada"
                ),
                "Vocabulario": None if kw.get("low_confidence", True) else "Con equivalencias" if kw.get("reformulate") else "Literal",
                "Especialidad": track or "general",
                "Empresa": str(company),
                "Formato": fmt,
                "Proveedor": name,
                "Estrategia": report.get("strategy"),
                "Idioma": language.upper() if isinstance(language, str) else None,
                "Palabras clave": None if kw_pct is None else "90–100 %" if kw_pct >= 90 else "70–89 %" if kw_pct >= 70 else "<70 %",
                "Solo habilidades": "Sí" if kw.get("skills_only") else "No" if "skills_only" in kw else None,
                "Proyectos": " + ".join(projects),
                "Antigüedad": None if age is None or age < 0 else "Hasta 7 días" if age <= 7 else "Más de 7 días",
                "Cobertura": None if fit is None else "80–100 %" if fit >= 80 else "50–79 %" if fit >= 50 else "<50 %",
            }
            jobs[key] = (
                (
                    name,
                    fmt,
                    "95+" if score >= 95 else "80–94" if score >= 80 else "<80",
                    track or "general",
                    version,
                ),
                [],
            )
        if stage:
            jobs[key][1].append((stage, hours))
    groups = defaultdict(list)
    samples = defaultdict(list)
    calibration = defaultdict(list)
    for key, (group, events) in jobs.items():
        outcome = milestones(events)
        if key in fit_bands:
            calibration[fit_bands[key]].append(outcome[0])
        stages = {stage for stage, _ in events}
        rej_hours = [h for stage, h in events if stage == "rejected" and h is not None and h >= 0]
        fast_rej = bool(
            rej_hours and min(rej_hours) <= 72 and not (stages & {"screen", "technical", "final", "interview", "offer", "hired"})
        )
        groups[group].append((*outcome, fast_rej))
        for dimension, label in segments[key].items():
            if isinstance(label, str) and label:
                samples[(dimension, label, group[-1])].append(bool({"interview", "offer"}.intersection(outcome[0])))
    result = []
    for (name, fmt, band, track, version), items in groups.items():
        n = len(items)
        successes = sum("interview" in x[0] or "offer" in x[0] for x in items)
        delays = [x[2] for x in items if x[2] is not None]
        result.append(
            dict(
                provider=name,
                track=track,
                version=version,
                observed_percent=round(100 * successes / n, 1) if n >= MIN_GROUP else None,
                format=fmt,
                band=band,
                n=n,
                interviews=successes,
                rejected=sum("rejected" in x[0] for x in items),
                fast_rejected=sum(bool(x[-1]) for x in items),
                response_hours=round(median(delays), 1) if delays else None,
                interval=interval(successes, n) if n >= MIN_GROUP else None,
            )
        )
    observations = [
        dict(
            dimension=d,
            label=label,
            version=version,
            n=len(flags),
            interviews=sum(flags),
            rate=round(100 * sum(flags) / len(flags), 1),
            interval=interval(sum(flags), len(flags)),
        )
        for (d, label, version), flags in samples.items()
        if len(flags) >= MIN_GROUP
    ]
    bands = []
    for (version, band), items in sorted(calibration.items()):
        n = len(items)
        selected = sum(bool({"interview", "offer"}.intersection(x)) for x in items)
        rejected = sum("rejected" in x for x in items)
        bands.append(
            dict(
                version=version,
                band=band,
                n=n,
                interviews=selected,
                rejected=rejected,
                rate=round(100 * selected / n, 1) if n >= MIN_GROUP else None,
                rejection_rate=round(100 * rejected / n, 1) if n >= MIN_GROUP else None,
                interval=interval(selected, n) if n >= MIN_GROUP else None,
            )
        )
    compare_bands(bands)
    learning = []
    for (dimension, label, version), flags in samples.items():
        if dimension not in {"Estrategia", "Formato", "Resumen", "Vocabulario", "Ubicación de evidencia", "Proveedor"}:
            continue
        other = [
            x for (d, other_label, v), items in samples.items() if d == dimension and v == version and other_label != label for x in items
        ]
        if min(len(flags), len(other)) < MIN_GROUP:
            continue
        current = interval(sum(flags), len(flags))
        baseline = interval(sum(other), len(other))
        learning.append(
            dict(
                dimension=dimension,
                label=label,
                version=version,
                n=len(flags),
                comparison_n=len(other),
                delta=round(100 * (sum(flags) / len(flags) - sum(other) / len(other)), 1),
                signal="higher" if current[0] > baseline[1] else "lower" if current[1] < baseline[0] else "uncertain",
            )
        )
    return dict(groups=result, observations=observations, calibration=bands, learning=learning, minimum=MIN_GROUP, days=MATURITY)
