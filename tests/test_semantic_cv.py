import unittest
from types import SimpleNamespace

from backend.pipeline.assistant_cv import coverage
from backend.pipeline.ats_keywords import scan
from backend.pipeline.capabilities import capability


class SemanticCV(unittest.TestCase):
    def review(self, q, facts, **options):
        req = dict(name=q, quote=q, status="unknown", kind="mandatory", evidence_ids=[], explanation="")
        req.update(options)
        cv = SimpleNamespace(education="", experiences=[], languages={}, skills=[])
        return coverage({"description": q}, [req], facts, cv, cv)

    def test_comparison_requires_result(self):
        q = "Strong analytical, logical reasoning and problem-solving skills"
        fact = "Tested 500 operations against a baseline with 0 errors."
        self.assertEqual(self.review(q, {"a": (fact, fact)})["percent"], 100)
        self.assertEqual(self.review(q, {"a": (fact, None)})["percent"], 0)
        self.assertEqual(self.review(q, {"a": ("Used SQL", fact)})["percent"], 0)
        self.assertEqual(self.review(q, {"a": (fact, fact)}, status="missing")["percent"], 0)
        self.assertIsNone(capability(q, {"a": "Never tested 100 errors against a baseline."}, ""))

    def test_partial_without_crediting_scope(self):
        for q, fact in (
            ("Build scalable, fault-tolerant products", "Tested duplicate webhooks."),
            ("Security and design for web and mobile apps", "Delivered web applications to clients."),
            ("Develop and maintain test suites", "Passed 10 CTest suites."),
        ):
            with self.subTest(q=q):
                r = self.review(q, {"a": (fact, fact)})
                self.assertEqual((r["percent"], r["inclusive_percent"]), (0, 50))
                self.assertEqual(self.review(q, {"a": (fact, None)})["partial_count"], 0)
                self.assertEqual(self.review(q, {"a": ("Unrelated", fact)})["partial_count"], 0)
                self.assertEqual(self.review(q, {"a": (fact, fact)}, kind="contract")["partial_count"], 0)

    def test_no_conflation(self):
        q = "Strong mathematical and technical background"
        self.assertIsNone(capability(q, {"a": "Used Vulkan with 55 CTest suites."}, ""))
        self.assertIsNone(capability(q + " in production", {"a": "Implemented Fourier engine PSNR 42 CTest."}, ""))
        self.assertIsNone(capability("Develop and maintain test suites", {"a": "Verified 50 CTest suites."}, ""))

    def test_combination(self):
        q = "Full-stack with some combination of Python, React, Django and React Native"
        result = scan({"description": q}, [dict(kind="mandatory", quote=q)], "Full-stack React Python")
        self.assertEqual(result["total"], 1)
        self.assertTrue(result["low_confidence"])
        self.assertEqual(set(result["alternatives_found"]), {"react", "python"})
        self.assertNotIn("react native", result["missing"])
