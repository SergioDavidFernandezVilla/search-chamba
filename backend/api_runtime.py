import asyncio
import json
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime
from typing import Any

from fastapi import HTTPException

from backend.api_dependencies import connect

state: dict[str, Any] = dict(running=False, browser=None, logs=[], error=None)
tasks: set[asyncio.Task[Any]] = set()
journal: sqlite3.Connection | None = None


@asynccontextmanager
async def lifespan(app):
    global journal
    with closing(connect()) as db:
        with db:
            db.execute("""UPDATE task_runs SET status='interrupted', finished_at=CURRENT_TIMESTAMP
                          WHERE status='running'""")
        journal = db
        from backend.pdf_store import recover
        from backend.settings import settings

        recover(db, settings.resumes_output_dir)

        if getattr(settings, "automation_enabled", False):
            from backend.automation import serve

            worker = asyncio.create_task(serve(db, settings))
            tasks.add(worker)
            worker.add_done_callback(tasks.discard)
        try:
            yield
        finally:
            pending = list(tasks)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            journal = None


def launch(coro, kind=None):
    job = state["browser"]
    previous = state["logs"][-1:]
    run_id = None
    if journal is not None:
        try:
            with journal:
                run_id = journal.execute(
                    "INSERT INTO task_runs(kind,job_id) VALUES (?,?)", (kind or ("autofill" if job else "sync"), job)
                ).lastrowid
        except sqlite3.Error as exc:
            coro.close()
            state.update(running=False, browser=None)
            raise HTTPException(503, "No se pudo registrar la ejecución") from exc

    def finish(result):
        if run_id is None:
            return
        logs = state["logs"]
        if job:
            logs = [] if previous == logs[-1:] else logs[-1:]
        try:
            with journal:
                journal.execute(
                    """UPDATE task_runs SET finished_at=CURRENT_TIMESTAMP,status=?,error=?,logs=?
                                   WHERE id=?""",
                    (result, state["error"], json.dumps(logs), run_id),
                )
        except sqlite3.Error:
            log("No se pudo guardar el cierre de la ejecución")

    async def tracked():
        result = "interrupted"
        try:
            await coro
            result = "failed" if state["error"] else "completed"
        except Exception:
            result = "failed"
            raise
        finally:
            finish(result)

    task = asyncio.create_task(tracked())
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def log(msg):
    state["logs"].append(datetime.now().strftime("%H:%M:%S  ") + msg)
    state["logs"] = state["logs"][-200:]
