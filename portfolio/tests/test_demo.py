import unittest

from backend.fixtures import seed
from fastapi import HTTPException

from backend import demo
from backend.tracking import Progress, record


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.db = seed()
        self.addCleanup(self.db.close)

    def test_dashboard(self):
        jobs = demo.jobs()
        self.assertEqual(len(jobs), 7)
        self.assertEqual(sum(j["analysis"]["decision"] == "clear" for j in jobs), 4)
        self.assertEqual(len(demo.applications()), 36)
        self.assertEqual(demo.outcomes()["overall"]["interviews"], 12)
        self.assertEqual(demo.outcomes()["overall"]["offers"], 2)
        self.assertEqual(demo.interview(100)["requirements"][0]["ids"], ["demo-01"])

    def test_revision_conflict(self):
        version = self.db.execute("SELECT max(id) FROM application_events WHERE job_id=100").fetchone()[0]
        change = Progress(stage="offer", revision=version)
        with self.db:
            record(self.db, 100, change)
        with self.assertRaises(HTTPException) as err, self.db:
            record(self.db, 100, change)
        self.assertEqual(err.exception.status_code, 409)
