"""Single-user local demo. One ephemeral database per process."""

import json
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

from . import learning, tracking
from .fixtures import seed
from .pipeline.assessment import priority

app = FastAPI(title="Search Chamba | Synthetic demo")
db = seed()
mutex = Lock()


@app.get("/api/jobs")
def jobs():
    with mutex:
        rows = db.execute("""SELECT j.id,c.name company,c.ats,j.title,j.description,j.status,
          j.first_seen_at,j.published_at,j.match_score,j.remote_eligible,j.llm_rationale_json
          FROM jobs j JOIN companies c ON c.id=j.company_id WHERE j.status!='submitted'""").fetchall()
    result = []
    for row in rows:
        job = dict(row)
        analysis = json.loads(job.pop("llm_rationale_json"))
        job["analysis"] = {**analysis, **priority(job, analysis, 75)}
        result.append(job)
    return result


@app.get("/api/applications")
def applications():
    with mutex, db:
        return tracking.applications(db)


@app.get("/api/applications/{key}/interview")
def interview(key: int):
    with mutex:
        return tracking.interview_context(db, key)


@app.get("/api/learning")
def outcomes(days: int = 180):
    if days not in (0, 90, 180, 365):
        raise HTTPException(422, "Invalid window")
    with mutex:
        return learning.report(db, days)


@app.post("/api/applications/{key}/events")
def record(key: int, body: tracking.Progress, request: Request):
    if request.headers.get("x-demo") != "1":
        raise HTTPException(403, "Demo header required")
    with mutex, db:
        return tracking.record(db, key, body)


assets = Path(__file__).parents[1] / "web" / "out"
if assets.is_dir():
    app.mount("/", StaticFiles(directory=assets, html=True), name="dashboard")
