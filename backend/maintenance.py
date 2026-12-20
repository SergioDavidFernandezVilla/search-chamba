"""Version checks, non-destructive vacancy probes and bounded scoring batches."""

import asyncio
import hashlib
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from xml.etree.ElementTree import ParseError

import httpx
from fastapi import HTTPException

from backend import ai_usage, migrations, vacancies
from backend.ai_usage import reserve as reserve
from backend.ats import Board, Poller
from backend.dynamic import fingerprint
from backend.pipeline import final_review, review
from backend.pipeline.assessment import outdated
from backend.profile import load_profile
from backend.settings import settings


def needs_score(raw, profile):
    return outdated(raw) or raw.get("profile_revision") != fingerprint(profile)


CANDIDATES = """SELECT j.*,c.name company,c.ats,c.board_token,c.active,a.resume_pdf_path,
    coalesce(v.state,'unknown') availability,v.checked_at,v.cause,
    EXISTS(SELECT 1 FROM jobs s WHERE s.duplicate_of=j.id AND s.status='submitted') sent_copy
    FROM jobs j JOIN companies c ON c.id=j.company_id
    LEFT JOIN applications a ON a.job_id=j.id LEFT JOIN vacancy_checks v ON v.job_id=j.id
    WHERE j.status IN ('new','scored','ready_for_review')"""
PENDING = CANDIDATES + " AND j.status <> 'new'"


def revision(row):
    return review.revision(row["content_hash"] + ":" + row["status"], row["llm_rationale_json"])


def editable(row):
    return bool(row["active"] and not row["duplicate_of"] and not row["sent_copy"] and row["availability"] not in ("closed", "expired"))


def fresh(row):
    if row["availability"] != "active" or not row["checked_at"]:
        return False
    return 0 <= (datetime.now(UTC) - datetime.fromisoformat(row["checked_at"])).total_seconds() < 86400


def diagnostics(db):
    db.execute("BEGIN")
    issues = []
    counts = Counter()
    profile = None
    baseline = None
    for row in db.execute(PENDING + " ORDER BY a.resume_pdf_path IS NOT NULL DESC, j.match_score DESC,j.id"):
        raw = json.loads(row["llm_rationale_json"] or "{}")
        old = outdated(raw)
        change = None
        if not old:
            profile = profile or load_profile()
            baseline = baseline or fingerprint(profile)
            if raw.get("profile_revision") != baseline:
                change = "changed" if raw.get("profile_revision") else "untracked"
                counts[change] += 1
        mexico = row["remote_eligible"] in ("confirmed", "likely")
        errors = []
        if row["status"] == "ready_for_review":
            profile = profile or load_profile()
            errors = final_review.inspect(db, row["id"], settings.resumes_output_dir, profile, settings.min_match_score)["errors"]
        obsolete = bool(errors or (row["resume_pdf_path"] and row["status"] == "scored"))
        valid = fresh(row)
        counts.update(
            pending=1,
            legacy=int(old),
            stale_cv=int(obsolete),
            verified=int(valid),
            mexico=int(mexico and valid and editable(row)),
            inconsistent=int(bool(errors)),
            closed=int(row["availability"] in ("closed", "expired")),
        )
        if old or change or not valid or obsolete:
            issues.append(
                dict(
                    id=row["id"],
                    company=row["company"],
                    title=row["title"],
                    score=row["match_score"],
                    legacy=old,
                    profile_state=change,
                    stale_cv=obsolete,
                    errors=errors,
                    verified=valid,
                    available=editable(row),
                    mexico=mexico,
                    state=row["availability"],
                    cause=row["cause"],
                    revision=revision(row),
                )
            )
    return dict(
        schema=db.execute("PRAGMA user_version").fetchone()[0],
        expected=migrations.VERSION,
        sent=db.execute("SELECT count(*) FROM jobs WHERE status='submitted'").fetchone()[0],
        counts=dict(counts),
        issues=issues,
        reserve=reserve(settings),
        model=settings.llm_model,
    )


def pending(db, job_id, expected):
    row = db.execute(PENDING + " AND j.id=?", (job_id,)).fetchone()
    if not row or not editable(row) or revision(row) != expected:
        return None
    return row


def archive(db, job_id, reason):
    db.execute(
        """INSERT INTO assessment_history(job_id,reason,content_hash,status,match_score,remote_eligible,analysis)
        SELECT id,?,content_hash,status,match_score,remote_eligible,llm_rationale_json
        FROM jobs WHERE id=? AND status IN ('scored','ready_for_review')""",
        (reason, job_id),
    )


