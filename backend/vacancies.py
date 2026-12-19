"""Vacancy lifecycle kept separate from application and scoring state."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from xml.etree.ElementTree import ParseError

import httpx
from fastapi import HTTPException

FULL = {"lever", "greenhouse", "workable"}
DIRECT = FULL | {"ashby", "smartrecruiters", "recruitee", "pinpoint", "teamtailor"}
SOFT = {"unrelated_role", "talent_pool", "ai_training_gig", "ghost_job_suspected", "repost_loop", "consultancy_limit"}


class VerificationError(ValueError):
    """Only static, user-facing messages are passed to this exception."""


def observe(db, key, signal, now, *, manual=False):
    old = db.execute(
        """SELECT state,checked_at,last_seen,first_missing,closed_at,cause
        FROM vacancy_checks WHERE job_id=?""",
        (key,),
    ).fetchone()
    stamp = now.isoformat()
    if old and datetime.fromisoformat(old[1]) >= now:
        return
    state, _, seen, absent, closed, cause = old or ("unknown", None, None, None, None, None)
    before = state
    if state in ("closed", "expired") and cause == "manual" and not manual:
        return
    if signal == "seen":
        state, seen, absent, closed = "active", stamp, None, None
    elif signal in ("closed", "expired") and manual:
        state, closed = signal, stamp
        signal = "manual"
    elif state in ("closed", "expired"):
        signal = cause
    elif signal == "missing":
        absent = absent or stamp
        if now - datetime.fromisoformat(absent) >= timedelta(hours=6):
            state, closed = "closed", stamp
        else:
            state = "unknown"
    else:
        state = "unavailable" if signal == "error" else "unknown"
    db.execute(
        """INSERT INTO vacancy_checks VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(job_id) DO UPDATE SET state=excluded.state,checked_at=excluded.checked_at,
        last_seen=excluded.last_seen,first_missing=excluded.first_missing,
        closed_at=excluded.closed_at,cause=excluded.cause""",
        (key, state, stamp, seen, absent, closed, signal),
    )
    if before != state and ({before, state} & {"closed", "expired"}):
        db.execute(
            """INSERT INTO discard_audit(job_id,content_hash,reason,action)
            SELECT id,content_hash,?,? FROM jobs WHERE id=?""",
            (state if state != "active" else before, "reopened" if state == "active" else signal, key),
        )


def reconcile(db, company, ats, ids, now, *, complete=False, failed=False):
    # Feed imports can be partial. Never treat those batches as a full inventory.
    for key, external in db.execute(
        """SELECT id,external_id FROM jobs WHERE company_id=?
            AND status NOT IN ('submitted','skipped')""",
        (company,),
    ):
        if external in ids:
            observe(db, key, "seen", now)
        elif failed:
            observe(db, key, "error", now)
        elif complete:
            observe(db, key, "missing" if ats in FULL else "partial", now)


def failed_board(db, board, now):
    row = db.execute("SELECT id FROM companies WHERE ats=? AND board_token=?", (board.ats, board.board_token)).fetchone()
    if row:
        with db:
            reconcile(db, row[0], board.ats, set(), now, failed=True)


def availability(db, key):
    cur = db.execute("SELECT state,checked_at,last_seen,closed_at,cause FROM vacancy_checks WHERE job_id=?", (key,))
    row = cur.fetchone()
    return dict(zip([c[0] for c in cur.description], row)) if row else {"state": "unknown"}


def paused(db, key):
    row = db.execute("SELECT state FROM vacancy_checks WHERE job_id=?", (key,)).fetchone()
    return bool(row and row[0] != "active")


def reason_of(raw):
    data = json.loads(raw or "{}")
    return data.get("reason") or data.get("summary") or "unknown"


def recover(db, key, digest, reason):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        """SELECT j.content_hash,j.llm_rationale_json,j.duplicate_of,c.active
         FROM jobs j JOIN companies c ON j.company_id=c.id WHERE j.id=? AND j.status='rejected_filter'""",
        (key,),
    ).fetchone()
    if not row or row[0] != digest or reason_of(row[1]) != reason:
        raise HTTPException(409, "El descarte cambió. Actualiza la auditoría.")
    if reason not in SOFT or row[2] or not row[3]:
        raise HTTPException(409, "El bloqueo, la ubicación o el duplicado requieren revisar el origen.")
    last = availability(db, key)
    if last["state"] != "active" or datetime.fromisoformat(last["checked_at"]) < datetime.now(UTC) - timedelta(hours=24):
        raise HTTPException(409, "Confirma primero que la vacante continúa activa.")
    db.execute("INSERT OR IGNORE INTO filter_exceptions VALUES(?,?,?)", (key, digest, reason))
    db.execute("INSERT INTO discard_audit(job_id,content_hash,reason,action) VALUES(?,?,?,'restored')", (key, digest, reason))
    db.execute("UPDATE jobs SET status='new',llm_rationale_json=NULL,match_score=NULL,remote_eligible=NULL WHERE id=?", (key,))


def audit(db):
    cur = db.execute("""SELECT j.id,j.title,c.name company,c.ats,j.status,j.content_hash,
        j.llm_rationale_json,j.duplicate_of,c.active,j.location,j.published_at,j.first_seen_at,
        v.state,v.checked_at,v.last_seen,v.closed_at,v.cause
        FROM jobs j JOIN companies c ON j.company_id=c.id
        LEFT JOIN vacancy_checks v ON v.job_id=j.id
        WHERE j.status NOT IN ('submitted','skipped') AND
        (j.status='rejected_filter' OR v.state IS NULL OR v.state IN ('closed','expired','unknown','unavailable'))
        ORDER BY j.first_seen_at DESC""")
    rows = []
    for row in cur:
        item = dict(zip([c[0] for c in cur.description], row))
        item["state"] = item["state"] or "unknown"
        raw = item.pop("llm_rationale_json")
        item["reason"] = reason_of(raw) if item["status"] == "rejected_filter" else item["state"]
        item["recoverable"] = bool(item["reason"] in SOFT and item["active"] and not item["duplicate_of"])
        rows.append(item)
    events = db.execute("""SELECT a.job_id,j.title,c.name,a.reason,a.action,a.recorded_at
        FROM discard_audit a JOIN jobs j ON j.id=a.job_id JOIN companies c ON j.company_id=c.id
        ORDER BY a.id DESC LIMIT 100""")
    totals = dict(db.execute("SELECT action,count(*) FROM discard_audit GROUP BY action").fetchall())
    return {"rows": rows, "totals": totals, "events": [dict(zip(("id", "title", "company", "reason", "action", "at"), r)) for r in events]}


async def check(db, key, poller, now=None):
    from backend.ats import Board
    from backend.poll import save

    start = now or datetime.now(UTC)
    row = db.execute(
        """SELECT c.name,c.ats,c.board_token,j.external_id,j.url,j.content_hash
        FROM jobs j JOIN companies c ON c.id=j.company_id
        WHERE j.id=? AND c.active AND j.status NOT IN ('submitted','skipped')""",
        (key,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "Esta vacante no admite revalidación.")
    name, ats, token, external, url, digest = row
    board = SimpleNamespace(ats=ats, board_token=token)
    try:
        if ats in DIRECT:
            board = Board(name=name, ats=ats, board_token=token, active=True)
            found = await poller.fetch(board)
            match = next((j for j in found if j.external_id == external), None)
        elif ats in ("wwr", "getonbrd", "himalayas", "hn", "remotive"):
            from backend.ats import canonical_url
            from backend.ats.feeds import read

            match = None
            async for _, j in read(poller, ats):
                if j.external_id == external and canonical_url(j.url) == canonical_url(url):
                    match = j.model_copy(update={"url": url})
                    break
        else:
            raise HTTPException(409, "Fuente sin verificador.")
    except (httpx.HTTPError, ParseError, ValueError, KeyError, TypeError, OSError, TimeoutError):
        signal = "error"
        match = None
    else:
        signal = "missing" if ats in FULL else "partial"
    if not db.execute(
        """SELECT 1 FROM jobs WHERE id=? AND content_hash=?
            AND status NOT IN ('submitted','skipped')""",
        (key, digest),
    ).fetchone():
        raise HTTPException(409, "La vacante cambió durante la consulta.")
    if match:
        save(db, board, [match], start)
        with db:
            observe(db, key, "seen", start, manual=True)
    else:
        with db:
            observe(db, key, signal, start)
    return availability(db, key)
