import asyncio
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from backend.api import cfg, connect, ghost, load_profile, seed
from backend.ats import Job
from backend.ingest import GEO, ingest
from backend.pipeline.__main__ import process
from backend.pipeline.scoring import score
from backend.poll import save

root = Path("artifacts")


def collect(db):
    now = datetime.now(UTC)
    counts = Counter()
    previous = {r[0]: r[1] for r in db.execute("select id,content_hash from jobs")}
    for b in seed(db):
        jobs = [Job(**r) for r in json.loads((root / "boardsB" / f"{b.ats}-{b.board_token}.json").read_text())]
        counts["collected"] += len(jobs)
        if b.ats == "workable":
            from backend.ats.sources import merge_locations

            jobs = merge_locations(jobs)
        jobs = [j for j in jobs if not j.published_at or j.published_at >= now - timedelta(hours=504)]
        counts["window"] += len(jobs)
        n, u = save(db, b, jobs, now)
        counts["inserted"] += n
        counts["updated"] += u
    feeds = ingest(db, [(n, k, Job(**j)) for n, k, j in json.loads((root / "feedB.json").read_text())])
    metrics = {}
    rows, reasons, dupes = ghost.prepare(db, metrics=metrics)
    new = [j for j in rows if previous.get(j["id"]) != j["content_hash"] and j["status"] == "new"]

    ids = [j["id"] for j in new]
    print(counts, feeds, len(ids), Counter(reasons.get(i) or ("dup" if i in dupes else "send") for i in ids), flush=True)
    print("geo alone", metrics["calls_saved"] + feeds[GEO], flush=True)
    (root / "batchB.json").write_text(json.dumps(ids))


async def main():
    db = connect()
    if "collect" in sys.argv:
        collect(db)
        return
    ids = set(json.loads((root / "batchB.json").read_text()))
    if "pending" in sys.argv:
        ids.update(r[0] for r in db.execute("select id from jobs where status='new'"))
    profile = load_profile()
    sem = asyncio.Semaphore(15)

    async def usage(r):
        await r.aread()
        if r.status_code == 200:
            print("usage", r.json().get("usage", {}).get("prompt_tokens"), flush=True)

    async with httpx.AsyncClient(timeout=75, event_hooks={"response": [usage]}) as client:

        async def evaluate(j):
            async with sem:
                for attempt in range(3):
                    try:
                        if j["status"] == "new":
                            result = await score(client, j, profile)
                            with db:
                                db.execute(
                                    """UPDATE jobs SET match_score=?,remote_eligible=?,llm_rationale_json=?,status='scored'
                                WHERE id=? AND content_hash=? AND status='new'""",
                                    (result.match_score, result.remote_eligible, json.dumps(result.record()), j["id"], j["content_hash"]),
                                )
                            print("score", j["id"], result.match_score, result.remote_eligible, flush=True)
                        else:
                            print("CV", j["id"], await process(db, client, j, profile, 75, cfg.resumes_output_dir), flush=True)
                        return
                    except Exception as e:
                        print("error", j["id"], type(e).__name__, str(e)[:90] if not isinstance(e, httpx.HTTPError) else "", flush=True)
                        await asyncio.sleep(2**attempt)

        for status in ["new", "scored"]:
            rows = [
                dict(r)
                for r in db.execute(
                    """select j.*,c.name company from jobs j join companies c on c.id=j.company_id
            where j.status=? and not exists(select 1 from vacancy_checks v where v.job_id=j.id and v.state<>'active') and j.duplicate_of is null and c.active and not exists(select 1 from jobs s where s.duplicate_of=j.id and s.status='submitted')
            and (j.status='new' or (match_score>=75 and remote_eligible in ('confirmed','likely')))""",
                    (status,),
                )
                if r["id"] in ids
            ]
            print(status, len(rows), flush=True)
            await asyncio.gather(*(evaluate(j) for j in rows))


asyncio.run(main())
