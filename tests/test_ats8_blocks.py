import json
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend import ats_diagnostics, mcp_ats3, mcp_cv, skill_gaps


class EvidenceTests(unittest.TestCase):
    def test_only_verified_mentions(self):
        requirements = [dict(quote="Python", quote_verified=True), dict(quote="Java", quote_verified=False)]
        self.assertEqual(mcp_ats3.affected_skills(requirements, {"python", "java"}), ["python"])

    def test_market_pairs(self):
        gaps = [({"python"}, 4), ({"java"}, 4), ({"sql"}, 1), ({"go", "php"}, 4)]
        jobs = [(dict(active=True, decision="review", id=i), 13, gaps, 0) for i in range(2)]
        allowed = {"python", "java", "sql", "go", "php"}
        self.assertEqual(skill_gaps.project_pairs(jobs, allowed), [("java", "python")])
        jobs[0][0]["active"] = False
        self.assertEqual(skill_gaps.project_pairs(jobs, allowed), [])

    def test_translation_requires_validation(self):
        bullet = SimpleNamespace(id="demo", es=None, text="Built a REST API with Python and PostgreSQL.")
        mcp_cv.validate_wording("Desarrollé una API REST con Python y PostgreSQL.", {bullet.id: bullet.text})
        self.assertEqual(mcp_cv.spanish_project_line(bullet, []), "Desarrollé una API REST con Python y PostgreSQL.")
        with patch.object(mcp_cv, "validate_wording") as check:
            self.assertEqual(mcp_cv.spanish_project_line(bullet, []), "Desarrollé una API REST con Python y PostgreSQL.")
            check.assert_called_once()
            check.side_effect = LookupError()
            self.assertIsNone(mcp_cv.spanish_project_line(bullet, []))
        bullet.text += " Used by 500 people."
        self.assertIsNone(mcp_cv.spanish_project_line(bullet, []))

    def test_comparison_is_version_specific(self):
        n = ats_diagnostics.MIN_GROUP
        bands = [
            dict(version=8, band="high", n=n, interviews=n),
            dict(version=8, band="low", n=n, interviews=0),
            dict(version=7, band="low", n=n, interviews=n),
        ]
        ats_diagnostics.compare_bands(bands)
        self.assertEqual(bands[0]["difference_pp"], 100)
        self.assertIsNone(bands[2]["difference_pp"])

    def test_reject_partial_filter_and_duplicate_jobs(self):
        self.assertEqual(mcp_ats3.requested_skills([" Python "]), {"python"})
        with self.assertRaises(LookupError):
            mcp_ats3.requested_skills(["Python and unknownstack"])
        with self.assertRaises(LookupError):
            mcp_ats3.preview_skill_changes([1, 1], ["Python"])

    def test_invalid_spanish_variant_does_not_hide_fallback(self):
        bullet = SimpleNamespace(es=" " * 3, variants={"es": "Implementé pruebas."}, text="Other")
        self.assertEqual(mcp_cv.spanish_project_line(bullet, []), "Implementé pruebas.")
        bullet.es = "x" * 521
        bullet.variants["es"] = "TODO_COMPLETAR"
        self.assertIsNone(mcp_cv.spanish_project_line(bullet, []))

    def test_legacy_outcomes_cannot_block_cv_preview(self):
        db = Mock()
        reports = ["{", "{}", '{"diagnosis":{"quality":85,"fit":{"score":82}}}', '{"diagnosis":{"quality":70,"fit":{"score":-1}}}']
        db.execute.return_value = [(i, raw, "pdf", None, None, "dev", 1, 1) for i, raw in enumerate(reports)]
        result = ats_diagnostics.outcomes(db)
        self.assertEqual(len(result["calibration"]), 1)
        self.assertEqual(result["calibration"][0]["version"], 3)
        self.assertIsNone(result["calibration"][0]["rate"])

    def test_batch_only_rechecks_current_matching_jobs(self):
        def job(revision, quote):
            data = dict(profile_revision=revision, requirements=[dict(quote=quote, quote_verified=True)])
            return dict(status="scored", llm_rationale_json=json.dumps(data))

        db = Mock()
        db.execute.return_value.fetchone.side_effect = [job("now", "Python"), job("old", "Python"), job("now", "Java"), None]
        new = dict(requirements=[dict(quote="Python", quote_verified=True)])
        with (
            patch.object(mcp_ats3, "reader", return_value=nullcontext(db)),
            patch.object(mcp_ats3, "load_profile"),
            patch.object(mcp_ats3, "fingerprint", return_value="now"),
            patch.object(mcp_ats3, "legacy_fingerprint", return_value="legacy"),
            patch.object(mcp_ats3.maintenance, "editable", return_value=True),
            patch.object(mcp_ats3, "prepare_batch", return_value=("stamp", "token", [({"id": 1}, new, {})])) as prepare,
        ):
            result = mcp_ats3.preview_skill_changes([1, 2, 3, 4], ["Python"])
        prepare.assert_called_once_with([1])
        self.assertEqual(result["job_ids"], [1])
        self.assertEqual(result["needs_reevaluation"], [2])
        self.assertEqual(result["skipped"], [4])
        self.assertEqual(result["revision"], "token")

    def test_numbered_tests_preserve_scope_and_stack(self):
        bullet = SimpleNamespace(id="project", es=None, text="Wrote 42 unit tests using Python and PostgreSQL.")
        self.assertEqual(mcp_cv.spanish_project_line(bullet, []), "Escribí 42 pruebas unitarias con Python y PostgreSQL.")
        self.assertIsNone(mcp_cv.spanish_project_line(bullet, ["Python"]))
        bullet.text = "Implemented 12 integration tests in Java."
        self.assertEqual(mcp_cv.spanish_project_line(bullet, []), "Implementé 12 pruebas de integración con Java.")
        bullet.text += " Planned 30 more."
        self.assertIsNone(mcp_cv.spanish_project_line(bullet, []))

    def test_malformed_optional_segments_preserve_valid_outcomes(self):
        db = Mock()
        raw = json.dumps(
            dict(
                diagnosis=dict(quality=85, fit=dict(score=91), version=8),
                screening=["old"],
                ats=dict(keywords=dict(percent="90%"), placement=True, summary_words="short"),
                strategy=["old"],
                language=42,
                project_ids=None,
                percent="80%",
            )
        )
        db.execute.return_value = [(1, raw, "pdf", stage, 1, "dev", 1, 1) for stage in ("hired", "rejected")]
        result = ats_diagnostics.outcomes(db)
        self.assertEqual(result["groups"][0]["fast_rejected"], 0)
        self.assertEqual(result["calibration"][0]["interviews"], 1)
        self.assertEqual(result["calibration"][0]["n"], 1)

    def test_combined_test_count_is_not_duplicated(self):
        bullet = SimpleNamespace(id="project", es=None, text="Wrote 36 unit and integration tests in Python.")
        self.assertEqual(mcp_cv.spanish_project_line(bullet, []), "Escribí 36 pruebas unitarias y de integración con Python.")
        bullet.text = "Wrote 30 unit and 6 integration tests in Python."
        self.assertIsNone(mcp_cv.spanish_project_line(bullet, []))

    def test_calibration_threshold_counts_jobs_not_events(self):
        db = Mock()
        raw = json.dumps(dict(diagnosis=dict(quality=90, version=8, fit=dict(score=96))))
        n = ats_diagnostics.MIN_GROUP
        rows = [(i, raw, "pdf", stage, 24, "dev", i, 1) for i in range(n) for stage in ("interview", "offer")]
        db.execute.return_value = rows[:-2]
        small = ats_diagnostics.outcomes(db)["calibration"][0]
        self.assertEqual(small["needed"], 1)
        self.assertIsNone(small["rate"])
        db.execute.return_value = rows
        mature = ats_diagnostics.outcomes(db)["calibration"][0]
        self.assertEqual((mature["n"], mature["rate"]), (n, 100))
