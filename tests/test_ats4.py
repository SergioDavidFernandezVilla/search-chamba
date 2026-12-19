import unittest
from types import SimpleNamespace as NS

from backend.ats_diagnostics import destination
from backend.mcp_cv import Draft, validate_wording
from backend.pipeline.ats4 import inventory, novel, optimize_lines, rank
from backend.pipeline.ats_keywords import scan


class ATS4(unittest.TestCase):
    def test_aliases_in_rewrites(self):
        for short, long in [
            ("Postgres", "PostgreSQL"),
            ("K8s", "Kubernetes"),
            ("Golang", "Go"),
            ("NodeJS", "Node.js"),
            ("Google Cloud Platform", "GCP"),
        ]:
            for a, b in [(short, long), (long, short)]:
                with self.subTest(a=a, b=b):
                    validate_wording(f"Used {a}.", {"x": f"Used {b}."})
                    with self.assertRaises(LookupError):
                        validate_wording(f"Used {a}.", {"x": "Built a Python application."})
        with self.assertRaises(LookupError):
            validate_wording("Used Kubernetes.", {"x": "Never used K8s."})

    def check(self, quote, text, extra=""):
        return scan({"description": quote + extra}, [dict(kind="mandatory", quote=quote)], text)

    def test_exact_vs_semantic(self):
        k = self.check("Python, PostgreSQL and Kubernetes", "Python Postgres K8s")
        self.assertEqual((k["percent"], k["conceptual_percent"]), (33, 100))
        self.assertEqual(k["reformulate"], ["postgresql", "kubernetes"])
        self.assertEqual(k["concepts_missing"], [])

    def test_uncited(self):
        q = "Python, SQL and Docker"
        k = self.check(q, q, ". Required Kafka.")
        self.assertEqual(k["percent"], 75)
        self.assertEqual(k["missing"], ["kafka"])
        k = self.check(q, q, ". Our team also uses Kafka.")
        self.assertTrue(k["low_confidence"])
        self.assertIn("kafka", k["review"])

    def test_priorities(self):
        for q in [
            "Python and SQL. Docker is optional.",
            "Python and SQL, Docker is optional.",
            "Python y SQL. Docker es opcional.",
            "Python and SQL; bonus: Docker.",
        ]:
            k = self.check(q, "Python SQL")
            self.assertEqual(k["total"], 2, q)
            self.assertEqual(k["terms"][-1]["kind"], "preferred")
        self.assertEqual(len(self.check("Python. Docker not required.", "Python")["terms"]), 1)

    def test_novel(self):
        self.assertIn("NewLibrary", novel({"description": "Requires NewLibrary."}, []))

    def test_reject_unsupported(self):
        for claim in [
            "Designed test cases.",
            "Maintained test suites.",
            "Performed regression testing.",
            "Built mobile apps.",
            "Used Kubernetes.",
            "Verified 800 tests.",
        ]:
            with self.subTest(claim=claim), self.assertRaises(LookupError):
                validate_wording(claim, {"x": "Passed 55/55 CTest suites."})

    def test_optimization_grounding(self):
        source = "Passed 55/55 CTest suites."
        profile = NS(
            experiences=[NS(bullets=[NS(id="a", text=source, verified=True), NS(id="b", text="Used Redis.", verified=False)])],
            projects=[NS(confidential=True, bullets=[NS(id="c", text="Used Go.", verified=True)])],
        )
        q = "Experience with test suites"
        job = {"description": q, "title": "QA Engineer"}
        self.assertEqual(list(inventory(profile, job)), ["a"])
        draft = Draft(
            language="en",
            headline="Software testing",
            summary="Verified the original test results.",
            skills=["CTest"],
            bullets=[{"id": "a"}],
        )
        result = optimize_lines(draft, profile, job, [dict(kind="mandatory", quote=q, status="unknown", evidence_ids=[])])
        self.assertEqual(result.bullets[0].wording, "Passed 55/55 test suites with CTest.")
        self.assertFalse(draft.bullets[0].wording)
        validate_wording(result.bullets[0].wording, {"a": source})

    def test_gate_before_score(self):
        def candidate(valid, points):
            return dict(
                ats=dict(
                    document_pass=valid, keywords=dict(supported_found=1, found=1), top_evidence=1, writing=dict(early_metrics=1), edits=[]
                ),
                earned=points,
                diagnosis=dict(quality=points),
            )

        self.assertGreater(rank(candidate(True, 5)), rank(candidate(False, 100)))
        self.assertGreater(rank(candidate(True, 6)), rank(candidate(True, 5)))

    def test_unknown_destination(self):
        self.assertIsNone(destination("https://himalayas.app/job")[0])
        self.assertEqual(destination("https://jobs.lever.co/acme")[0], "Lever")
