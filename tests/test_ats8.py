from unittest import TestCase

from backend.pipeline.ats8 import combinations, potential


class CoverageTests(TestCase):
    def test_coverage_beats_greedy(self):
        texts = {"a": "Python", "b": "Rust", "c": "Go"}
        rows = [dict(kind="mandatory", quote_verified=True, evidence_ids=list(keys)) for keys in ("ab", "ab", "ac", "ac", "b", "c")]
        plans = combinations(texts, rows, [], str.__contains__, 2, 12)
        self.assertEqual(set(plans[0]), {"b", "c"})
        self.assertEqual(plans, combinations(dict(reversed(list(texts.items()))), rows, [], str.__contains__, 2, 12))

    def test_budget_and_repetition(self):
        texts = {"a": "Rust", "b": "rust", "c": "PostgreSQL"}
        self.assertTrue(all(len(plan) == 1 for plan in combinations(texts, [], [], str.__contains__, 2, 9)))
        self.assertFalse(combinations(texts, [], [], str.__contains__, 2, 1))

    def test_ceiling(self):
        result = potential(dict(earned=4, possible=6, total=8, requirements=[]))
        self.assertEqual((result["profile_ceiling"], result["recoverable_points"]), (75, 25))
        self.assertIsNone(potential(dict(earned=0, possible=0, total=0, requirements=[]))["profile_ceiling"])

    def test_over_budget_rows_do_not_starve_shortlist(self):
        texts = {str(i): "Python " * 5 for i in range(64)}
        texts["ok"] = "Go"
        self.assertEqual(combinations(texts, [], ["Python"], str.__contains__, 1, 2), [["ok"]])

    def test_keep_shorter_plan_with_better_evidence(self):
        texts = {"a": "Python", "b": "Go", "c": "SQL"}
        rows = [dict(kind="mandatory", quote_verified=True, evidence_ids=["a"])]
        self.assertEqual(combinations(texts, rows, [], str.__contains__, 2, 6)[0], ["a"])
