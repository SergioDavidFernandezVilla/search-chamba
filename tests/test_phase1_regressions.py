import json
import sqlite3
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from backend import job_queries, migrations
from backend.dynamic import fingerprint
from backend.pipeline import assessment, privacy, scoring
from backend.pipeline.geo_prefilter import incompatible
from backend.profile import load_profile
from backend.routers import answers


class Eligibility(unittest.TestCase):
    def test_old_scores_need_review(self):
        self.assertTrue(assessment.outdated(dict(algorithm="13.1", requirements=[])))
        profile = load_profile()
        profile.preferences.timezone = "UTC-6"
        initial = fingerprint(profile)
        profile.preferences.timezone = "UTC-7"
        self.assertNotEqual(initial, fingerprint(profile))

    def test_residence_list(self):
        for countries in ("United States, Canada or Mexico", "US, Canada, México", "Canada, United States or LATAM", "US or Mexico"):
            with self.subTest(countries=countries):
                self.assertFalse(incompatible("Remote - Mexico", "Must reside in the " + countries + "."))
        self.assertTrue(incompatible("Remote", "Must reside in the United States. Mexico team."))
        self.assertTrue(incompatible("Remote", "US only"))
        self.assertTrue(incompatible("Remote", "Must reside in Texas, New Mexico or Arizona."))
        result = SimpleNamespace(remote_eligible="confirmed", geo_evidence="Mexico")
        job = dict(location="United States", description="Must reside in the US, Canada or Mexico.")
        self.assertEqual(scoring.geographic_check(job, result).remote_eligible, "uncertain")

    def test_offset(self):
        for zone, bounds, expected in [
            ("UTC-6", "GMT-6 to GMT-4", "confirmed"),
            ("UTC-6", "GMT-8 to GMT-7", "uncertain"),
            ("America/Mexico_City", "GMT-6 to GMT-4", "confirmed"),
            ("UTC+05:30", "UTC+05:30 to UTC+6", "confirmed"),
            ("invalid", "GMT-6 to GMT-4", "uncertain"),
        ]:
            result = SimpleNamespace(remote_eligible="confirmed", geo_evidence="Mexico")
            job = dict(location="Mexico", description=bounds + " timezones required")
            self.assertEqual(scoring.geographic_check(job, result, zone).remote_eligible, expected)

    def test_seasonal_offset(self):
        for month, minutes in [(1, -300), (7, -240)]:
            self.assertEqual(scoring.offset_minutes("America/New_York", datetime(2026, month, 1, tzinfo=UTC)), minutes)

    def test_evidence(self):
        for name, proof, decision in [
            ("Rust", "Designed CSS layouts", "review"),
            ("Rust", "Implemented without Rust", "review"),
            ("Java", "JavaScript", "review"),
            ("Kubernetes", "Deployed Docker Compose", "review"),
            ("Python and Rust", "Built in Python", "review"),
            ("Go or Python", "Built in Python", "clear"),
            ("Kubernetes", "Deployed to K8s", "clear"),
            ("C++", "Optimized C++ rendering", "clear"),
        ]:
            with self.subTest(name=name, proof=proof):
                req = assessment.Requirement(name=name, kind="mandatory", status="met", quote=name, evidence_ids=["b"], explanation="test")
                rows = assessment.audit([req], [name], {"b": proof})
                self.assertEqual(assessment.assessment(dict(requirements=rows))["decision"], decision)
                if decision == "review":
                    self.assertEqual(rows[0]["evidence_ids"], [])

    def test_free_text(self):
        profile = SimpleNamespace(
            personal=dict(first_name="Ana", last_name="Perez"),
            experiences=[SimpleNamespace(company="Example Corp")],
            projects=[SimpleNamespace(name="PrivateProject", confidential=True)],
        )
        text = "Ana Perez at Example Corp, ana@example.com, github.com/fake PrivateProject Node.js Socket.io ASP.NET"
        clean = privacy.redact(text, privacy.sensitive_names(profile))
        for token in ["Ana", "Perez", "Example", "@", "github", "fake", "PrivateProject"]:
            self.assertNotIn(token, clean)
        for tech in ["Node.js", "Socket.io", "ASP.NET"]:
            self.assertIn(tech, clean)

    def test_parse_rss_rejects_oversized_payload(self):
        from backend.ats import MAX_RSS_BYTES, parse_rss

        with self.assertRaises(ValueError):
            parse_rss(b"x" * (MAX_RSS_BYTES + 1))


