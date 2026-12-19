"""Single-process local scheduler. Only automatic jobs can be retried."""

import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4
from zipfile import ZipFile

import httpx

from backend import backup, gmail
from backend.api_runtime import state

EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
INTERVIEW = re.compile(r"\b(interviews?|entrevistas?|phone screen|technical screen|recruiter screen|coding round)\b", re.I)
NAMES = dict(github="GitHub", search="Búsqueda", gmail="Gmail", calendar="Calendar", digest="Resumen diario", backup="Respaldo")


def calendar(client, db, now):
    headers = {"Authorization": "Bearer " + gmail.access(client, calendar=True)}
    params = dict(
        timeMin=now.isoformat(),
        timeMax=(now + timedelta(days=30)).isoformat(),
        singleEvents="true",
        orderBy="startTime",
        maxResults=250,
        fields="nextPageToken,items(id,status,summary,start,attendees(self,responseStatus))",
    )
    companies = db.execute("""SELECT j.id,c.name FROM applications a JOIN jobs j ON j.id=a.job_id
                              JOIN companies c ON c.id=j.company_id WHERE a.submitted_at IS NOT NULL""").fetchall()
    found = {}
    for _ in range(20):
        page = client.get(EVENTS, headers=headers, params=params).raise_for_status().json()
        for event in page.get("items", []):
            title = event.get("summary", "")
            start = event.get("start", {}).get("dateTime")
            if not start or event.get("status") == "cancelled" or not INTERVIEW.search(title):
                continue
            if any(a.get("self") and a.get("responseStatus") == "declined" for a in event.get("attendees", [])):
                continue
            instant = datetime.fromisoformat(start)
            if instant < now:
                continue
            matches = [
                key for key, name in companies if len(name) >= 3 and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", title, re.I)
            ]
            found[sha256(event["id"].encode()).hexdigest()] = (
                instant.astimezone(UTC).isoformat(),
                matches[0] if len(matches) == 1 else None,
            )
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    else:
        raise ValueError("Calendario incompleto")
    with db:
        db.execute("DELETE FROM interviews")
        db.executemany("INSERT INTO interviews VALUES(?,?,?)", [(k, *v) for k, v in found.items()])
    return f"{len(found)} posibles entrevistas en los próximos 30 días"


def archive(cfg):
    folder = cfg.database_path.parent / "backups"
    folder.mkdir(exist_ok=True)
    path = folder / ("auto-" + datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8] + ".zip")
    temp = path.with_suffix(".partial")
    backup.create(temp, cfg, cfg.blocklist_path)
    with ZipFile(temp) as src:
        if src.testzip():
            raise ValueError("Respaldo dañado")
    temp.rename(path)
    for older in sorted(folder.glob("auto-*.zip"), reverse=True)[7:]:
        if re.fullmatch(r"auto-\d{8}-\d{6}-[0-9a-f]{8}\.zip", older.name) and not older.is_symlink():
            older.unlink()
    return path.name


def digest(db, cfg):
    counts = db.execute("""SELECT
        (SELECT count(*) FROM jobs WHERE datetime(first_seen_at)>=datetime('now','-1 day')),
        (SELECT count(*) FROM jobs WHERE status='ready_for_review'),
        (SELECT count(*) FROM mail_suggestions WHERE resolution IS NULL)+
        (SELECT count(*) FROM mail_index i WHERE NOT dismissed AND duplicate_of IS NULL AND NOT EXISTS
            (SELECT 1 FROM mail_suggestions s WHERE s.message_id=i.message_id)),
        (SELECT count(*) FROM interviews WHERE datetime(starts) BETWEEN datetime('now') AND datetime('now','+1 day'))""").fetchone()
    text = "Últimas 24 h · %d vacantes nuevas · %d listas para revisión · %d sugerencias de correo pendientes" % tuple(counts[:3])
    if not cfg.automation_calendar_minutes:
        return text + " · Calendar desactivado"
    last = db.execute("SELECT result,alert FROM schedules WHERE name='calendar'").fetchone()
    if not last or not last[0] or last[1]:
        return text + " · Calendar sin actualizar"
    return text + f" · {counts[3]} posibles entrevistas en las próximas 24 h"


def intervals(cfg):
    if not cfg.automation_enabled:
        return {}
    jobs = dict(
        github=getattr(cfg, "automation_github_hours", 0) * 3600,
        gmail=cfg.automation_gmail_minutes * 60,
        calendar=cfg.automation_calendar_minutes * 60,
        search=cfg.automation_search_hours * 3600,
    )
    return {**{k: v for k, v in jobs.items() if v}, "digest": None, **({"backup": None} if cfg.automation_backup else {})}


