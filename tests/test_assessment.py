import unittest
from datetime import UTC, datetime, timedelta

from backend.pipeline.assessment import Requirement, audit, priority


class AdvancedScoring(unittest.TestCase):
    now = datetime(2026, 1, 12, tzinfo=UTC)

    def evaluate(self, kind="mandatory", status="met", quote="Go or Python", ids=("B1",), geo="confirmed", points=100, hours=5, gaps=None):
        req = Requirement(name="Backend", kind=kind, status=status, quote=quote, evidence_ids=list(ids), explanation="Ejemplo")
        rows = audit([req], ["Requires Go or Python"], {"B1": "Developed APIs using Python"})
        job = dict(remote_eligible=geo, match_score=points, published_at=(self.now - timedelta(hours=hours)).isoformat())
        return priority(job, dict(requirements=rows, missing_critical_requirements=gaps), 75, self.now)

    def test_critical_beats_perfect_score(self):
        for kind in ("mandatory", "contract"):
            result = self.evaluate(kind=kind, status="missing", ids=())
            self.assertEqual(result["decision"], "blocked")
            self.assertIsNone(result["priority"])
        self.assertEqual(self.evaluate(gaps=["Otra restricción"])["decision"], "blocked")

    def test_unknown_cannot_pass(self):
        for overrides in [dict(ids=("invented",)), dict(quote="Invented"), dict(status="unknown"), dict(geo="uncertain")]:
            self.assertEqual(self.evaluate(**overrides)["decision"], "review")
        self.assertEqual(priority(dict(match_score=98, remote_eligible="likely"), {}, 75)["decision"], "review")

    def test_optional(self):
        for kind in ("preferred", "learnable"):
            result = self.evaluate(kind=kind, status="missing", ids=())
            self.assertEqual(result["decision"], "clear")
            self.assertEqual(result["coverage"], 0)

    def test_ranking(self):
        self.assertEqual(self.evaluate(status="equivalent")["priority"], 100)
        self.assertEqual(self.evaluate(hours=24)["priority"], 97)
        self.assertEqual(self.evaluate(hours=72)["priority"], 94)
        self.assertEqual(self.evaluate(hours=168)["priority"], 90)
        self.assertEqual(self.evaluate(points=74)["decision"], "below")
        self.assertEqual(self.evaluate(points=75)["decision"], "clear")
        self.assertEqual(self.evaluate(geo="incompatible")["decision"], "blocked")


class AssessmentRevisionTests(unittest.TestCase):
    def test_legacy_assessment_requires_reevaluation(self):
        from backend.history import VERSION
        from backend.pipeline.assessment import outdated

        self.assertTrue(outdated({"requirements": []}))
        self.assertTrue(outdated({"requirements": [], "algorithm": VERSION}, "current"))
        self.assertFalse(outdated({"requirements": [], "algorithm": VERSION, "profile_revision": "current"}, "current"))

    def test_priority_rejects_missing_profile_revision(self):
        from backend.history import VERSION

        job = {"status": "scored", "match_score": 100, "remote_eligible": "confirmed"}
        result = priority(job, {"requirements": [], "algorithm": VERSION}, 75, revision="current")
        self.assertTrue(result["needs_reevaluation"])
        self.assertEqual(result["decision"], "review")
        self.assertIsNone(result["priority"])