async def validate(db, rows, client, log):
    """One public source fetch per board or feed. Never overwrite the stored job or CV."""
    groups = defaultdict(list)
    for row in rows:
        ats = row["ats"]
        groups[ats, row["board_token"] if ats in vacancies.DIRECT else ""].append(row)
    poller = Poller(client)
    semaphore = asyncio.Semaphore(4)
    counts = Counter()

    async def probe(ats, token, group):
        now = datetime.now(UTC)
        found = {}
        try:
            async with semaphore:
                if ats in vacancies.DIRECT:
                    board = Board(name=group[0]["company"], ats=ats, board_token=token, active=True)
                    for job in await poller.fetch(board):
                        found[job.external_id] = job
                else:
                    from backend.ats import canonical_url
                    from backend.ats.feeds import FEEDS, read

                    if ats not in FEEDS:
                        raise ValueError("Fuente desconocida")
                    async for _, job in read(poller, ats):
                        found[job.external_id, canonical_url(job.url)] = job
            missing = "missing" if ats in vacancies.FULL else "partial"
        except (httpx.HTTPError, ParseError, ValueError, KeyError, TypeError, OSError, TimeoutError):
            missing = "error"
        with db:
            db.execute("BEGIN IMMEDIATE")
            for row in group:
                key = row["id"]
                if not pending(db, key, revision(row)):
                    counts["omitidas"] += 1
                    continue
                match = found.get(row["external_id"] if ats in vacancies.DIRECT else (row["external_id"], canonical_url(row["url"])))
                signal = missing
                if match:
                    if ats not in vacancies.DIRECT:
                        match = match.model_copy(update={"url": row["url"]})
                    digest = hashlib.sha256(match.model_dump_json().encode()).hexdigest()
                    signal = "seen" if digest == row["content_hash"] else "changed"
                if signal == "changed":
                    vacancies.observe(db, key, "error", now)
                    db.execute("UPDATE vacancy_checks SET cause='changed' WHERE job_id=? AND checked_at=?", (key, now.isoformat()))
                else:
                    vacancies.observe(db, key, signal, now)
                counts[signal] += 1
        log(f"{ats} · {len(group)} comprobadas")

    async with asyncio.TaskGroup() as tasks:
        for (ats, token), group in groups.items():
            tasks.create_task(probe(ats, token, group))
    return dict(counts)


class OneRequest:
    """The standard provider retry must not spend a second reservation."""

    single_attempt = True

    def __init__(self, client, cfg):
        self.cfg = cfg
        self.client = client
        self.used = False
        self.stop = False

    async def post(self, *args, **kwargs):
        if self.used:
            raise ValueError("Reintento fuera de presupuesto")
        # Reserve a conservative byte-based bound including message framing.
        body = kwargs["json"]
        size = len(json.dumps(body, ensure_ascii=False).encode("utf8")) + 256
        if size > self.cfg.llm_max_input_tokens:
            raise ValueError("La entrada supera la reserva de tokens")
        self.used = True
        response = await self.client.post(*args, **kwargs)
        if response.is_success:
            incoming, outgoing, _, cost = ai_usage.usage(response.json(), self.cfg)
            self.stop = (
                cost is None or cost > reserve(self.cfg) or incoming > self.cfg.llm_max_input_tokens or outgoing > self.cfg.llm_max_tokens
            )
        return response


async def rescore(db, rows, client, budget, log, cfg=settings):
    from backend.pipeline.scoring import score

    cost = reserve(cfg)
    if cost is None or not rows or round(cost * len(rows), 6) > budget:
        raise HTTPException(409, "Faltan tarifas, límite de entrada o presupuesto suficiente.")
    profile = load_profile()
    updated = 0
    for row in rows:
        key = row["id"]
        current = pending(db, key, revision(row))
        if not current or not fresh(current) or not needs_score(json.loads(current["llm_rationale_json"] or "{}"), profile):
            log(f"#{key} · Revalida la vigencia o recarga los datos")
            continue
        try:
            attempt = OneRequest(client, cfg)
            with ai_usage.measure(db, key, "maintenance"):
                result = await score(attempt, dict(current), profile, config=cfg)
            data = result.record()
            if not data.get("requirements"):
                raise ValueError("Evaluación incompleta")
            from backend.pipeline.ats_inventory import recover

            data = recover(dict(current), data, profile)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as exc:
            log(f"#{key} · {type(exc).__name__}. Se conserva el análisis y se detiene el lote.")
            raise
        with db:
            db.execute("BEGIN IMMEDIATE")
            latest = pending(db, key, revision(row))
            if not latest or not fresh(latest):
                log(f"#{key} · Cambió durante la evaluación. Se detiene el lote.")
                break
            archive(db, key, "rescore")
            db.execute(
                """UPDATE jobs SET status='scored',match_score=?,remote_eligible=?,
                          llm_rationale_json=? WHERE id=?""",
                (result.match_score, result.remote_eligible, json.dumps(data), key),
            )
            updated += 1
        log(f"#{key} · Evaluación actualizada")
        if attempt.stop:
            log("Lote detenido. Consumo ausente o superior a la reserva.")
            break
    return {"actualizadas": updated}


def repair(db, rows):
    """Withdraw invalid ready flags without changing notes, CV files or submitted records."""
    profile = load_profile()
    count = 0
    with db:
        db.execute("BEGIN IMMEDIATE")
        for row in rows:
            key = row["id"]
            current = pending(db, key, revision(row))
            if not current or current["status"] != "ready_for_review":
                continue
            report = final_review.inspect(db, key, settings.resumes_output_dir, profile, settings.min_match_score)
            if report["errors"]:
                archive(db, key, "invalid_cv")
                db.execute("UPDATE jobs SET status='scored' WHERE id=?", (key,))
                count += 1
    return {"retiradas de listas": count}
