import json
import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.learning import report
from backend.tracking import decide_job


class LearningTests(unittest.TestCase):
    now = datetime(2026, 12, 31, tzinfo=UTC)

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript((Path(__file__).parents[1] / "backend/schema.sql").read_text())
        self.db.execute("INSERT INTO companies VALUES(1,'Demo','demo','demo',0,NULL)")

    def submit(self, events=(), age=30, track="ai_systems", score=85):
        sent = self.now - timedelta(days=age)
        with self.db as db:
            key = db.execute(
                """INSERT INTO jobs(company_id,external_id,title,url,description,
                content_hash,first_seen_at,match_score,llm_rationale_json,status)
                VALUES(1,hex(randomblob(8)),'Demo','','','','',?,?,'submitted')""",
                (score, json.dumps({"track": track})),
            ).lastrowid
            db.execute("INSERT INTO applications(job_id,submitted_at,notes) VALUES(?,?,'EXCLUDE_ME')", (key, sent.isoformat()))
            for i, event in enumerate(events):
                db.execute(
                    "INSERT INTO application_events(job_id,stage,recorded_at) VALUES(?,?,?)",
                    (key, event, (sent + timedelta(hours=i + 1)).isoformat()),
                )
        return key

    def read(self, days=180):
        return report(self.db, days, self.now)

    def test_count_once_and_missing_interviews(self):
        self.submit(["screen", "technical", "final", "offer", "hired"])
        self.submit(["offer", "withdrawn"])
        self.submit(["technical", "rejected"])
        self.submit(["silent"])
        self.submit(["rejected"])
        result = self.read()
        self.assertEqual(result["overall"], dict(total=5, responses=4, interviews=2, offers=2, both=1))
        self.assertNotIn("EXCLUDE_ME", str(result))
        self.assertIsNone(result["groups"]["track"][0]["delta"])

    def test_dates_and_withdrawals(self):
        self.submit(age=14)
        self.submit(age=181)
        self.submit(age=-1)
        self.submit(["offer"], age=13)
        self.submit(["withdrawn"])
        self.submit(["screen", "withdrawn"])
        r = self.read()
        self.assertEqual((r["recent"], r["withdrawn"], r["overall"]["total"]), (1, 1, 2))
        self.assertEqual(self.read(0)["overall"]["total"], 3)

    def test_small_groups_and_bounds(self):
        for _ in range(12):
            self.submit(["offer"])
        for _ in range(11):
            self.submit(track="graphics_gpu")
        self.assertTrue(all(g["delta"] is None for g in self.read()["groups"]["track"]))
        self.submit(track="graphics_gpu")
        r = self.read()
        self.assertEqual([g["delta"] for g in r["groups"]["track"]], [5, -5])
        self.assertIsNone(r["groups"]["ats"][0]["delta"])

    def test_sparse_outcomes(self):
        for i in range(12):
            self.submit(["offer"] if i < 2 else [])
            self.submit(track="backend_fullstack")
        self.assertTrue(all(g["delta"] is None for g in self.read()["groups"]["track"]))

    def test_freeze_and_legacy(self):
        key = self.submit(score=75)
        self.assertEqual(self.read()["legacy"], 1)
        with self.db as db:
            decide_job(db, key, "submitted", "")
        with self.db as db:
            db.execute("UPDATE jobs SET match_score=90,llm_rationale_json=NULL")
            db.execute("UPDATE companies SET ats='different'")
        with self.db as db:
            decide_job(db, key, "submitted", "edited")
        r = self.read()
        self.assertEqual(r["legacy"], 0)
        self.assertEqual([r["groups"][k][0]["key"] for k in ("track", "ats", "band")], ["ai_systems", "demo", "75–84"])
