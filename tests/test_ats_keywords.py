import unittest

from backend.pipeline.ats_keywords import scan


class KeywordScan(unittest.TestCase):
    def inspect(self, quote, text):
        return scan({"description": quote}, [{"kind": "mandatory", "quote": quote}] * 2, text)

    def test_groups_and_boundaries(self):
        report = self.inspect("Go/React and SQL, Java, C++ and C#", "React React PostgreSQL JavaScript C++ C#")
        self.assertEqual((report["found"], report["total"]), (3, 5))
        self.assertEqual(report["missing"], ["sql", "java"])
        self.assertEqual(self.inspect("Go and SQL", "Django and SQLAlchemy")["found"], 0)

    def test_semantics_separate_from_literal(self):
        result = self.inspect("full stack and Golang", "Full-stack Go")
        self.assertEqual(result["percent"], 0)
        self.assertTrue(all(r["equivalent"] for r in result["terms"]))
        self.assertEqual(self.inspect("user-facing web applications", "User-facing web\n applications")["percent"], 100)

    def test_avoid_fabricated_and_optional_terms(self):
        result = scan(
            {"description": "Python and GraphQL. Excellent communication."},
            [
                dict(quote="Python", kind="mandatory"),
                dict(quote="React", kind="mandatory"),
                dict(quote="GraphQL", kind="preferred"),
                dict(quote="Excellent communication", kind="mandatory"),
            ],
            "Python",
        )
        self.assertEqual(result["percent"], 100)
        self.assertEqual(result["total"], 1)
        self.assertFalse(result["context"][0]["found"])
        self.assertIsNone(scan({}, [], "")["percent"])
