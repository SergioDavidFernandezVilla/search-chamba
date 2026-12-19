import json
import sqlite3
import sys
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import httpx
import test_learning as fixtures
import test_phase18 as prior
from test_phase15 import isolated

from backend import conversions as c
from backend import tracking


class Cohorts(unittest.TestCase):
    setUp = fixtures.LearningTests.setUp
    submit = fixtures.LearningTests.submit
    now = fixtures.LearningTests.now

    def read(self, **kwargs):
        return c.report(self.db, "channel", "positive", now=self.now, **kwargs)

    def test_skips_and_repeats(self):
        self.submit(["reply", "positive", "positive", "screen", "technical", "technical", "rejected"])
        self.submit(["hired"])
        self.submit(["offer", "offer"])
        self.submit(["reply"])
        self.submit(["rejected", "rejected"])
        self.submit(["silent"])
        self.submit(["withdrawn"])
        report = self.read()
        counts = report["counts"]
        self.assertEqual((counts["submitted"], counts["reply"], counts["positive"]), (7, 5, 3))
        self.assertEqual((counts["interview"], counts["offer"], counts["hired"]), (1, 2, 1))
        self.assertEqual(counts["unanswered"], 1)
        self.assertEqual(report["rejected"]["technical"], 1)
        self.assertEqual(report["rejected"]["submitted"], 1)
        self.assertEqual(report["transitions"]["offer"], 0)
        self.assertEqual(report["transitions"]["technical"], 1)
        self.assertEqual(report["transitions"]["hired"], 1)
        self.assertEqual(report["median_hours"], 1)
        self.assertEqual(report["groups"][0]["key"], "unknown")
        self.assertNotIn("EXCLUDE_ME", str(report))

    def test_dates(self):
        self.submit(["screen"], 14)
        self.submit(["offer"], 13)
        self.submit(["technical"], 45)
        self.submit(["offer"], -2)
        self.submit(["positive"], 0)
        since = self.now - timedelta(days=30)
        report = self.read(since=since)
        self.assertEqual(report["recent"], 2)
        self.assertEqual(report["counts"]["submitted"], 1)
        recent = self.read(since=since, mature=False)
        self.assertEqual(recent["counts"]["submitted"], 3)
        self.assertEqual(recent["counts"]["positive"], 2)
        self.assertEqual(self.read(since=self.now)["groups"], [])

    def test_intervals(self):
        self.assertEqual(c.interval(0, 1), [0, 79.3])
        self.assertEqual(c.interval(5, 10), [23.7, 76.3])
        self.assertIsNone(c.interval(0, 0))

    def test_only_allowed_columns(self):
        self.submit(["technical"])

        def allow(action, table, col, *_):
            if action == sqlite3.SQLITE_READ and col in {
                "notes",
                "note",
                "reason",
                "next_action",
                "snapshot_json",
                "pdf_bytes",
                "llm_rationale_json",
                "drafted_answers_json",
                "contact_id",
            }:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        self.db.set_authorizer(allow)
        self.assertEqual(self.read()["counts"]["technical"], 1)


class Frozen(unittest.IsolatedAsyncioTestCase):
    setUp = prior.Preflight.setUp

    async def test_submission(self):
        self.analysis["cv_report"]["positioning"]["story"] = {"mode": "impact"}
        with self.db as db:
            db.execute(
                "UPDATE jobs SET llm_rationale_json=?,published_at=?",
                (json.dumps(self.analysis), (datetime.now(UTC) - timedelta(hours=10)).isoformat()),
            )
            db.execute("INSERT INTO job_channels VALUES(1,'referral',NULL,'confirmed',1)")
        with self.db as db:
            tracking.decide_job(db, 1, "submitted", "", self.root)
        with self.db as db:
            db.execute("UPDATE job_channels SET channel='direct',referral='none'")
            db.execute("UPDATE jobs SET llm_rationale_json='{}'")
        with self.db as db:
            tracking.decide_job(db, 1, "submitted", "", self.root)
        with self.db as db:
            tracking.record(db, 1, tracking.Progress(stage="positive", revision=0))
        for dimension, expected in dict(
            channel="referral",
            referral="confirmed",
            narrative="impact",
            answers="reviewed",
            projects="unlinked",
            timing="day",
            band="85–100",
            track="backend_fullstack",
        ).items():
            report = c.report(self.db, dimension, "positive", mature=False)
            self.assertEqual(report["groups"][0]["key"], expected)
            self.assertEqual(report["groups"][0]["success"], 1)
        with patch.dict(sys.modules, isolated(self.root)):
            from api_isolation import isolated_app

            app = isolated_app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
                self.assertEqual((await client.get("/conversions?dimension=notes")).status_code, 422)
                result = (await client.get("/conversions?dimension=narrative&mature=false")).json()
                self.assertEqual(result["groups"][0]["key"], "impact")
                self.assertNotIn("latency", str(result))