class TemporaryDatabase(unittest.TestCase):
    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "jobs.db"
        db = self.db = self.connect()
        self.addCleanup(db.close)
        migrations.migrate(db)
        with db:
            db.execute("INSERT INTO companies VALUES(1,'Demo','lever','demo',1,NULL)")
            db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,url,description,
                content_hash,first_seen_at,status) VALUES(1,?,?,'x','x','x','2026-12-01',?)""",
                [("1", "Frontend", "scored"), ("2", "Backend", "new"), ("3", "Mobile", "ready_for_review")],
            )

    def test_auto_search(self):
        with patch.object(job_queries, "connect", self.connect):
            for term, status in [("Backend", "new"), ("Frontend", "scored"), ("Mobile", "ready_for_review")]:
                result = job_queries.list_jobs(page=1, status="auto", q=term)
                self.assertEqual((result["status"], result["total"]), (status, 1))

    def test_migration_and_recovery(self):
        db = self.db
        db.executescript("DROP TRIGGER archive_reviewed_answers; DROP TABLE answer_history; PRAGMA user_version=6;")
        item = dict(question="Why?", draft="Manual", reviewed=True, evidence_ids=["b"])
        with db:
            db.execute(
                "INSERT INTO applications(job_id,drafted_answers_json) VALUES(1,?)",
                (json.dumps([item, dict(question="Other", draft="AI")]),),
            )
        migrations.migrate(db)
        migrations.migrate(db)
        with patch.object(answers, "connect", self.connect):
            for replacement in ["[]", None]:
                with db:
                    db.execute("UPDATE applications SET drafted_answers_json=?", (json.dumps([item]),))
                    db.execute("UPDATE applications SET drafted_answers_json=?", (replacement,))
                self.assertEqual([v["answer"] for v in answers.previous_answers(1)], [item])
                self.assertEqual(answers.previous_answers(2), [])
            with self.assertRaises(RuntimeError), db:
                db.execute("UPDATE applications SET drafted_answers_json=?", (json.dumps([dict(item, draft="New")]),))
                db.execute("UPDATE applications SET drafted_answers_json=NULL")
                raise RuntimeError
            self.assertEqual(len(answers.previous_answers(1)), 1)

    def test_inline_migrations_match_fresh_schema(self):
        def snapshot(conn):
            rows = conn.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
            ).fetchall()
            return [(t, n, " ".join(s.split())) for t, n, s in rows]

        fresh = sqlite3.connect(":memory:")
        self.addCleanup(fresh.close)
        migrations.migrate(fresh)
        upgraded = sqlite3.connect(":memory:")
        self.addCleanup(upgraded.close)
        migrations.migrate(upgraded)
        upgraded.executescript(
            "DROP TRIGGER archive_reviewed_answers; DROP TABLE ats_outcomes; DROP TABLE ats_documents;"
            "DROP TABLE tailored_cv_reports; DROP TABLE cv_versions; DROP TABLE answer_history;"
            "DROP INDEX jobs_status_score; DROP TABLE mail_aliases; DROP TABLE mail_accounts; DROP TABLE mail_choices;"
            "DROP TABLE mail_people; DROP TABLE mail_index; PRAGMA user_version=4;"
        )
        migrations.migrate(upgraded)
        self.assertEqual(snapshot(upgraded), snapshot(fresh))
