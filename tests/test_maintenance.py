import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

from backend import api_dependencies, api_runtime, migrations, vacancies
from backend import maintenance as m
from backend.api import app
from backend.ats import Job
from backend.pipeline.assessment import priority
from backend.poll import database
from backend.settings import Settings


class Maintenance(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "old.db"
        self.post = Job(
            title="Backend", external_id="1", location="Mexico", description="Go", url="https://example.org/1", published_at=None
        )
        self.digest = hashlib.sha256(self.post.model_dump_json().encode()).hexdigest()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(Path("backend/schema.sql").read_text())
            db.execute("INSERT INTO companies VALUES(1,'Example','lever','example',1,NULL)")
            for i, state in enumerate(["ready_for_review", "scored", "submitted", "skipped"], 1):
                db.execute(
                    """INSERT INTO jobs(id,company_id,external_id,title,location,url,description,content_hash,
                        first_seen_at,match_score,remote_eligible,status,llm_rationale_json)
                        VALUES(?,1,?,'Backend','Mexico','https://example.org/1','Go',?,'2026-01-01',81,'likely',?,?)""",
                    (i, str(i), self.digest, state, json.dumps({"missing_critical_requirements": ["Go"]})),
                )
            db.execute("INSERT INTO applications(job_id,notes,resume_pdf_path) VALUES(1,'retain','old.pdf')")
            db.execute("INSERT INTO applications(job_id,notes,submitted_at) VALUES(3,'protected','2026-01-01')")
        self.db = self.enterContext(closing(database(self.path)))
        self.db.row_factory = sqlite3.Row
        self.cfg = Settings(
            llm_base_url="https://api.deepseek.com",
            llm_api_key="test",
            llm_max_input_tokens=300000,
            llm_input_usd_per_million=2,
            llm_output_usd_per_million=4,
            llm_max_tokens=5000,
        )

    def candidates(self):
        return self.db.execute(m.PENDING + " ORDER BY j.id").fetchall()

    def mark_active(self):
        with self.db:
            for i in (1, 2):
                vacancies.observe(self.db, i, "seen", datetime.now(UTC))

    def test_upgrade_and_idempotency(self):
        migrations.migrate(self.db)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], migrations.VERSION)
        self.assertEqual(self.db.execute("SELECT count(*) FROM assessment_history").fetchone()[0], 2)
        self.assertEqual(
            [r[0] for r in self.db.execute("SELECT status FROM jobs ORDER BY id")], ["scored", "scored", "submitted", "skipped"]
        )
        self.assertEqual([r[0] for r in self.db.execute("SELECT notes FROM applications ORDER BY job_id")], ["retain", "protected"])
        data = m.diagnostics(self.db)
        self.assertEqual(data["sent"], 1)
        self.assertEqual(data["counts"]["stale_cv"], 1)
        self.assertEqual(data["counts"]["legacy"], 2)
        row = dict(self.candidates()[0])
        p = priority(row, json.loads(row["llm_rationale_json"]), 75)
        self.assertTrue(p["needs_reevaluation"])
        self.assertEqual(p["decision"], "review")
        self.assertIsNone(m.pending(self.db, 3, "anything"))

    def test_rollback(self):
        with closing(sqlite3.connect(":memory:")) as db:
            with patch.object(migrations, "compatibility", side_effect=RuntimeError), self.assertRaises(RuntimeError):
                migrations.migrate(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name='jobs'").fetchone())
            db.execute("PRAGMA user_version=500")
            with self.assertRaises(ValueError):
                migrations.migrate(db)

    async def test_probe_groups_and_drift(self):
        changed = self.post.model_copy(update={"external_id": "2", "description": "updated"})
        with patch.object(m.Poller, "fetch", AsyncMock(return_value=[self.post, changed])) as fetch:
            result = await m.validate(self.db, self.candidates(), None, lambda msg: None)
            fetch.assert_awaited_once()
        self.assertEqual(result, {"seen": 1, "changed": 1})
        first, second = self.candidates()
        self.assertTrue(m.fresh(first))
        self.assertFalse(m.fresh(second))
        self.assertEqual(second["cause"], "changed")
        self.assertEqual(second["description"], "Go")

    async def test_budget_and_failure_preserve_history(self):
        self.mark_active()
        rows = self.candidates()
        self.assertEqual(m.reserve(self.cfg), 0.62)
        self.assertIsNone(m.reserve(self.cfg.model_copy(update={"llm_max_input_tokens": None})))
        calls = []

        def empty(req):
            calls.append(req)
            return httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(empty)) as client:
            with self.assertRaises(HTTPException):
                await m.rescore(self.db, rows, client, 1, print, self.cfg)
            self.assertFalse(calls)
            with self.assertRaises(ValueError):
                await m.rescore(self.db, rows, client, 2, lambda msg: None, self.cfg)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.candidates(), rows)

    async def test_success_and_missing_usage_stops_batch(self):
        self.mark_active()
        data = dict(
            remote_eligible="confirmed",
            geo_evidence="Mexico",
            track="backend_fullstack",
            core_stack_match=35,
            domain_and_systems_match=20,
            seniority_and_scope_fit=15,
            nice_to_have_and_bonus=12,
            matched_requirements=["Go"],
            missing_critical_requirements=[],
            red_flags=[],
            requirements=[dict(name="Go", kind="preferred", status="unknown", quote="Go", evidence_ids=[], explanation="Check")],
        )

        def reply(req):
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(data)}}]})

        rows = self.candidates()
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            result = await m.rescore(self.db, rows, client, 2, lambda msg: None, self.cfg)
        self.assertEqual(result, {"actualizadas": 1})
        self.assertIn("ats3", json.loads(self.candidates()[0]["llm_rationale_json"]))
        self.assertEqual([r["match_score"] for r in self.candidates()], [82, 81])
        self.assertEqual(self.db.execute("SELECT count(*) FROM assessment_history").fetchone()[0], 3)
        self.assertIsNone(m.pending(self.db, 1, m.revision(rows[0])))

    async def test_batch_guards_and_runtime(self):
        self.enterContext(patch.object(api_dependencies, "database", lambda: database(self.path)))
        self.enterContext(patch.dict(api_runtime.state, running=False, browser=None, logs=[], error=None))
        client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver", headers={"X-Chamba": "1"})
        )
        report = (await client.get("/diagnostics")).json()
        rev = report["issues"][0]["revision"]
        body = dict(mode="score", revisions={"1": rev})
        self.assertEqual((await client.post("/maintenance", json=body)).status_code, 409)
        self.assertEqual((await client.post("/jobs/1/reevaluate")).status_code, 409)
        self.assertEqual((await client.post("/maintenance", json=dict(mode="verify", revisions={"3": rev}))).status_code, 409)
        body["mode"] = "verify"
        with patch.object(m.Poller, "fetch", AsyncMock(return_value=[self.post])):
            async with api_runtime.lifespan(app):
                response = await client.post("/maintenance", json=body)
                self.assertEqual(response.status_code, 202)
                import asyncio

                await asyncio.gather(*api_runtime.tasks)
                self.assertFalse(api_runtime.state["running"])
                self.assertTrue(m.fresh(self.candidates()[0]))
                self.assertEqual((await client.get("/runs")).json()[0]["kind"], "verify")

    def test_repair_requires_failed_preflight(self):
        with self.db:
            self.db.execute("UPDATE jobs SET status='ready_for_review' WHERE id=1")
        with patch.object(m.final_review, "inspect", return_value={"errors": []}):
            self.assertEqual(m.repair(self.db, self.candidates())["retiradas de listas"], 0)
        with patch.object(m.final_review, "inspect", return_value={"errors": ["pdf"]}):
            self.assertEqual(m.repair(self.db, self.candidates())["retiradas de listas"], 1)
        self.assertEqual(self.candidates()[0]["status"], "scored")
