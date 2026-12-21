"""Read-only projections for assistants. Never serialize an entire database row."""

import json
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from functools import wraps
from typing import Annotated, Any, Literal

from pydantic import Field

from backend import evaluation, favorites, intelligence, learning
from backend.job_queries import VISIBLE
from backend.pipeline.assessment import current_revision, outdated, priority
from backend.pipeline.ghost_filter import clean
from backend.pipeline.privacy import redact
from backend.settings import settings

Limit = Annotated[int, Field(ge=1, le=20)]
JobId = Annotated[int, Field(ge=1, le=9223372036854775807)]
Status = Literal["open", "all", "new", "scored", "ready_for_review", "submitted", "skipped", "rejected_filter"]
SUMMARY = (
    """SELECT j.id,j.title,c.name company,c.ats,j.location,j.status,j.match_score,
    j.remote_eligible,j.first_seen_at,j.published_at,j.llm_rationale_json,
    coalesce(v.state,'unknown') availability
    FROM jobs j JOIN companies c ON c.id=j.company_id
    LEFT JOIN vacancy_checks v ON v.job_id=j.id WHERE """
    + VISIBLE
)


@contextmanager
def reader():
    uri = settings.database_path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.create_function("fold", 1, str.casefold)
        db.execute("BEGIN")
        yield db


class LocalDataError(ValueError):
    """Sanitized local-data error safe to share with the MCP client."""


