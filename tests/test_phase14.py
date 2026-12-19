import json
import sqlite3
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

from backend import vacancies as v


class Checks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = datetime.now(UTC) - timedelta(hours=10)
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        settings = Obj(database_path=None, poll_freshness_hours=24, ats_concurrency=1, ats_interval=0)
        fake = patch.dict(sys.modules, {"backend.settings": Obj(ROOT=Path("."), settings=settings)})
        fake.start()
        self.addCleanup(fake.stop)
        from backend.ats import Board, Job
        from backend.poll import save

        self.board = Board(name="Demo", ats="lever", board_token="demo", active=True)
        self.job = Job(
            external_id="demo",
            title="Backend Engineer",
            description="Talent pool",
            url="https://example.org/demo",
            location="Remote",
            published_at=None,
        )
        self.save = save
        schema = (Path(__file__).parents[1] / "backend/schema.sql").read_text()
        self.db.executescript(schema)
        self.db.executescript(schema)
        self.db.execute("INSERT INTO companies VALUES(1,'Demo','lever','demo',1,NULL)")
        self.save(self.db, self.board, [self.job], self.now, complete=True)

    def test_missing_and_reappeared(self):
        for hour, expected in [(1, "unknown"), (6, "unknown"), (7, "closed")]:
            self.save(self.db, self.board, [], self.now + timedelta(hours=hour), complete=True)
            self.assertEqual(v.availability(self.db, 1)["state"], expected)
        self.assertTrue(v.paused(self.db, 1))
        self.save(self.db, self.board, [self.job], self.now + timedelta(hours=8), complete=True)
        self.assertFalse(v.paused(self.db, 1))
        self.assertEqual([e["action"] for e in v.audit(self.db)["events"]], ["reopened", "missing"])

    def test_partial_never_closes(self):
        for hours in (1, 9):
            v.reconcile(self.db, 1, "ashby", set(), self.now + timedelta(hours=hours), complete=True)
        self.assertEqual(v.availability(self.db, 1)["state"], "unknown")

    def test_unchanged_save_is_idempotent(self):
        previous = self.db.total_changes
        self.save(self.db, self.board, [self.job], self.now)
        self.assertEqual(self.db.total_changes, previous + 1)

    async def test_failure_is_not_a_closure(self):
        failed = Obj(fetch=AsyncMock(side_effect=httpx.ReadTimeout("offline")))
        result = await v.check(self.db, 1, failed, self.now + timedelta(hours=1))
        self.assertEqual(result["state"], "unavailable")
        self.assertIsNone(result["closed_at"])
        self.assertEqual(result["last_seen"], self.now.isoformat())
        found = Obj(fetch=AsyncMock(return_value=[self.job]))
        result = await v.check(self.db, 1, found, self.now + timedelta(hours=2))
        self.assertEqual(result["state"], "active")

    async def test_changed_job_invalidates_ready(self):
        with self.db as db:
            db.execute("UPDATE jobs SET status='ready_for_review',match_score=90")
        new = self.job.model_copy(update={"title": "Another title"})
        await v.check(self.db, 1, Obj(fetch=AsyncMock(return_value=[new])))
        self.assertEqual(tuple(self.db.execute("SELECT status,match_score FROM jobs").fetchone()), ("new", None))

    def reject(self, reason):
        with self.db as db:
            db.execute("UPDATE jobs SET status='rejected_filter',llm_rationale_json=?", (json.dumps({"reason": reason}),))
        return v.audit(self.db)["rows"][0]

    def test_recovery_is_specific(self):
        from backend.pipeline.ghost_filter import reject

        row = self.reject("talent_pool")
        self.reject("talent_pool")
        self.assertEqual(len(v.audit(self.db)["events"]), 1)
        with self.db as db:
            v.recover(db, 1, row["content_hash"], "talent_pool")
        job = dict(self.db.execute("SELECT * FROM jobs").fetchone())
        job["_waived"] = {r[0] for r in self.db.execute("SELECT reason FROM filter_exceptions")}
        self.assertIsNone(reject(job, policy={}))
        self.assertEqual(reject(dict(job, title="Account Executive"), policy={}), "unrelated_role")
        self.assertEqual(v.audit(self.db)["events"][0]["action"], "restored")
        self.save(self.db, self.board, [self.job.model_copy(update={"description": "new"})], datetime.now(UTC))
        self.assertEqual(self.db.execute("SELECT count(*) FROM filter_exceptions").fetchone()[0], 0)

    def test_protected_reasons(self):
        for reason in ["custom_blocked", "geo_incompatible_deterministic", "duplicate_location"]:
            row = self.reject(reason)
            with self.assertRaises(HTTPException), self.db as db:
                v.recover(db, 1, row["content_hash"], reason)
        row = self.reject("unrelated_role")
        with self.assertRaises(HTTPException), self.db as db:
            v.recover(db, 1, "stale", row["reason"])

    def test_expiration_and_submitted(self):
        with self.db as db:
            v.observe(db, 1, "expired", self.now + timedelta(hours=1), manual=True)
        self.assertEqual(v.audit(self.db)["rows"][0]["state"], "expired")
        with self.db as db:
            db.execute("UPDATE jobs SET status='submitted'")
        self.save(self.db, self.board, [self.job], datetime.now(UTC), complete=True)
        self.assertEqual(v.availability(self.db, 1)["state"], "expired")
        self.assertEqual(v.audit(self.db)["rows"], [])

    async def test_manual_expiry_requires_explicit_recheck(self):
        with self.db as db:
            v.observe(db, 1, "expired", self.now + timedelta(hours=1), manual=True)
        self.save(self.db, self.board, [self.job], self.now + timedelta(hours=2), complete=True)
        self.assertEqual(v.availability(self.db, 1)["state"], "expired")
        result = await v.check(self.db, 1, Obj(fetch=AsyncMock(return_value=[self.job])))
        self.assertEqual(result["state"], "active")

    def test_override_survives_next_filter_pass(self):
        from backend.pipeline import ghost_filter as ghost

        def classify(rows, geo=True):
            return ghost.classify(rows, datetime.now(UTC), {}, geo)

        with patch.object(ghost, "decisions", side_effect=classify):
            ghost.prepare(self.db)
            row = v.audit(self.db)["rows"][0]
            with self.db as db:
                v.recover(db, 1, row["content_hash"], row["reason"])
            ghost.prepare(self.db)
        self.assertEqual(self.db.execute("SELECT status FROM jobs").fetchone()[0], "new")
        self.assertEqual(v.audit(self.db)["totals"], {"filtered": 1, "restored": 1})

    async def test_api_routes(self):
        from tempfile import TemporaryDirectory

        from backend.ats import Poller

        self.reject("talent_pool")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.db"
            disk = sqlite3.connect(path)
            self.db.backup(disk)
            disk.close()
            cfg = Obj(resumes_output_dir=Path(tmp), min_match_score=75, ats_interval=0, ats_concurrency=1)
            stubs = {
                "backend.settings": Obj(ROOT=Path(tmp), settings=cfg, Settings=None, PLACEHOLDER=None),
                "backend.autofill.runner": Obj(run=None, trusted=lambda *_: False),
                "backend.poll": Obj(database=lambda: sqlite3.connect(path), seed=None, save=self.save),
                "backend.profile": Obj(load_profile=None),
                "backend.pipeline.__main__": Obj(process=None),
            }
            with patch.dict(sys.modules, stubs), patch.object(Poller, "fetch", AsyncMock(return_value=[self.job])):
                from api_isolation import isolated_app

                app = isolated_app()
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://testserver", headers={"X-Chamba": "1"}
                ) as client:
                    old = (await client.get("/discards")).json()["rows"][0]
                    r = await client.post("/jobs/1/revalidate", json={"action": "closed"})
                    self.assertEqual(r.json()["state"], "closed")
                    self.assertEqual((await client.get("/jobs")).json()[0]["availability"], "closed")
                    r = await client.post("/jobs/1/revalidate", json={"action": "check"})
                    self.assertEqual(r.json()["state"], "active")
                    r = await client.post("/jobs/1/restore", json={"content_hash": old["content_hash"], "reason": old["reason"]})
                    self.assertEqual(r.json()["status"], "new")
                    self.assertEqual((await client.get("/discards")).json()["rows"], [])