def status(db, cfg):
    active = intervals(cfg)
    rows = [dict(r) for r in db.execute("SELECT * FROM schedules") if r["name"] in active]
    for row in rows:
        row["title"] = NAMES[row["name"]]
    upcoming = (
        [
            dict(r)
            for r in db.execute("""SELECT starts,job_id FROM interviews
        WHERE datetime(starts)>=datetime('now') ORDER BY starts""")
        ]
        if "calendar" in active
        else []
    )
    return dict(enabled=cfg.automation_enabled, jobs=rows, interviews=upcoming)


def daily(now, hour):
    return int(datetime.fromtimestamp(now).replace(hour=hour, minute=0, second=0, microsecond=0).timestamp())


def claim(db, cfg, now):
    with db:
        db.execute("BEGIN IMMEDIATE")
        for name, period in intervals(cfg).items():
            due = now if period else max(now, daily(now, cfg.automation_daily_hour))
            db.execute("INSERT OR IGNORE INTO schedules(name,due) VALUES(?,?)", (name, due))
            row = db.execute(
                """SELECT s.*,t.status FROM schedules s LEFT JOIN task_runs t
                                ON t.id=s.run_id WHERE s.name=?""",
                (name,),
            ).fetchone()
            if row["run_id"] and row["status"] == "interrupted":
                retry = not row["retry"]
                due = now + 300 if retry else next_due(now, cfg, period)
                db.execute(
                    """UPDATE schedules SET due=?,retry=?,run_id=NULL,alert=? WHERE name=?""",
                    (
                        due,
                        retry,
                        "Interrumpida. Reintento en 5 min." if retry else "Segundo intento interrumpido. Se espera el próximo ciclo.",
                        name,
                    ),
                )
        for row in db.execute("SELECT * FROM schedules WHERE due<=? AND run_id IS NULL ORDER BY due,rowid", (now,)):
            name = row["name"]
            if name in intervals(cfg):
                key = db.execute("INSERT INTO task_runs(kind) VALUES(?)", ("auto-" + name,)).lastrowid
                db.execute("UPDATE schedules SET run_id=? WHERE name=?", (key, name))
                return name, key


def next_due(now, cfg, period):
    if period:
        return now + period
    today = daily(now, cfg.automation_daily_hour)
    if today > now:
        return today
    return int((datetime.fromtimestamp(today) + timedelta(days=1)).timestamp())


async def execute(name, db, cfg):
    if name == "digest":
        return digest(db, cfg)
    if name == "backup":
        return await asyncio.to_thread(archive, cfg)
    if name == "github":
        from backend.github_inventory import synchronize

        result = await synchronize()
        if result["failed"]:
            raise ValueError("Sincronización incompleta")
        return f"{result['updated']} proyectos actualizados"
    if name == "gmail":
        from backend.routers.applications import sync_mail

        result = await asyncio.to_thread(sync_mail)
        return f"{result['checked']} revisados · {result['added']} sugerencias nuevas · {result.get('failed', 0)} cuentas con errores"
    if name == "calendar":

        def fetch():
            from contextlib import closing

            from backend.api_dependencies import connect

            with closing(connect()) as other, httpx.Client(timeout=20) as client:
                return calendar(client, other, datetime.now(UTC))

        return await asyncio.to_thread(fetch)
    from backend.routers.system import cycle

    await cycle(0, search_only=True)
    if state["error"]:
        raise ValueError("Falló la búsqueda")
    return "Búsqueda completada sin IA"


async def tick(db, cfg):
    if state["running"] or state["browser"]:
        return
    job = claim(db, cfg, int(time.time()))
    if not job:
        return
    name, key = job
    state.update(running=True, logs=[], error=None)
    error = result = None
    outcome = "interrupted"
    try:
        result = await execute(name, db, cfg)
        outcome = "completed"
    except Exception as exc:
        error = state["error"] or f"Falló la tarea ({type(exc).__name__}). Revisa la configuración."
        if name in ("gmail", "calendar"):
            error = "Revisa la conexión y el permiso de lectura. " + error
        logging.warning("%s: %s", NAMES[name], error)
        outcome = "failed"
    finally:
        state["running"] = False
        state["logs"].append(error or result or "Interrumpida")
        with db:
            db.execute(
                """UPDATE task_runs SET finished_at=CURRENT_TIMESTAMP,status=?,error=?,logs=?
                          WHERE id=?""",
                (outcome, error, json.dumps(state["logs"]), key),
            )
            if outcome != "interrupted":
                due = next_due(int(time.time()), cfg, intervals(cfg)[name])
                db.execute(
                    """UPDATE schedules SET run_id=NULL,retry=0,due=?,alert=?,result=coalesce(?,result)
                              WHERE name=?""",
                    (due, error, result, name),
                )


async def serve(db, cfg):
    while True:
        try:
            await tick(db, cfg)
        except Exception as exc:
            state["error"] = f"Error del programador ({type(exc).__name__})"
            logging.error("%s", state["error"])
        await asyncio.sleep(15)
