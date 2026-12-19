import sys
import unittest
from unittest.mock import patch

import httpx
import test_phase18 as prior
from fastapi import HTTPException
from pydantic import ValidationError
from test_phase15 import isolated

from backend import evidence, tracking
from backend.pipeline import final_review


def project(**changes):
    return (
        dict(
            title="Demo engine",
            contribution="Implemented a synthetic latency benchmark.",
            skills=["Performance", "Python"],
            tracks=["backend_fullstack"],
            bullets=["b"],
            links=[dict(kind="repo", url="https://example.org/demo")],
            public=True,
        )
        | changes
    )


class Projects(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        prior.Preflight.setUp(self)

    def change(self, action, **kwargs):
        op = evidence.Mutation(revision=evidence.view(self.db, 1)["revision"], action=action, **kwargs)
        with self.db:
            return evidence.change(self.db, 1, op)

    def test_links(self):
        for url in [
            "http://example.org",
            "https://localhost/path",
            "https://127.0.0.1/a",
            "https://demo@example.org/a",
            "https://example.org/a?token=fake",
            "https://example.org/a#secret",
            "https://example.org:9999",
            "javascript:alert(1)",
        ]:
            with self.assertRaises(ValidationError):
                evidence.Link(kind="demo", url=url)
        with self.assertRaises(ValidationError):
            evidence.Project(**project(public=False))

    def test_ranking(self):
        self.change(
            "save", project=project(title="Another", bullets=[], skills=["Go"], links=[dict(kind="demo", url="https://example.org/other")])
        )
        data = self.change("save", project=project())
        top = data["projects"][0]
        self.assertEqual(top["title"], "Demo engine")
        self.assertEqual(top["hits"][0]["ids"], ["b"])
        self.assertTrue(top["hits"][0]["critical"])
        self.assertEqual(data["suggested"], [top["id"]])
        duplicate = dict(top, id=9)
        complementary = dict(top, id=10, hits=[], matches=["Docker"], proof=[])
        self.assertEqual(evidence.shortlist([top, duplicate, complementary]), [top["id"], 10])
        with self.assertRaises(HTTPException):
            self.change("save", project=project())
        with self.assertRaises(HTTPException):
            self.change("select", ids=[1000])
        self.assertEqual(self.db.execute("SELECT match_score FROM jobs").fetchone()[0], 90)

    def test_revision_and_review(self):
        def check():
            return final_review.inspect(self.db, 1, self.root, self.profile, 75)

        original = check()
        first = self.change("save", project=project())
        chosen = self.change("select", ids=[1])
        self.assertFalse(chosen["stale"])
        self.assertNotEqual(check()["revision"], original["revision"])
        self.assertEqual(check()["projects"], ["Demo engine"])
        with self.assertRaises(HTTPException), self.db:
            evidence.change(self.db, 1, evidence.Mutation(revision=first["revision"], action="select", ids=[]))
        self.assertTrue(self.change("save", id=1, project=project(title="Edited"))["stale"])
        self.assertTrue(check()["errors"])
        self.change("select", ids=[1])
        self.assertFalse(check()["errors"])
        self.assertTrue(self.change("remove", id=1)["stale"])
        self.change("select", ids=[])
        self.assertFalse(check()["errors"])

    def test_history(self):
        self.change("save", project=project())
        self.change("select", ids=[1])
        with self.db as db:
            tracking.decide_job(db, 1, "submitted", "", self.root)
            db.execute("DELETE FROM public_projects")
        saved = evidence.view(self.db, 1)
        self.assertTrue(saved["archived"])
        self.assertEqual(saved["projects"][0]["title"], "Demo engine")
        with self.assertRaises(HTTPException):
            self.change("remove", id=1)

    async def test_api(self):
        with patch.dict(sys.modules, isolated(self.root)):
            from api_isolation import isolated_app

            app = isolated_app()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
                path = "/jobs/1/evidence"
                data = (await client.get(path)).json()
                body = dict(action="save", project=project(), revision=data["revision"])
                self.assertEqual((await client.put(path, json=body)).status_code, 403)
                response = await client.put(path, json=body, headers={"X-Chamba": "1"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["projects"][0]["proof"], ["b"])
