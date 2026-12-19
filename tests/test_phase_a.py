import unittest
from datetime import UTC, datetime, timedelta

import yaml

from backend.pipeline.ghost_filter import blocked, classify, reject
from backend.settings import ROOT


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(UTC)
        self.job = dict(company_id=1, title="API Engineer", location="Mexico", description="Build services", published_at=self.now)

    def test_roles(self):
        for t in ["Forward Deployed Engineer", "API Engineer", "Site Reliability Engineer", "Platform Engineer", "Applied AI Engineer"]:
            self.assertIsNone(reject(dict(self.job, title=t)))
        for t in ["Sales Manager", "Android Developer", "UX Designer", "Manual QA", "HR"]:
            self.assertEqual(reject(dict(self.job, title=t)), "unrelated_role")

    def test_block(self):
        policy = yaml.safe_load((ROOT / "config/blocklist.example.yaml").read_text(encoding="utf8"))
        for args in [dict(company="Example Orbit"), dict(board_token="exampleorbit"), dict(domain="careers.orbit.example")]:
            self.assertEqual(blocked(args, policy), "talent_pool")
        self.assertEqual(blocked(dict(board_token="quasar", title="Contributor"), policy), "ai_training_gig")
        self.assertIsNone(blocked(dict(company="Example Quasar", title="API Engineer"), policy))

    def test_ghost(self):
        for text, reason in [("Join our Talent Network", "talent_pool"), ("LLM Trainer", "ai_training_gig")]:
            self.assertEqual(reject(dict(self.job, description=text)), reason)
        self.assertEqual(reject(dict(self.job, created_at=self.now - timedelta(days=31), updated_at=self.now)), "ghost_job_suspected")

    def test_location(self):
        rows = [dict(self.job, id=i, location=loc) for i, loc in enumerate(["Colombia", "LATAM", "Mexico", "Americas", "Global"], 1)]
        self.assertEqual(classify(rows), ({}, {1: 3, 2: 3, 4: 3, 5: 3}))
        self.assertEqual(classify(rows[:2])[1], {1: 2})

    def test_repost(self):
        rows = [dict(self.job, id=i) for i in range(3)]
        self.assertFalse(classify(rows[:2])[0])
        self.assertEqual(classify(rows)[0], dict.fromkeys(range(3), "repost_loop"))


class ScoringTests(unittest.TestCase):
    def test_or(self):
        from types import SimpleNamespace

        from backend.pipeline.scoring import resolve_or

        profile = SimpleNamespace(skills=[SimpleNamespace(items=["Go", "Python", "AWS"])])
        for text, expected in [
            ("Java or Go", "Go"),
            ("Python/Go", "Python"),
            ("AWS or GCP", "AWS"),
            ("AWS or GCP or Azure", "AWS"),
            ("Java and/or Go", "Go"),
            ("Java or Rust", "Java or Rust"),
        ]:
            self.assertEqual(resolve_or(text, profile)[0], expected)

    def test_bands(self):
        from backend.pipeline.scoring import band

        self.assertEqual(
            [band(x) for x in [0, 54, 55, 59, 60, 74, 75, 84, 85, 100]],
            [s for s in ["low", "stretch", "review_manual", "recommended", "priority"] for _ in range(2)],
        )

    def test_geo(self):
        from types import SimpleNamespace

        from backend.pipeline.scoring import geographic_check

        for loc, text, expected in [
            ("Remote, APAC", "We hire globally", "incompatible"),
            ("Remote", "Remote", "uncertain"),
            ("London", "GMT-5 to GMT+8 timezones required", "uncertain"),
            ("Remote, AMER", "Remote", "likely"),
            ("Mexico", "Remote", "confirmed"),
        ]:
            result = SimpleNamespace(remote_eligible="confirmed", geo_evidence=text)
            self.assertEqual(geographic_check(dict(location=loc, description=text), result).remote_eligible, expected)