def safe(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            # Keep local paths and raw data out of tool failures.
            raise LocalDataError("Datos locales no disponibles. Verifica la base y su versión en Search Chamba.") from None

    return wrapper


def text(value, size=120):
    value = redact(clean(str(value or "")[:2048]))
    value = re.sub(r"(?i)(?:bearer\s+|(?:api[_ -]?key|token|password|secret)\s*[:=]\s*)\S+|[\w-]{32,}", "[omitido]", value)
    return value[:size]


def describe(row, detail=False, revision=None):
    raw = json.loads(row["llm_rationale_json"] or "{}")
    job = dict(row)
    score = job["match_score"]
    rank = priority(job, raw, settings.min_match_score, revision=revision) if score is not None else {}
    result = {k: text(job[k]) for k in ("title", "company", "ats", "location", "status", "availability")}
    result.update(
        id=job["id"],
        score=score,
        **{
            k: rank.get(k)
            for k in (
                "initial_fit_score",
                "verified_coverage",
                "evidence_adjusted_fit",
                "document_quality_score",
                "historical_verified_coverage",
                "historical_evidence_adjusted_fit",
            )
        },
        remote=text(job["remote_eligible"]) or None,
        published_at=text(job["published_at"]) or None,
        first_seen_at=text(job["first_seen_at"]),
        decision=rank.get("decision"),
        priority=rank.get("priority"),
        needs_reevaluation=bool(rank.get("needs_reevaluation")),
    )
    if detail:
        requirements = raw.get("requirements") or []
        result.update(
            coverage=rank.get("coverage"),
            threshold=settings.min_match_score,
            freshness=rank.get("freshness"),
            track=text(raw.get("track")),
            requirements=[
                dict(
                    {k: text(r.get(k)) for k in ("name", "kind", "status", "evidence_relation")},
                    manual_override=bool(r.get("manual_override")),
                )
                for r in requirements[:20]
            ],
            requirement_count=len(requirements),
            pending=[text(x) for x in rank.get("pending", [])[:8]],
            blockers=[text(x) for x in rank.get("blockers", [])[:8]],
        )
    return result


def lookup(db, job_id):
    row = db.execute(SUMMARY + " AND j.id=?", (job_id,)).fetchone()
    if not row:
        raise LookupError("La vacante no está disponible en la cola.")
    return row


@safe
def search_jobs(
    query: Annotated[str, Field(max_length=100)] = "",
    status: Status = "open",
    minimum_score: Annotated[int, Field(ge=0, le=100)] = 0,
    last_hours: Annotated[int, Field(ge=0, le=8760)] = 0,
    limit: Limit = 10,
    offset: Annotated[int, Field(ge=0, le=100000)] = 0,
    saved_only: bool = False,
) -> dict[str, Any]:
    """Busca puestos o empresas. Por defecto solo vacantes abiertas. last_hours=0 omite el filtro de tiempo."""
    sql = SUMMARY
    args: list[Any] = []
    if query.strip():
        sql += " AND instr(fold(j.title||' '||c.name),?)>0"
        args.append(query.strip().casefold())
    if status == "open":
        sql += " AND j.status IN ('new','scored','ready_for_review') AND coalesce(v.state,'unknown') NOT IN ('expired','closed')"
    elif status != "all":
        sql += " AND j.status=?"
        args.append(status)
    if minimum_score:
        sql += " AND j.match_score>=?"
        args.append(minimum_score)
    if last_hours:
        sql += " AND coalesce(julianday(j.published_at),julianday(j.first_seen_at)) BETWEEN julianday(?) AND julianday(?)"
        now = datetime.now(UTC)
        args.extend([(now - timedelta(hours=last_hours)).isoformat(), now.isoformat()])
    with reader() as db:
        if saved_only:
            if not favorites.available(db):
                return dict(items=[], next_offset=None)
            sql += " AND j.id IN (SELECT job_id FROM mcp_saved_jobs)"
        sql += " ORDER BY j.match_score DESC,j.first_seen_at DESC,j.id LIMIT ? OFFSET ?"
        rows = db.execute(sql, (*args, limit + 1, offset)).fetchall()
        revision = current_revision()
        return dict(items=[describe(r, revision=revision) for r in rows[:limit]], next_offset=offset + limit if len(rows) > limit else None)


@safe
def get_job_details(job_id: JobId) -> dict[str, Any]:
    """Consulta los datos de una vacante y sus requisitos evaluados sin acceder al CV ni a notas privadas."""
    with reader() as db:
        result = describe(lookup(db, job_id), True, current_revision())
        if result["status"] == "submitted":
            row = db.execute("SELECT id,stage FROM application_events WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
            result.update(application_revision=row[0] if row else 0, application_stage=row[1] if row else "submitted")
        return result


@safe
def get_daily_priorities(limit: Limit = 5) -> dict[str, Any]:
    """Prioridad base de vacantes evaluadas vigentes. Distingue las que exigen revisión. Sin ajustes de estrategia."""
    sql = (
        SUMMARY
        + """ AND j.status IN ('scored','ready_for_review') AND j.match_score>=?
        AND coalesce(v.state,'unknown') NOT IN ('closed','expired')"""
    )
    with reader() as db:
        items = []
        revision = current_revision()
        for row in db.execute(sql, (settings.visible_score,)):
            job = describe(row, revision=revision)
            if job["decision"] == "blocked":
                continue
            job["review_required"] = job["availability"] != "active" or job["decision"] != "clear"
            items.append(job)
    items.sort(key=lambda j: (j["review_required"], j["status"] != "ready_for_review", -(j["priority"] or 0), -j["score"], j["id"]))
    return dict(items=items[:limit], total=len(items))


@safe
def explain_match(job_id: JobId) -> dict[str, Any]:
    """Explica puntuación, cobertura, restricciones y contribución de los componentes del ranking."""
    with reader() as db:
        row = lookup(db, job_id)
        item = describe(row, True, current_revision())
        raw = json.loads(row["llm_rationale_json"] or "{}")
        item["components"] = {
            k: raw[k]
            for k in ("core_stack_match", "domain_and_systems_match", "seniority_and_scope_fit", "nice_to_have_and_bonus")
            if type(raw.get(k)) is int
        }
        item["weights"] = {"score": 0.7, "coverage": 0.2, "max_freshness": 10}
        return item


@safe
def compare_jobs(job_ids: Annotated[list[JobId], Field(min_length=2, max_length=5)]) -> dict[str, Any]:
    """Compara de dos a cinco vacantes distintas por ID, requisitos, elegibilidad y prioridad."""
    if len(set(job_ids)) != len(job_ids):
        raise LookupError("Selecciona vacantes distintas.")
    with reader() as db:
        revision = current_revision()
        return dict(items=[describe(lookup(db, key), True, revision) for key in job_ids])


@safe
def get_skill_gaps(minimum_score: Annotated[int, Field(ge=0, le=100)] = 55, limit: Limit = 10) -> dict[str, Any]:
    """Agrupa brechas técnicas con cita verificada en vacantes activas compatibles. Desconocido no equivale a faltante."""
    gaps: Counter[tuple[Any, Any]] = Counter()
    with reader() as db:
        revision = current_revision()
        for row in db.execute(
            SUMMARY
            + """ AND j.status IN ('scored','ready_for_review')
                AND v.state='active' AND j.remote_eligible IN ('confirmed','likely') AND j.match_score>=?""",
            (minimum_score,),
        ):
            unique = set()
            analysis = json.loads(row["llm_rationale_json"] or "{}")
            if revision is None or outdated(analysis, revision):
                continue
            for r in analysis.get("requirements") or []:
                if (
                    r.get("kind") != "contract"
                    and r.get("quote_verified") is True
                    and r.get("quote")
                    and r.get("status") in ("missing", "unknown")
                ):
                    unique.add((text(r.get("name")).casefold(), r["status"]))
            gaps.update(unique)
    return dict(items=[dict(skill=k[0], status=k[1], jobs=n) for k, n in gaps.most_common(limit)])


@safe
def get_application_stats(days: Annotated[int, Field(ge=0, le=3650)] = 180) -> dict[str, Any]:
    """Devuelve totales de seguimiento y resultados maduros. days=0 incluye todo el historial."""
    with reader() as db:
        report = learning.report(db, days)
        return {k: report[k] for k in ("days", "maturity", "overall", "recent", "withdrawn")}


@safe
def get_source_performance() -> dict[str, Any]:
    """Compara fuentes por volumen, elegibilidad remota, postulaciones, entrevistas, ofertas y gasto de IA."""
    with reader() as db:
        return dict(minimum=learning.MIN_GROUP, sources=[dict(r, ats=text(r["ats"])) for r in intelligence.sources(db)])


@safe
def find_duplicates(limit: Limit = 10) -> dict[str, Any]:
    """Busca pares similares para revisión sin fusionar ni modificar registros."""
    with reader() as db:
        result = intelligence.duplicates(db, limit)
        for pair in result["pairs"]:
            pair["company"] = text(pair["company"])
            for side in ("left", "right"):
                posting = pair[side]
                pair[side] = dict(id=posting["id"], **{k: text(posting[k]) for k in ("title", "ats", "location")})
        return result


@safe
def get_calibration_report(dataset: Literal["technical", "field", "validation"] = "technical") -> dict[str, Any]:
    """Métricas agregadas de etiquetas humanas de la muestra técnica, ampliada o independiente."""
    if dataset == "validation":
        with reader() as db:
            rows = db.execute("SELECT job_id,label,prediction FROM calibration_cases WHERE dataset='validation'").fetchall()
            labels = {str(i): bool(label) for i, label, _ in rows if label is not None}
            scores = {str(i): score for i, _, score in rows}
    else:
        root = evaluation.folder()
        if dataset == "field":
            root = root / "field"
        if not (root / "labels.json").exists():
            return dict(dataset=dataset, available=False)
        labels = {key: v["fit"] for key, v in evaluation.load(root / "labels.json").items() if v["source"] == "human"}
        scores = evaluation.load(root / "historical.json")["scores"]
    metrics = evaluation.metrics(labels, scores, settings.min_match_score)
    for k in ("fp", "fn"):
        metrics[k] = len(metrics[k])
    return dict(
        dataset=dataset,
        available=bool(scores),
        total=len(scores),
        threshold=settings.min_match_score,
        metrics=metrics,
        suggestion=None if dataset == "validation" else intelligence.calibrate(labels, scores, settings.min_match_score),
    )


TOOLS = (
    search_jobs,
    get_job_details,
    get_daily_priorities,
    explain_match,
    compare_jobs,
    get_skill_gaps,
    get_application_stats,
    get_source_performance,
    find_duplicates,
    get_calibration_report,
)
