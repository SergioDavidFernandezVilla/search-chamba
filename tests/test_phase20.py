import json
import sys
import unittest
from unittest.mock import patch

import httpx
import test_phase19 as prior
from test_phase15 import isolated

from backend.history import VERSION
from backend.pipeline.strategy import evaluate


class Ranking(unittest.TestCase):
    def setUp(self):
        self.job = dict(
            status="ready_for_review",
            availability="active",
            remote_eligible="confirmed",
            strategy_hash="demo",
            strategy_ids=None,
            strategy_binding=None,
            strategy_channel="direct",
            strategy_referral="none",
        )
        self.analysis = dict(
            priority=80,
            decision="clear",
            seniority_and_scope_fit=15,
            requirements=[
                dict(kind="mandatory", status="met", evidence_ids=["a"]),
                dict(kind="learnable", status="missing", evidence_ids=[]),
                dict(kind="contract", status="met", evidence_ids=[]),
            ],
            cv_report=dict(sha256="demo", narrative=dict(sources={"a": "hash"})),
        )

    def rank(self, **updates):
        return evaluate(self.job | updates, self.analysis, {}, "{}")

    def test_breakdown(self):
        score = self.rank()
        self.assertEqual(score["parts"], dict(requirements=34, scope=15, cv=15, projects=0))
        self.assertEqual(score["score"], 64)
        self.assertEqual(score["priority"], 74)
        self.assertEqual(self.rank(strategy_referral="requested"), score)
        self.assertEqual(self.rank(strategy_referral="confirmed", strategy_channel="recruiter")["priority"], 79)
        self.assertEqual(self.rank(strategy_channel="inbound")["priority"], 76)
        self.assertEqual(self.rank(remote_eligible="likely")["priority"], 71)
        self.assertEqual(self.analysis["priority"], 80)

    def test_eligibility(self):
        for state in ["unknown", "unavailable", "closed", "expired"]:
            self.assertTrue(self.rank(availability=state)["review"])
        self.assertIsNone(self.rank(status="submitted"))
        for decision in ["blocked", "below", "review"]:
            self.analysis["decision"] = decision
            self.assertNotIn("priority", self.rank(strategy_referral="confirmed"))

    def test_fallback(self):
        self.analysis.pop("seniority_and_scope_fit")
        self.assertEqual(self.rank()["priority"], 80)
        self.assertIsNone(self.rank()["score"])


class Integration(unittest.IsolatedAsyncioTestCase):
    change = prior.Projects.change
    setUp = prior.Projects.setUp

    async def test_proof_and_channel(self):
        self.analysis["seniority_and_scope_fit"] = 16
        self.analysis["algorithm"] = VERSION
        with self.db as db:
            db.execute("UPDATE jobs SET llm_rationale_json=?", (json.dumps(self.analysis),))
            db.execute("INSERT INTO vacancy_checks(job_id,state,checked_at,cause) VALUES(1,'active','','demo')")
            db.execute("INSERT INTO job_channels VALUES(1,'referral',NULL,'confirmed',1)")
        self.change("save", project=prior.project(bullets=[]))
        self.change("select", ids=[1])
        fake = isolated(self.root)
        fake["backend.pipeline.scoring"] = type("Score", (), {"band": staticmethod(lambda _: "priority")})
        with (
            patch.dict(sys.modules, fake),
            patch("backend.pipeline.assessment.current_revision", return_value=self.analysis["profile_revision"]),
        ):
            from api_isolation import isolated_app

            app = isolated_app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:

                async def read():
                    job = (await client.get("/jobs")).json()[0]
                    self.assertFalse(any(k.startswith("strategy_") for k in job))
                    self.assertNotIn("example.org", str(job))
                    self.assertEqual(job["match_score"], 90)
                    result = job["analysis"]["strategy"]
                    detail = (await client.get("/jobs/1")).json()
                    self.assertEqual(result, detail["analysis"]["strategy"])
                    return result

                initial = await read()
                self.assertEqual(initial["parts"]["projects"], 0)
                self.assertEqual(initial["access"], 5)
                self.change("save", id=1, project=prior.project())
                self.assertTrue((await read())["review"])
                self.change("select", ids=[1])
                current = await read()
                self.assertEqual(current["parts"]["projects"], 15)
                self.assertEqual(current["priority"] - initial["priority"], 6)
