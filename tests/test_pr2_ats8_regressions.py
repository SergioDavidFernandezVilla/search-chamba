import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import fitz
from fastapi import HTTPException

from backend.history import VERSION
from backend.pipeline.assessment import priority
from backend.pipeline.ats8 import combinations
from backend.pipeline.ats_keywords import scan
from backend.pipeline.document_review import check_pdf


def pdf_bytes(*lines):
    with fitz.open() as document:
        page = document.new_page()
        for i, line in enumerate(lines):
            page.insert_text((50, 50 + i * 20), line)
        return document.tobytes()


def requirement(name, key):
    return dict(
        name=name, quote=f"{name} required", quote_verified=True, evidence_ids=[key], kind="mandatory", status="met", explanation="Verified"
    )


class OptimizerTests(unittest.TestCase):
    def test_reserve_rare_requirement_before_cutoff(self):
        texts = {f"p{i:02}": f"Python API {i}" for i in range(64)}
        texts["rust"] = "Implemented a Rust service for low-latency processing"
        rows = [
            dict(kind="mandatory", quote_verified=True, evidence_ids=list(texts)[:-1]),
            dict(kind="mandatory", quote_verified=True, evidence_ids=["rust"]),
        ]
        plans = combinations(texts, rows, ["Python", "Rust"], str.__contains__, 2, 100)
        self.assertTrue(any("rust" in plan and len(plan) == 2 for plan in plans))
        self.assertEqual(plans, combinations(dict(reversed(list(texts.items()))), rows, ["Python", "Rust"], str.__contains__, 2, 100))

    def test_more_mandatory_requirements_than_slots(self):
        texts = {f"m{i:02}": f"Mandatory {i}" for i in range(70)}
        texts["preferred"] = "Preferred"
        rows = [dict(kind="mandatory" if key != "preferred" else "preferred", quote_verified=True, evidence_ids=[key]) for key in texts]
        plans = combinations(texts, rows, [], str.__contains__, 1, 100, width=100)
        self.assertEqual(len(plans), 64)
        self.assertNotIn(["preferred"], plans)

    def test_or_overrides(self):
        quote = "Python or Go, Rust, SQL and Docker required"
        job = {"description": quote}
        rows = [dict(kind="mandatory", quote=quote)]
        before = scan(job, rows, "Rust SQL")
        after = scan(job, rows, "Rust SQL", overrides={"Go": "ignored"})
        both = scan(job, rows, "Rust SQL", overrides={"Go": "ignored", "Python": "ignored"})
        self.assertEqual((before["found"], before["total"], before["percent"]), (2, 4, 50))
        self.assertEqual((after["found"], after["total"], after["percent"]), (2, 4, 50))
        self.assertIn("python", after["missing"])
        self.assertEqual((both["found"], both["total"], both["percent"]), (2, 3, 66))
        explicit = scan(job, rows, "Rust SQL", overrides={"Go / Python": "ignored"})
        self.assertEqual((explicit["found"], explicit["total"], explicit["percent"]), (2, 3, 66))

    def test_fit_metrics(self):
        job = dict(match_score=100, remote_eligible="confirmed")
        row = requirement("Rust", "b")
        unknown = priority(job, dict(requirements=[dict(row, status="unknown", evidence_ids=[])]), 75)
        self.assertEqual((unknown["initial_fit_score"], unknown["verified_coverage"], unknown["evidence_adjusted_fit"]), (100, 0, 0))
        self.assertEqual(unknown["decision"], "review")
        self.assertTrue(unknown["requires_review"])
        self.assertIsNone(unknown["document_quality_score"])
        complete = priority(job, dict(requirements=[row]), 75)
        self.assertEqual((complete["initial_fit_score"], complete["verified_coverage"], complete["evidence_adjusted_fit"]), (100, 100, 100))
        self.assertEqual(complete["decision"], "clear")

    def test_stale_metrics_preserve_history(self):
        job = dict(match_score=100, remote_eligible="confirmed")
        row = requirement("Rust", "b")
        stale = priority(
            dict(job, status="scored"), dict(requirements=[row], algorithm=VERSION, profile_revision="old"), 75, revision="new"
        )
        self.assertTrue(stale["needs_reevaluation"])
        self.assertIsNone(stale["priority"])
        self.assertIsNone(stale["verified_coverage"])
        self.assertIsNone(stale["evidence_adjusted_fit"])
        self.assertEqual(stale["historical_verified_coverage"], 100)
        self.assertEqual(stale["historical_evidence_adjusted_fit"], 100)


