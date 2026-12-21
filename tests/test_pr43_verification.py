"""Regression tests for the four scoped final consistency fixes."""

import json
import unittest
from contextlib import closing

import test_pr2_ats8_regressions as fixtures
from test_pr2_ats8_regressions import pdf_bytes, requirement

from backend.dynamic import fingerprint
from backend.history import VERSION
from backend.pipeline.assessment import priority
from backend.pipeline.assistant_cv import coverage
from backend.pipeline.ats_inventory import recover
from backend.pipeline.document_review import validate_ready
from backend.pipeline.review import revision


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.DocumentTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.profile = self.fixture.profile
        self.bullet = self.fixture.bullet
        self.bullet.text = "Implemented Python API."
        self.job = dict(
            id=1,
            title="Backend Engineer",
            description="Python required.",
            location="Mexico",
            status="scored",
            match_score=100,
            remote_eligible="confirmed",
            active=1,
            duplicate_of=None,
            sent_copy=False,
            availability="active",
        )

    def analysis(self, rows):
        return dict(algorithm=VERSION, profile_revision=fingerprint(self.profile), requirements=rows)

    def gate(self, job, data):
        return validate_ready(job, data, self.profile, 75, pdf_bytes(self.bullet.text), [self.bullet.id])

    def test_old_algorithm_invalidates_without_mutating_history(self):
        data = dict(self.analysis([requirement("Python", self.bullet.id)]), algorithm="14.0")
        before = json.dumps(data, sort_keys=True)
        rank = priority(self.job, data, 75, revision=fingerprint(self.profile))
        self.assertTrue(rank["needs_reevaluation"])
        self.assertEqual(rank["decision"], "review")
        for field in ("priority", "verified_coverage", "evidence_adjusted_fit"):
            self.assertIsNone(rank[field])
        self.assertEqual(rank["historical_verified_coverage"], 100)
        self.assertEqual(rank["historical_evidence_adjusted_fit"], 100)
        self.assertEqual(json.dumps(data, sort_keys=True), before)
        self.assertTrue(self.gate(self.job, data)["errors"])

    def test_explicit_mandatory_context_and_misclassification(self):
        for clause, preferred_row, expected in (
            ("You must know Rust.", False, "review"),
            ("Rust obligatorio.", False, "review"),
            ("Rust preferred.", False, "clear"),
            ("Rust is a plus.", False, "clear"),
            ("Rust required.", True, "review"),
        ):
            with self.subTest(clause=clause, preferred_row=preferred_row):
                job = dict(self.job, description="Python required. " + clause)
                rows = [requirement("Python", self.bullet.id)]
                if preferred_row:
                    rows.append(dict(requirement("Rust", self.bullet.id), kind="preferred", status="unknown", evidence_ids=[]))
                result = recover(job, self.analysis(rows), self.profile)
                self.assertEqual(result["decision"], expected)
                self.assertEqual(bool(self.gate(job, result)["errors"]), expected == "review")
                self.assertFalse(result["blockers"])
                if expected == "review":
                    self.assertIn("Rust", " ".join(result["pending"]))

    def test_pending_or_respects_individual_and_group_overrides(self):
        job = dict(self.job, description="Python required. Rust or Go required.")
        data = self.analysis([requirement("Python", self.bullet.id)])
        for overrides, expected in (
            ({"Go": "ignored"}, "review"),
            ({"Rust": "ignored", "Go": "ignored"}, "clear"),
            ({"Go / Rust": "ignored"}, "clear"),
        ):
            with self.subTest(overrides=overrides):
                checked = recover(job, dict(data, keyword_overrides=overrides), self.profile)
                self.assertEqual(checked["decision"], expected)
                self.assertEqual(bool(self.gate(job, checked)["errors"]), expected == "review")
                if expected == "review":
                    self.assertIn("rust", " ".join(checked["pending"]).lower())
                    self.assertNotIn("Go", " ".join(checked["pending"]))

    def test_degree_manual_and_automatic_use_profile(self):
        self.profile.education = "Bachelor's degree in Computer Science"
        router, change, connect = self.fixture.manual_fixture()
        quote = "Bachelor's degree in Computer Science required"
        job = dict(self.job, description=quote)
        row = dict(requirement("Computer Science degree", self.bullet.id), quote=quote, status="unknown", evidence_ids=[])
        data = self.analysis([row])
        automatic = recover(job, data, self.profile)
        self.assertEqual(automatic["requirements"][0]["evidence_relation"], "education")
        self.assertEqual(automatic["verified_coverage"], 100)
        raw = json.dumps(data)
        with closing(connect()) as db, db:
            db.execute("UPDATE jobs SET llm_rationale_json=?,description=?", (raw, quote))
        result = router.review_requirement(1, change.model_copy(update={"revision": revision("hash", raw), "evidence_id": ""}))
        self.assertEqual(result["decision"], "clear")
        with closing(connect()) as db:
            saved = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
        self.assertEqual(saved["verified_coverage"], 100)
        self.assertEqual(saved["requirements"][0]["evidence_relation"], "education")
        self.assertFalse(saved["requirements"][0]["manual_override"])
        self.assertEqual(saved["requirements"][0]["evidence_ids"], [])
        self.assertEqual(recover(job, saved, self.profile)["verified_coverage"], 100)

    def test_unconfirmed_override_retained_on_local_reevaluation(self):
        router, change, connect = self.fixture.manual_fixture()
        router.review_requirement(1, change.model_copy(update={"force_override": True, "override_reason": "Manual"}))
        with closing(connect()) as db:
            saved = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
        job = dict(self.job, description="Rust required")
        checked = recover(job, saved, self.profile)
        row = checked["requirements"][0]
        self.assertTrue(row["manual_override"])
        self.assertEqual(row["reviewed_at"], saved["requirements"][0]["reviewed_at"])
        self.assertEqual(checked["verified_coverage"], 0)
        self.assertEqual(checked["decision"], "review")
        self.assertEqual(checked["matched_requirements"], [])
        self.assertEqual(coverage(job, checked["requirements"], {self.bullet.id: (self.bullet.text, self.bullet.text)})["percent"], 0)
        self.assertTrue(self.gate(job, checked)["errors"])
        fresh = self.analysis([dict(requirement("Rust", self.bullet.id), status="unknown", evidence_ids=[])])
        rescored = recover(dict(job, llm_rationale_json=json.dumps(saved)), fresh, self.profile)
        self.assertTrue(rescored["requirements"][0]["manual_override"])
        self.assertEqual(rescored["verified_coverage"], 0)
        self.bullet.text = "Implemented Rust API."
        confirmed = recover(job, checked, self.profile)
        self.assertFalse(confirmed["requirements"][0].get("manual_override"))
        self.assertEqual(confirmed["verified_coverage"], 100)
        with closing(connect()) as db:
            self.assertIn("Override manual: Manual", db.execute("SELECT reason FROM requirement_reviews").fetchone()[0])
