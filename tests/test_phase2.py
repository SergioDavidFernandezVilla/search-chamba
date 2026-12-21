import json
import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from backend import history, job_queries, migrations, preferences
from backend.dynamic import fingerprint
from backend.pipeline import assessment, ghost_filter
from backend.profile import load_profile
from backend.queue_rank import queue_rank


class Ranking(unittest.TestCase):
    def test_priority_matches_detail_across_dates_and_changes(self):
        stamp = datetime(2026, 1, 1, tzinfo=UTC)
        for status in ("met", "unknown", "missing"):
            analysis = dict(requirements=[dict(kind="mandatory", status=status, name="Python")])
            for hours in (-1, 0, 24, 72, 168):
                for threshold in (75, 99):
                    now = stamp + timedelta(hours=hours)
                    job = dict(match_score=89, remote_eligible="confirmed", published_at=stamp.isoformat(), status="scored")
                    expected = assessment.priority(job, analysis, threshold, now)
                    rank = queue_rank(89, "confirmed", job["published_at"], None, json.dumps(analysis), "scored", now, threshold)
                    self.assertEqual(rank, (expected["priority"], expected["decision"]))

    def test_preferences(self):
        profile = load_profile()
        profile.preferences.country = "MX"
        before = fingerprint(profile)
        job = dict(title="Backend Engineer", description="Must reside in the United States.")
        self.assertTrue(ghost_filter.reject(job, profile))
        profile.preferences.country = "US"
        self.assertIsNone(ghost_filter.reject(job, profile))
        self.assertNotEqual(before, fingerprint(profile))
        before = fingerprint(profile)
        profile.preferences.roles.append("Site reliability engineer")
        self.assertNotEqual(before, fingerprint(profile))
        cfg = SimpleNamespace(visible_score=20, review_score=40, priority_score=70)
        self.assertEqual([limit for limit, _ in preferences.score_bands(cfg)], [85, 70, 40, 20, 0])


class Versions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.db = db = self.connect()
        self.addCleanup(db.close)
        migrations.migrate(db)
        data = json.dumps(
            dict(
                algorithm=history.VERSION,
                profile_revision=fingerprint(load_profile()),
                requirements=[dict(kind="mandatory", name="Python", status="met")],
                track="backend_fullstack",
                summary="x" * 4096,
                cv_report=dict(positioning=dict(headline="Demo")),
            )
        )
        with db:
            db.execute("INSERT INTO companies VALUES(1,'Demo','lever','demo',1,NULL)")
            db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,url,description,content_hash,
              first_seen_at,status,match_score,remote_eligible,llm_rationale_json)
              VALUES(1,?,'Engineer','x','x','hash','2026-01-01',?,95,'confirmed',?)""",
                [(str(n), s, data) for n, s in enumerate(["scored", "skipped", "submitted"])],
            )
            db.execute("INSERT INTO vacancy_checks(job_id,state,checked_at,cause) VALUES(1,'active','now','fixture')")

    def connect(self):
        db = sqlite3.connect(self.root / "demo.db")
        db.row_factory = sqlite3.Row
        return db

    def test_screen_projections(self):
        with patch.object(job_queries, "connect", self.connect):
            complete = job_queries.list_jobs()
            for screen, ids in [("today", [1]), ("skills", [1]), ("network", [1, 3])]:
                data = job_queries.screen_jobs(screen)
                self.assertEqual([j["id"] for j in data], ids)
                self.assertLess(len(json.dumps(data)), len(json.dumps(complete)))
                self.assertNotIn("summary", data[0]["analysis"])
            self.assertEqual(job_queries.screen_jobs("network")[0]["analysis"]["cv_report"]["positioning"]["headline"], "Demo")
            self.assertEqual(job_queries.screen_jobs("today")[0]["analysis"]["priority"], complete[0]["analysis"]["priority"])
            self.assertEqual(job_queries.screen_jobs("skills")[0]["analysis"]["requirements"], complete[0]["analysis"]["requirements"])
            self.assertEqual(job_queries.list_jobs(page=1, status="auto", decision="clear")["total"], 1)

    def test_migration_and_cv(self):
        db = self.db
        db.executescript("DROP TABLE cv_versions; DROP INDEX jobs_status_score; PRAGMA user_version=7;")
        migrations.migrate(db)
        migrations.migrate(db)
        self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 3)
        path = self.root / "test.pdf"
        for pdf in (b"first", b"first", b"second"):
            path.write_bytes(pdf)
            with db:
                history.archive_cv(db, 1, "hash", "backend_fullstack", path, history.sha256(pdf).hexdigest())
        rows = history.cv_versions(db, 1)
        self.assertEqual(len(rows), 2)
        self.assertNotIn("pdf_bytes", rows[0])
        self.assertEqual(history.version_pdf(db, 1, rows[1]["id"]), b"first")
        with self.assertRaises(HTTPException):
            history.version_pdf(db, 2, rows[1]["id"])
        with self.assertRaises(ValueError):
            history.archive_cv(db, 1, "hash", None, path, "mismatch")
        db.execute("UPDATE cv_versions SET pdf_bytes=?", (b"tampered",))
        with self.assertRaises(HTTPException):
            history.version_pdf(db, 1, rows[0]["id"])