class DocumentTests(unittest.TestCase):
    def setUp(self):
        import yaml

        from backend.profile import Profile

        self.profile = Profile.model_validate(yaml.safe_load(Path("config/master_profile.example.yaml").read_text()))
        self.bullet = self.profile.experiences[0].bullets[0]
        self.bullet.text = "Implemented a Rust service."
        self.row = requirement("Rust", self.bullet.id)
        self.job = dict(title="Backend Engineer", description=self.row["quote"], location="Mexico")
        self.good = pdf_bytes(self.bullet.text)
        self.bad = pdf_bytes("Implemented a web service.")
        self.packet = json.dumps({"achievements": [self.bullet.text]})

    def test_effective_pdf_not_master_profile(self):
        args = self.job, [self.row], self.profile, [self.bullet.id]
        self.assertEqual(check_pdf(self.bad, *args, packet=self.packet)["missing"], ["Rust"])
        self.assertEqual(check_pdf(self.good, *args, packet=self.packet)["errors"], [])
        rewritten = json.dumps({"achievements": ["Implemented a web service."]})
        self.assertEqual(check_pdf(self.bad, *args, packet=rewritten)["missing"], ["Rust"])
        self.assertTrue(check_pdf(b"invalid", *args)["errors"])

    def test_redacted_packet_local_wording(self):
        from backend.pipeline.privacy import redact, sensitive_names

        self.profile.experiences[0].company = "Example Corp"
        text = "Implemented Rust API for Example Corp."
        self.bullet.text = text
        packet = json.dumps({"achievements": [redact(text, sensitive_names(self.profile))]})
        self.assertEqual(json.loads(packet)["achievements"], ["Implemented Rust API for [omitido]."])
        self.assertNotIn("Example Corp.", packet)
        result = check_pdf(pdf_bytes(text), self.job, [self.row], self.profile, [self.bullet.id], packet=packet, local_achievements=[text])
        self.assertEqual(result["errors"], [])
        self.assertEqual(check_pdf(pdf_bytes(text), self.job, [self.row], self.profile, [self.bullet.id], packet=packet)["errors"], [])

    def test_promote_real_pdf_required(self):
        from backend import migrations
        from backend.dynamic import fingerprint
        from backend.mcp_cv_reports import revision
        from backend.routers import jobs

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"

            def connect():
                db = sqlite3.connect(path)
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                return db

            with closing(connect()) as db, db:
                migrations.migrate(db)
                db.execute("INSERT INTO companies VALUES(1,'Example','lever','example',1,NULL)")
                data = json.dumps({"requirements": [self.row]})
                db.execute(
                    """INSERT INTO jobs(id,company_id,external_id,title,location,url,description,content_hash,
                    first_seen_at,status,match_score,remote_eligible,llm_rationale_json)
                    VALUES(1,1,'1','Backend Engineer','Mexico','https://example.org','Rust required',
                    'hash','now','scored',100,'confirmed',?)""",
                    (data,),
                )
                rev = revision(dict(db.execute("SELECT * FROM jobs WHERE id=1").fetchone()), self.profile)
                for version, pdf in enumerate((self.bad, self.good), 1):
                    db.execute(
                        "INSERT INTO cv_versions(id,job_id,content_hash,pdf_sha256,pdf_bytes) VALUES(?,1,'hash',?,?)",
                        (version, sha256(pdf).hexdigest(), pdf),
                    )
                    db.execute(
                        "INSERT INTO tailored_cv_reports(version_id,revision,report) VALUES(?,?,?)",
                        (version, rev, json.dumps({"bullet_ids": [self.bullet.id], "skills": ["Rust"]})),
                    )
            output = Path(tmp) / "resumes"
            with (
                patch.object(jobs, "connect", side_effect=connect),
                patch.object(jobs.cfg, "resumes_output_dir", output),
                patch("backend.profile.load_profile", return_value=self.profile),
                patch.object(jobs, "detail", return_value={}),
            ):
                with self.assertRaises(HTTPException) as rejected:
                    jobs.promote_version(1, 1)
                self.assertEqual(rejected.exception.status_code, 409)
                self.assertIn("Rust", rejected.exception.detail)
                with closing(connect()) as db:
                    self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()[0], "scored")
                    self.assertFalse((output / "1.pdf").exists())
                with self.assertRaises(HTTPException) as obsolete:
                    jobs.promote_version(1, 2)
                self.assertIn("Reevalúa", obsolete.exception.detail)
                with closing(connect()) as db, db:
                    data = json.dumps(dict(requirements=[self.row], algorithm=VERSION, profile_revision=fingerprint(self.profile)))
                    db.execute("UPDATE jobs SET llm_rationale_json=?", (data,))
                    current = revision(dict(db.execute("SELECT * FROM jobs WHERE id=1").fetchone()), self.profile)
                    db.execute("UPDATE tailored_cv_reports SET revision=?", (current,))
                jobs.promote_version(1, 2)
                from backend.pipeline.final_review import inspect

                with closing(connect()) as db, db:
                    self.assertFalse(inspect(db, 1, output, self.profile, 75)["errors"])
                for field, value, expected in (
                    ("algorithm", None, "Reevalúa"),
                    ("algorithm", "old", "Reevalúa"),
                    ("profile_revision", None, "Reevalúa"),
                    ("profile_revision", "old", "Reevalúa"),
                    ("remote_eligible", "incompatible", "geográfica"),
                    ("match_score", 0, "umbral"),
                ):
                    with self.subTest(field=field, value=value):
                        with closing(connect()) as db, db:
                            original = dict(db.execute("SELECT * FROM jobs WHERE id=1").fetchone())
                            raw = json.loads(original["llm_rationale_json"])
                            if field in ("algorithm", "profile_revision"):
                                raw[field] = value
                                db.execute("UPDATE jobs SET llm_rationale_json=?", (json.dumps(raw),))
                            elif field == "remote_eligible":
                                db.execute("UPDATE jobs SET remote_eligible=?", (value,))
                            else:
                                db.execute("UPDATE jobs SET match_score=?", (value,))
                            current = revision(dict(db.execute("SELECT * FROM jobs WHERE id=1").fetchone()), self.profile)
                            db.execute("UPDATE tailored_cv_reports SET revision=?", (current,))
                            errors = inspect(db, 1, output, self.profile, 75)["errors"]
                            self.assertTrue(any(expected in error for error in errors), errors)
                        with self.assertRaises(HTTPException) as rejected:
                            jobs.promote_version(1, 2)
                        self.assertIn(expected, rejected.exception.detail)
                        with closing(connect()) as db, db:
                            db.execute(
                                "UPDATE jobs SET llm_rationale_json=?,remote_eligible=?,match_score=?",
                                (original["llm_rationale_json"], original["remote_eligible"], original["match_score"]),
                            )
                            current = revision(dict(db.execute("SELECT * FROM jobs WHERE id=1").fetchone()), self.profile)
                            db.execute("UPDATE tailored_cv_reports SET revision=?", (current,))
                with closing(connect()) as db:
                    self.assertEqual(db.execute("SELECT status FROM jobs").fetchone()[0], "ready_for_review")
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual((output / "1.pdf").read_bytes(), self.good)

    def manual_fixture(self):
        from backend import migrations
        from backend.dynamic import fingerprint
        from backend.pipeline.review import Review, revision
        from backend.routers import review as router

        self.bullet.text = "Implemented Python API."
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(tmp) / "review.db"

        def connect():
            db = sqlite3.connect(path)
            db.row_factory = sqlite3.Row
            return db

        row = dict(self.row, status="unknown", evidence_ids=[])
        data = json.dumps(dict(requirements=[row], algorithm=VERSION, profile_revision=fingerprint(self.profile)))
        with closing(connect()) as db, db:
            migrations.migrate(db)
            db.execute("INSERT INTO companies VALUES(1,'Example','lever','example',1,NULL)")
            db.execute(
                """INSERT INTO jobs(id,company_id,external_id,title,location,url,description,content_hash,
                first_seen_at,status,match_score,remote_eligible,llm_rationale_json)
                VALUES(1,1,'1','Engineer','Mexico','https://example.org','Rust required','hash','now','scored',100,'confirmed',?)""",
                (data,),
            )
        change = Review(index=0, revision=revision("hash", data), decision="met", evidence_id=self.bullet.id, reason="Manual")
        self.enterContext(patch.object(router, "connect", connect))
        self.enterContext(patch.object(router, "load_profile", return_value=self.profile))
        return router, change, connect

    def test_manual_semantic_mismatch_rejected(self):
        router, change, connect = self.manual_fixture()
        for updates in ({}, {"force_override": True, "override_reason": "   "}):
            with self.subTest(updates=updates), self.assertRaises(HTTPException) as mismatch:
                router.review_requirement(1, change.model_copy(update=updates))
            self.assertEqual(mismatch.exception.detail["code"], "semantic_mismatch")
        with closing(connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM requirement_reviews").fetchone()[0], 0)

    def test_manual_override_records_reason(self):
        router, change, connect = self.manual_fixture()
        forced = change.model_copy(update={"force_override": True, "override_reason": "Reviewed by candidate"})
        self.assertEqual(router.review_requirement(1, forced)["decision"], "review")
        with closing(connect()) as db:
            saved = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
            self.assertTrue(saved["requirements"][0]["manual_override"])
            self.assertEqual(saved["verified_coverage"], 0)
            self.assertEqual(saved["evidence_adjusted_fit"], 0)
            self.assertTrue(saved["requires_review"])
            self.assertIn("Override manual: Reviewed by candidate", db.execute("SELECT reason FROM requirement_reviews").fetchone()[0])

    def refresh_manual_fixture_revision(self, change, connect):
        from backend.dynamic import fingerprint
        from backend.pipeline.review import revision

        with closing(connect()) as db, db:
            data = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
            data["profile_revision"] = fingerprint(self.profile)
            raw = json.dumps(data)
            db.execute("UPDATE jobs SET llm_rationale_json=?", (raw,))
        return change.model_copy(update={"revision": revision("hash", raw)})

    def test_confidential_evidence_never_overridden(self):
        router, change, connect = self.manual_fixture()
        project = self.profile.projects[0]
        project.confidential = True
        secret = project.bullets[0]
        secret.verified = True
        change = self.refresh_manual_fixture_revision(change, connect)
        forced = change.model_copy(update={"force_override": True, "override_reason": "Manual", "evidence_id": secret.id})
        with self.assertRaises(HTTPException) as rejected:
            router.review_requirement(1, forced)
        self.assertEqual(rejected.exception.detail["code"], "invalid_evidence")
        with closing(connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM requirement_reviews").fetchone()[0], 0)

    def test_nonexistent_and_unverified_evidence_never_overridden(self):
        router, change, connect = self.manual_fixture()
        self.bullet.verified = False
        change = self.refresh_manual_fixture_revision(change, connect)
        for key in (self.bullet.id, "not-a-real-bullet"):
            for force in (False, True):
                with self.subTest(key=key, force=force), self.assertRaises(HTTPException) as rejected:
                    router.review_requirement(
                        1, change.model_copy(update={"force_override": force, "override_reason": "Manual", "evidence_id": key})
                    )
                self.assertEqual(rejected.exception.detail["code"], "invalid_evidence")
        with closing(connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM requirement_reviews").fetchone()[0], 0)
