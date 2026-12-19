"""Run with python -m scripts.benchmark_queue. Only synthetic, temporary data."""

import json
import sqlite3
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from backend import job_queries, migrations
from backend.history import VERSION


def run(path):
    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db

    db = connect()
    migrations.migrate(db)
    db.execute("INSERT INTO companies VALUES(1,'Demo','lever','demo',1,NULL)")
    req = dict(
        name="Python", kind="mandatory", status="met", evidence_ids=["b"], quote_verified=True, quote="Python", explanation="Example"
    )
    previous = 0
    for count in (1000, 10000, 50000):
        with db:
            db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,url,description,content_hash,
                first_seen_at,status,remote_eligible,match_score,llm_rationale_json)
                VALUES(1,?,'Engineer','x','x','x','2026-01-01','scored','confirmed',?,?)""",
                (
                    (str(i), 60 + i % 40, json.dumps(dict(algorithm=VERSION, requirements=[req] * 3, summary=str(i))))
                    for i in range(previous, count)
                ),
            )
        previous = count
        with patch.object(job_queries, "connect", connect):
            samples = []
            for page in (1, 2, 3, 4):
                start = perf_counter()
                data = job_queries.list_jobs(page=page, status="scored")
                samples.append((perf_counter() - start) * 1000)
                assert data["total"] == count and len(data["items"]) == 30
            print(count, "cold %.1f ms, warm median %.1f ms" % (samples[0], median(samples[1:])), flush=True)
    db.close()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        run(Path(directory) / "benchmark.db")
