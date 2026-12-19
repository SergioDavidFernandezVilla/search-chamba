import json
import sys
import unittest
from unittest.mock import patch

import httpx
import test_phase18 as prior
from fastapi import HTTPException
from test_phase15 import isolated

from backend.pipeline import claims, form_questions

FACT = {"a": "Reduced API latency by 30% and memory usage by 15% using Redis."}


class SemanticChecks(unittest.TestCase):
    def test_metric_swap(self):
        for text in [
            "Reduced memory usage by 30%.",
            "Reduje la latencia en un 15%.",
            "Reduced latency by 30 ms.",
            "Increased latency by 30%.",
            "Reduced latency to 30%.",
            "Reduced latency by 32%.",
        ]:
            with self.subTest(text=text):
                self.assertTrue(claims.audit(text, FACT)["errors"])
        self.assertFalse(claims.audit("Reduje el uso de memoria en un 15%.", FACT)["errors"])

    def test_context(self):
        self.assertTrue(claims.audit("Reduced inference latency by 30%.", FACT)["errors"])
        self.assertTrue(claims.audit("Reduced latency by 30%.", {"b": "Reduced latency by up to 30%."})["errors"])
        facts = {"a": "Reduced latency from 90 ms to 30 ms."}
        self.assertFalse(claims.audit("Reduje la latencia de 90 ms a 30 ms.", facts)["errors"])
        self.assertTrue(claims.audit("Reduced latency by 30 ms.", facts)["errors"])
        self.assertFalse(claims.audit("Reduje la latencia en un 12,5%.", {"a": "Reduced latency by 12.5%."})["errors"])

    def test_roles(self):
        facts = {"a": "Helped test a prototype with Python."}
        for text in ["I led the project.", "Lo implementé en producción.", "I built it single-handedly.", "I was the tech lead."]:
            with self.assertRaises(HTTPException):
                form_questions.checked(text, ["a"], facts)
        self.assertFalse(claims.audit("I would deploy it to production.", facts)["errors"])
        self.assertTrue(claims.audit("I led the migration.", {"a": "I never led a migration."})["errors"])

    def test_only_cited(self):
        facts = {**FACT, "b": "I tested Python."}
        result = claims.audit("Reduced latency by 30% using Python.", facts)
        self.assertTrue(result["warnings"])
        with self.assertRaises(HTTPException):
            form_questions.checked("Reduced latency by 30%.", ["b"], facts)
        self.assertNotIn("I tested", json.dumps(result))
        self.assertTrue(claims.audit("I used Redis.", {"a": "Built the system without Redis."})["errors"])
        self.assertTrue(claims.audit("I built it.", {"a": "Helped the team build it."})["warnings"])
        self.assertTrue(claims.audit("Tested v4.", {"a": "Tested v2."})["errors"])

    def test_summary(self):
        p = dict(
            proof={"Redis": "a", "Python": "b"},
            story={"lead": "a"},
            summary="I reduced latency by 30%.",
            pitch_es="Reduje la latencia en un 15%.",
        )
        result = claims.presentation(p, {**FACT, "b": "Reduced latency by 15%."})
        self.assertEqual(result["measurements"], 2)
        self.assertTrue(result["errors"])


class ReviewFlow(unittest.IsolatedAsyncioTestCase):
    setUp = prior.Preflight.setUp
    save = prior.Preflight.save

    async def test_editor_and_final(self):
        fake = isolated(self.root)
        fake["backend.profile"].load_profile = lambda: self.profile
        fake["backend.pipeline.scoring"] = type("Score", (), {"band": staticmethod(lambda _: "priority")})
        with patch.dict(sys.modules, fake):
            from api_isolation import isolated_app

            app = isolated_app()
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), headers={"X-Chamba": "1"}, base_url="http://testserver"
            ) as client:
                path = "/jobs/1"
                job = (await client.get(path)).json()
                body = dict(
                    question=self.answer["question"],
                    revision=job["answers_revision"],
                    language="en",
                    draft="I reduced costs by 20%.",
                    evidence_ids=["b"],
                )
                review = (await client.post(path + "/check-answer", json=body)).json()
                self.assertTrue(review["errors"])
                self.assertEqual((await client.put(path + "/answers", json=body)).status_code, 422)
                self.assertEqual((await client.get(path)).json()["answers"], job["answers"])
                self.save(dict(self.answer, draft=body["draft"]))
                self.assertIn("métrica", str((await client.post(path + "/final-review")).json()["errors"]))
