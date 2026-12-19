import sqlite3
import unittest
from pathlib import Path

from fastapi import HTTPException

from backend.tracking import Progress, applications, decide_job, record


class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.schema = (Path(__file__).parents[1] / "backend/schema.sql").read_text()
        self.db.executescript(self.schema.split("CREATE TABLE IF NOT EXISTS application_events")[0])
        with self.db as db:
            db.execute("INSERT INTO companies VALUES(1,'Demo','demo','demo',0,NULL)")
            db.execute("""INSERT INTO jobs(id,company_id,title,url,external_id,description,
                first_seen_at,content_hash,status) VALUES(1,1,'Demo','','1','','','','submitted')""")
            db.execute("""INSERT INTO applications(job_id,submitted_at)
                VALUES(1,'2026-01-01T00:00:00+00:00')""")
        self.db.executescript(self.schema)
        self.db.executescript(self.schema)

    def test_legacy(self):
        with self.db as db:
            decide_job(db, 1, "submitted", "Nota")
        (row,) = applications(self.db)
        self.assertEqual(row["submitted_at"], "2026-01-01T00:00:00+00:00")
        self.assertEqual(row["events"], [])
        self.assertEqual(row["notes"], "Nota")
        self.db.rollback()
        with self.assertRaises(HTTPException), self.db as db:
            decide_job(db, 1, "skipped", "")

    def test_history(self):
        with self.db as db:
            first = record(db, 1, Progress(stage="screen", revision=0, next_action="Llamar", due="2026-12-22"))
        with self.assertRaises(HTTPException) as err, self.db as db:
            record(db, 1, Progress(stage="offer", revision=0))
        self.assertEqual(err.exception.status_code, 409)
        with self.db as db:
            record(db, 1, Progress(stage="rejected", reason="Puesto cerrado", **first))
        last, old = applications(self.db)[0]["events"]
        self.assertEqual(old["due"], "2026-12-22")
        self.assertIsNone(last["due"])
        self.assertEqual(last["reason"], "Puesto cerrado")

    def test_invalid(self):
        for values in [dict(due="2026-12-22"), dict(reason="Error"), dict(next_action="Pendiente")]:
            with self.assertRaises(HTTPException), self.db as db:
                record(db, 1, Progress(stage="withdrawn", revision=0, **values))
        with self.assertRaises(HTTPException), self.db as db:
            record(db, 2, Progress(stage="reply", revision=0))
