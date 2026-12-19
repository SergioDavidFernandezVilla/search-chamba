import json
import sqlite3
import unittest
from pathlib import Path

from fastapi import HTTPException

from backend.tracking import interview_context


class InterviewTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript((Path(__file__).parents[1] / "backend/schema.sql").read_text())
        self.db.execute("INSERT INTO companies VALUES(1,'Demo','demo','demo',1,NULL)")
        self.db.execute("""INSERT INTO jobs(id,company_id,external_id,title,url,description,
            content_hash,first_seen_at,status) VALUES(1,1,'1','Demo','','<p>Backend &amp; SQL</p>',
            'test','','submitted')""")
        self.db.execute("""INSERT INTO applications(job_id,submitted_at,notes)
            VALUES(1,'2026-01-01','EXCLUDE_ME')""")

    def test_legacy(self):
        self.assertEqual(interview_context(self.db, 1), dict(excerpt="Backend & SQL", requirements=[]))

    def test_evidence(self):
        req = dict(name="SQL", kind="mandatory", status="met", quote_verified=True, quote="SQL", evidence_ids=["A", "B"])
        data = dict(
            requirements=[req, dict(req, kind="contract"), dict(req, quote_verified=False)],
            cv_report=dict(matrix=[dict(name="SQL", ids=["B", "C"])]),
        )
        self.db.execute("UPDATE jobs SET llm_rationale_json=?", (json.dumps(data),))
        context = interview_context(self.db, 1)
        self.assertNotIn("EXCLUDE_ME", str(context))
        first, second = context["requirements"]
        self.assertEqual(first["ids"], ["B"])
        self.assertEqual(second["ids"], [])
        self.assertEqual(second["quote"], "")
        self.assertEqual(second["status"], "unknown")

    def test_not_submitted(self):
        self.db.execute("UPDATE jobs SET status='skipped'")
        with self.assertRaises(HTTPException) as err:
            interview_context(self.db, 1)
        self.assertEqual(err.exception.status_code, 404)
