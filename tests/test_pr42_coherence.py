"""Regression cases from the ATS 8.0 coherence audit."""

import json
import unittest
from contextlib import closing, nullcontext
from unittest.mock import patch

import test_pr2_ats8_regressions as fixtures
from fastapi import HTTPException
from test_pr2_ats8_regressions import pdf_bytes, requirement

from backend import mcp_cv
from backend.dynamic import fingerprint
from backend.history import VERSION
from backend.pipeline.assessment import Requirement, audit, current_revision, outdated, priority
from backend.pipeline.assistant_cv import coverage
from backend.pipeline.ats_inventory import recover
from backend.pipeline.cv_quality import inspect_text
from backend.pipeline.document_review import validate_ready
from backend.pipeline.review import revision
from backend.pipeline.tailor import Plan, select


class CoherenceTests(unittest.TestCase):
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

    def test_preview_recovers_omitted_employment_evidence(self):
        profile = self.profile
        profile.projects = []
        rare = profile.experiences[0].bullets[1]
        rare.text = "Implemented Rust API."
        rare.verified = True
        job = dict(self.job, description="Rust required.")
        analysis = self.analysis([requirement("Rust", rare.id)])
        draft = mcp_cv.Draft(
            language="en",
            headline="Backend Engineer",
            summary="Software engineer building reliable backend applications.",
            skills=["Python"],
            bullets=[mcp_cv.Line(id=self.bullet.id)],
        )
        rendered = []

        def build(job, profile, analysis, draft, *args, **kwargs):
            ids = [line.id for line in draft.bullets]
            rendered.append(ids)
            report = coverage(
                job,
                analysis["requirements"],
                {b.id: (b.text, b.text if b.id in ids else None) for g in profile.experiences for b in g.bullets if b.verified},
                profile,
                profile,
            )
            return None, dict(report, diagnosis={"version": 8}, strategy=draft.strategy), None, None

        with (
            patch.object(mcp_cv, "reader", side_effect=lambda: nullcontext(None)),
            patch.object(mcp_cv, "context", return_value=(job, profile, analysis)),
            patch.object(mcp_cv, "revision", return_value="r"),
            patch.object(mcp_cv, "build", side_effect=build),
            patch.object(mcp_cv, "render_pdf"),
            patch.object(mcp_cv.ats2, "outcomes", return_value={"learning": []}),
            patch.object(mcp_cv, "public_report", side_effect=lambda r: r),
            patch.object(mcp_cv.ats4, "rank", side_effect=lambda r: (True, r["earned"])),
            patch.object(mcp_cv.ats6, "strategy_prior", return_value={}),
        ):
            result = mcp_cv.preview_cv(1, "r", [draft], evolve=True)
        self.assertIn([rare.id], rendered)
        self.assertEqual(result["variants"][result["best_index"]]["report"]["percent"], 100)

    def test_split_clause_manual_and_automatic_agree(self):
        router, change, connect = self.fixture.manual_fixture()
        second = self.profile.experiences[0].bullets[1]
        second.text = "Optimized PostgreSQL queries."
        quote = "Python and PostgreSQL required"
        rows = [dict(requirement(n, k), quote=quote) for n, k in (("Python", self.bullet.id), ("PostgreSQL", second.id))]
        facts = {self.bullet.id: self.bullet.text, second.id: second.text}
        checked = audit(
            [Requirement.model_validate({k: r[k] for k in Requirement.model_fields if k in r}) for r in rows],
            [quote],
            facts,
        )
        self.assertEqual([r["status"] for r in checked], ["met", "met"])
        checked[0].update(status="unknown", evidence_ids=[])
        raw = json.dumps(self.analysis(checked))
        with closing(connect()) as db, db:
            db.execute("UPDATE jobs SET llm_rationale_json=?,description=?", (raw, quote))
        result = router.review_requirement(1, change.model_copy(update={"revision": revision("hash", raw)}))
        self.assertEqual(result["decision"], "clear")
        with closing(connect()) as db:
            saved = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
        self.assertFalse(saved["requirements"][0]["manual_override"])
        self.assertEqual(saved["verified_coverage"], 100)

    def test_override_never_credits_semantic_coverage_or_document(self):
        router, change, connect = self.fixture.manual_fixture()
        result = router.review_requirement(1, change.model_copy(update={"force_override": True, "override_reason": "Manual"}))
        self.assertEqual(result["decision"], "review")
        with closing(connect()) as db:
            saved = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
        self.assertEqual((saved["verified_coverage"], saved["evidence_adjusted_fit"]), (0, 0))
        cv = select(
            self.profile,
            Plan(experiences=[self.profile.experiences[0].id], projects=[], bullets=[self.bullet.id], skills=["Python"], answers=[]),
        )
        body = [
            cv.personal["email"],
            *cv.links.values(),
            "Summary",
            "Technical skills",
            "Python",
            "Experience",
            self.bullet.text,
            "Education",
            cv.education,
        ]
        self.assertTrue(inspect_text("\n".join(body), cv, saved["requirements"])["errors"])
        final = validate_ready(
            dict(self.job, description="Rust required"),
            saved,
            self.profile,
            75,
            pdf_bytes(*body),
            [self.bullet.id],
        )
        self.assertTrue(final["errors"])

    def test_omitted_mandatory_is_review_not_blocked_and_optional_is_clear(self):
        for quote, expected in (
            ("Proficiency in Rust is required for this position.", "review"),
            ("Rust proficiency is preferred for this position.", "clear"),
            ("Experience with Rust is a plus.", "clear"),
        ):
            with self.subTest(quote=quote):
                job = dict(self.job, description="Python required. " + quote)
                data = recover(job, self.analysis([requirement("Python", self.bullet.id)]), self.profile)
                self.assertEqual(data["decision"], expected)
                self.assertEqual(data["verified_coverage"], 100)
                self.assertEqual(bool(data["pending"]), expected == "review")
                self.assertFalse(data["blockers"])
                gate = validate_ready(job, data, self.profile, 75, pdf_bytes(self.bullet.text), [self.bullet.id])
                self.assertEqual(bool(gate["errors"]), expected == "review")
                if expected == "review":
                    self.assertIn("Rust", " ".join(data["pending"]))
                    rank = priority(job, dict(data, keyword_overrides={"rust": "ignored"}), 75, revision=fingerprint(self.profile))
                    self.assertEqual(rank["decision"], "clear")

    def test_omitted_term_in_shared_mandatory_quote(self):
        quote = "Python and Rust required"
        job = dict(self.job, description=quote)
        data = recover(job, self.analysis([dict(requirement("Python", self.bullet.id), quote=quote)]), self.profile)
        self.assertEqual(data["decision"], "review")
        self.assertIn("Rust", " ".join(data["pending"]))
        self.assertFalse(data["blockers"])

    def test_unavailable_profile_and_stale_manual_review_fail_closed(self):
        data = self.analysis([requirement("Python", self.bullet.id)])
        self.assertTrue(outdated(data, None))
        with patch("backend.profile.load_profile", side_effect=FileNotFoundError):
            ranked = priority(self.job, data, 75, revision=current_revision())
        self.assertTrue(ranked["needs_reevaluation"])
        self.assertIsNone(ranked["priority"])
        self.assertIsNone(ranked["verified_coverage"])
        self.assertIsNone(ranked["evidence_adjusted_fit"])
        self.assertEqual(ranked["decision"], "review")
        router, change, connect = self.fixture.manual_fixture()
        with patch.object(router, "load_profile", side_effect=FileNotFoundError), self.assertRaises(HTTPException) as unavailable:
            router.review_requirement(1, change)
        self.assertEqual(unavailable.exception.status_code, 409)
        for metadata in ({}, {"profile_revision": "old", "algorithm": VERSION}):
            with closing(connect()) as db, db:
                raw = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
                raw.pop("algorithm", None)
                raw.pop("profile_revision", None)
                raw.update(metadata)
                raw = json.dumps(raw)
                db.execute("UPDATE jobs SET llm_rationale_json=?", (raw,))
            with self.assertRaises(HTTPException) as stale:
                router.review_requirement(1, change.model_copy(update={"revision": revision("hash", raw)}))
            self.assertEqual(stale.exception.status_code, 409)
        with closing(connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM requirement_reviews").fetchone()[0], 0)
