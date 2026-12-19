import json
import sqlite3
import unittest
from types import SimpleNamespace as Obj

from fastapi import HTTPException
from pydantic import ValidationError
from test_phase15 import seed
from test_phase16 import example

from backend.pipeline import positioning, story
from backend.pipeline.review import revision


def sample():
    cv = example()
    cv.skills[0].items.extend(["Redis", "PostgreSQL"])
    group = cv.projects[0]
    group.bullets = [
        Obj(id="impact", text="Reduced API latency by 24% using Redis.", verified=True),
        Obj(id="method", text="Built REST APIs with FastAPI and PostgreSQL.", verified=True),
    ]
    cv.projects = [group]
    return cv


def req(*ids):
    return [dict(kind="mandatory", status="met", name="API latency", evidence_ids=list(ids))]


class Narrative(unittest.TestCase):
    def test_modes(self):
        cv = sample()
        r = req("impact", "method")
        p = positioning.apply_position(cv, "backend_fullstack", r, "impact")
        self.assertEqual(p["story"]["lead"], "impact")
        self.assertIn("With Redis, I reduced API latency by 24%.", p["summary"])
        self.assertIn("reduje la latencia de la API en un 24%", p["pitch_es"])
        self.assertIn("Redis", p["headline"])
        t = positioning.apply_position(cv, "backend_fullstack", r, "technical")
        self.assertEqual(t["story"]["lead"], "method")
        self.assertEqual(t["story"]["requirements"], ["API latency"])
        self.assertNotIn("24%", t["summary"])
        self.assertIn("FastAPI", t["proof"])
        self.assertNotEqual(t["summary"], p["summary"])

    def test_verified_and_trimmed(self):
        cv = sample()
        p = positioning.apply_position(cv, "backend_fullstack", req("method"), "impact")
        self.assertEqual(p["story"]["lead"], "method")
        cv.projects[0].bullets = [b for b in cv.projects[0].bullets if b.id != "method"]
        p = positioning.apply_position(cv, "backend_fullstack", req("impact"))
        self.assertNotIn("method", p["proof"].values())
        cv.projects[0].bullets[0].text = "Tested a prototype without Redis."
        p = positioning.apply_position(cv, "backend_fullstack", req("impact"))
        self.assertFalse(p["proof"])
        self.assertNotIn("Redis", p["summary"])
        self.assertIsNone(p["story"]["lead"])

    def test_qualifiers(self):
        for text in [
            "Reduced API latency by up to 24% using Redis.",
            "Reduced API latency by 24% using Redis in a simulation.",
            "Reduced API latency by 24% using Redis. Results varied.",
            "Reduced API latency by 24% using Redis and Python.",
        ]:
            self.assertIsNone(story.contribution(text, ["Redis"]))
        self.assertIn("Con CUDA", story.contribution("Optimized memory usage with CUDA.", ["CUDA"])[1])
        self.assertIn("inference latency", story.contribution("Reduced inference latency by 12.5% with PyTorch.", ["PyTorch"])[0])

    def test_mode_revision(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        seed(db)
        raw = json.dumps(dict(track="backend_fullstack", requirements=req("impact"), cv_report={"positioning": {"story": {"version": 21}}}))
        with db:
            db.execute("UPDATE jobs SET llm_rationale_json=?,status='ready_for_review'", (raw,))
        args = dict(track="backend_fullstack", revision=revision("test", raw))
        with self.assertRaises(ValidationError):
            positioning.Choice(**args, mode="other")
        with db:
            self.assertFalse(positioning.choose(db, 1, positioning.Choice(**args))["changed"])
        change = positioning.Choice(**args, mode="technical")
        with db:
            self.assertTrue(positioning.choose(db, 1, change)["changed"])
        saved = json.loads(db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
        self.assertEqual(saved["narrative_mode"], "technical")
        self.assertNotIn("cv_report", saved)
        with self.assertRaises(HTTPException), db:
            positioning.choose(db, 1, change)
