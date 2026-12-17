import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import yaml
from pypdf import PdfReader
from pydantic import ValidationError

from backend.poll import database, seed
from backend.profile import Profile, escape
from backend.pipeline.__main__ import process
from backend.pipeline.scoring import reject, Score
from backend.pipeline.tailor import Plan, select, compile_cv

HAS_LATEX = any(shutil.which(c) for c in ("tectonic", "xelatex", "pdflatex"))


class Pipeline(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        example = Path(__file__).resolve().parents[1] / "config/master_profile.example.yaml"
        self.profile = p = Profile.model_validate(yaml.safe_load(example.read_text(encoding="utf8")))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = database(self.folder / "test.db")
        self.addCleanup(self.db.close)
        seed(self.db)
        self.db.execute("""INSERT INTO jobs(company_id,external_id,title,url,description,
            content_hash,first_seen_at) VALUES(1,'a','Backend Engineer','url','remote','h','now')""")
        self.job = dict(id=1, title="Backend Engineer", location="Mexico", description="remote",
                        status="new", content_hash="h")
        self.score = dict(remote_eligible="confirmed",geo_evidence="Mexico",track="backend_fullstack",
                          core_stack_match=35,domain_and_systems_match=20,seniority_and_scope_fit=15,
                          nice_to_have_and_bonus=5,matched_requirements=["Go"],
                          missing_critical_requirements=[],red_flags=[],
                          requirements=[dict(name="Go",kind="preferred",status="unknown",
                                             quote="Go",evidence_ids=[],explanation="Sin verificar")])
        self.plan = dict(experiences=[e.id for e in p.experiences],
            projects=[g.id for g in p.projects],
            bullets=[b.id for g in p.experiences+p.projects for b in g.bullets if b.verified],
            skills=[s for g in p.skills for s in g.items],
            answers=[])
        self.enterContext(patch.dict(os.environ, LLM_MODEL="mock", LLM_BASE_URL="https://mock.invalid/v1"))
        self.calls = []

    def reply(self, request):
        body = json.loads(request.content)
        spec = body["response_format"]["json_schema"]
        self.assertTrue(spec["strict"])
        self.assertFalse(spec["schema"]["additionalProperties"])
        self.assertNotIn(self.profile.personal["email"], body["messages"][1]["content"])
        self.calls.append(spec["name"])
        data = self.score if spec["name"] == "Score" else self.plan
        return httpx.Response(200, json={"choices":[{"message":{"content":json.dumps(data)}}]})

    async def execute(self):
        async with httpx.AsyncClient(transport=httpx.MockTransport(self.reply)) as client:
            return await process(self.db, client, self.job.copy(), self.profile, 75, self.folder)

    async def test_zero_tokens(self):
        for reason in ["US-only", "Must reside in the United States", "US Work Authorization required",
                       "EU only", "On-site in London"]:
            self.assertTrue(reject(dict(self.job, description=reason), self.profile))
        self.assertIsNone(reject(dict(self.job, description="No security clearance required"), self.profile))
        self.job["title"] = "Account Executive"
        await self.execute()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.db.execute("SELECT status FROM jobs").fetchone()[0], "rejected_filter")

    async def test_low(self):
        self.score["nice_to_have_and_bonus"] = 4
        self.assertEqual(await self.execute(), "scored")
        self.assertEqual(self.calls, ["Score"])

    async def test_ineligible(self):
        self.score.update(remote_eligible="incompatible")
        self.assertEqual(await self.execute(), "scored")
        self.assertEqual(self.calls, ["Score"])

    async def test_invalid(self):
        self.plan["bullets"].append("invented")
        with self.assertRaises(ValueError):
            await self.execute()
        self.assertEqual(self.db.execute("SELECT status FROM jobs").fetchone()[0], "scored")
        self.assertFalse((self.folder / "1.pdf").exists())

    def test_validation(self):
        for key in ["projects","experiences","skills","bullets"]:
            with self.assertRaises(ValueError):
                select(self.profile, Plan(**{**self.plan, key:["fake"]}))
        self.profile.experiences[0].bullets[0].verified = False
        with self.assertRaises(ValueError):
            select(self.profile, Plan(**self.plan))
        with self.assertRaises(ValidationError):
            Score(**dict(self.score, match_score=101))
        self.assertEqual(escape("%&_#$"), r"\%\&\_\#\$")

    def test_limit(self):
        with patch("backend.pipeline.tailor.compile_once", return_value=2) as compiler:
            with self.assertRaises(ValueError):
                compile_cv(self.profile, self.folder / "too-long.pdf")
            self.assertEqual(compiler.call_count, 3)

    @unittest.skipUnless(HAS_LATEX, "LaTeX compiler required")
    async def test_full(self):
        self.assertEqual(await self.execute(), "ready_for_review")
        ids, path = self.db.execute("SELECT selected_bullets_json,resume_pdf_path FROM applications").fetchone()
        # Positioning can reorder achievements for the target role.
        self.assertCountEqual(json.loads(ids), self.plan["bullets"])
        self.assertEqual(len(PdfReader(path).pages), 1)
        self.assertEqual(self.calls, ["Score","Plan"])

    @unittest.skipUnless(HAS_LATEX, "LaTeX compiler required")
    async def test_short(self):
        kept_proj, omitted_proj = self.profile.projects[0], self.profile.projects[1]
        kept_exp = self.profile.experiences[0]
        kept_bullets = [next(b.id for b in kept_proj.bullets if b.verified),
                        next(b.id for b in kept_exp.bullets if b.verified)]
        kept_skill = self.profile.skills[0].items[0]
        self.plan.update(projects=[kept_proj.id], experiences=[kept_exp.id],
            bullets=kept_bullets, skills=[kept_skill])
        await self.execute()
        reader = PdfReader(self.folder / "1.pdf")
        self.assertEqual(len(reader.pages), 1)
        text = reader.pages[0].extract_text()
        self.assertIn(kept_proj.name, text)
        self.assertNotIn(omitted_proj.name, text)
        self.assertNotIn("Draft", text)

    @unittest.skipUnless(HAS_LATEX, "LaTeX compiler required")
    def test_trim(self):
        bullet = self.profile.experiences[1].bullets[0]
        bullet.text = (bullet.text + " ") * 120
        path = self.folder / "trim.pdf"
        ids = compile_cv(self.profile, path)
        self.assertNotIn(bullet.id, ids)
        self.assertEqual(len(PdfReader(path).pages), 1)
