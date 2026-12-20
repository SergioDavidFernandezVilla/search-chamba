import unittest
from types import SimpleNamespace as NS

from backend.mcp_cv import Draft
from backend.pipeline import ats4, ats6
from backend.pipeline.ats_keywords import scan
from scripts.ats_benchmark import counts, summary


class ATS6Tests(unittest.TestCase):
    def test_project_visibility_does_not_change_fit_weights(self):
        from backend.ats_diagnostics import competitiveness

        row = dict(kind="mandatory", category="technical", state="included", evidence_ids=["a"])
        report = dict(requirements=[row], ats=dict(keywords=dict(low_confidence=True)))
        base = competitiveness(report, 75)
        report["project_bullets"] = ["p"]
        self.assertEqual(competitiveness(report, 75)["score"], base["score"])

    def test_scope(self):
        for q, required, optional in [
            ("JavaScript (TypeScript is a plus)", "javascript", "typescript"),
            ("Python and technologies such as Docker", "python", "docker"),
            ("SQL and cloud deployment (AWS preferred)", "sql", "aws"),
        ]:
            rows = scan(dict(description=q), [dict(kind="mandatory", quote=q)], "")["terms"]
            kinds = {row["term"]: row["kind"] for row in rows}
            self.assertEqual(kinds[required], "mandatory")
            self.assertIn(kinds[optional], ["preferred", "alternative"])

    def test_grafana_k6_does_not_satisfy_grafana_dashboard_requirement(self):
        quote = "Experience with Grafana dashboards and Grafana k6."
        rows = scan(dict(description=quote), [dict(kind="mandatory", quote=quote)], "Ran load tests with Grafana k6.")["terms"]
        hits = {r["term"]: bool(r["hit"]) for r in rows}
        self.assertTrue(hits["k6"])
        self.assertFalse(hits["grafana"])

    def test_discovery_is_not_proof(self):
        job = dict(description="Distributed systems and automated testing")
        signals = ats6.discovery(
            job, [dict(quote="automated testing")], {"a": "Used Playwright.", "b": "Never used Kafka.", "c": "Built transactional queues."}
        )
        self.assertEqual(
            [(s["status"], s["source"], s["candidates"]) for s in signals], [("review", "listing", ["c"]), ("review", "citation", ["a"])]
        )
        self.assertEqual(ats6.discovery({}, [dict(quote="automated testing")], {"a": "Playwright"}), [])

    def test_sections_count_once(self):
        core = [dict(term="python", backed=True), dict(term="java", backed=False)]
        draft = NS(summary="Python", skills=["Java"], headline="Engineer")
        placement = ats6.placement(core, {"a": "Python Python", "b": "Python", "p": "Python"}, {"p"}, draft, ats4.literal)
        self.assertEqual(placement["counts"]["experience"], 1)
        self.assertEqual(placement["score"], 80)
        self.assertEqual(placement["total"], 1)

    def test_variants_are_grounded(self):
        profile = NS(
            experiences=[
                NS(bullets=[NS(id="a", text="Implemented Python.", verified=True), NS(id="b", text="Passed 100 tests.", verified=True)])
            ],
            projects=[NS(confidential=False, bullets=[NS(id="p", text="Used Playwright.", verified=True)])],
        )
        d = Draft(
            headline="Software Engineer",
            summary="Built and tested software with Python.",
            language="en",
            skills=["Python"],
            bullets=[dict(id=x) for x in "abp"],
        )
        q = "Python and automated testing"
        variants = list(ats6.variants(d, d, profile, dict(description=q), [dict(quote=q, kind="mandatory")], ats4.literal, ats4.MEASURE))
        self.assertTrue(any(v.projects_first for v in variants))
        self.assertTrue(any(v.bullets[0].id == "b" for v in variants))
        self.assertEqual(len({v.model_dump_json(exclude={"strategy"}) for v in variants}), len(variants))
        for v in variants:
            self.assertEqual(sorted(b.id for b in v.bullets), list("abp"))
            self.assertFalse(any(b.wording for b in v.bullets))
        self.assertEqual([b.id for b in d.bullets], list("abp"))

    def test_learning_ignores_uncertainty_and_old_versions(self):
        def sample(ver, signal):
            return dict(version=ver, label="projects", dimension="Estrategia", signal=signal, delta=14)

        self.assertEqual(ats6.strategy_prior([sample(5, "higher"), sample(6, "uncertain")], 6), {})
        self.assertEqual(ats6.strategy_prior([sample(6, "higher")], 6), {"projects": 14})

    def test_micro_average(self):
        scores = summary([counts({"a", "b"}, {"b", "c"}), counts({"c"}, {"c"})])
        self.assertEqual((scores["tp"], scores["fp"], scores["fn"], scores["f1"]), (2, 1, 1, 66.67))
