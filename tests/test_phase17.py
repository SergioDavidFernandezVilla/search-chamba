import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
from test_phase15 import isolated, seed

from backend.pipeline import form_questions as forms
from backend.pipeline import narrative, privacy


def example():
    return Obj(
        experiences=[
            Obj(
                bullets=[
                    Obj(id="b", text="Successfully reduced latency by 20% in order to meet targets.", verified=True),
                    Obj(id="other", text="Built a demo.", verified=True),
                    Obj(id="unconfirmed", text="Never share.", verified=False),
                ]
            )
        ],
        projects=[],
        do_not_claim=[],
        answers={"private": "excluded"},
    )


class Editorial(unittest.TestCase):
    def test_polish(self):
        cv = example()
        edits = narrative.polish(cv)
        self.assertEqual(cv.experiences[0].bullets[0].text, "Reduced latency by 20% to meet targets.")
        self.assertEqual(narrative.polish(cv), {})
        report = narrative.evaluate(cv, dict(matrix=[{}], covered=1), edits)
        self.assertEqual(report["scores"]["relevance"], 25)
        self.assertEqual(list(report["changes"]), ["b"])
        self.assertIsNone(narrative.evaluate(cv, dict(matrix=[], covered=0), {})["total"])

    def test_collect(self):
        f = dict(label="Describe tu proyecto (100 palabras)", type="textarea", max_length=450)
        self.assertEqual(
            forms.detect(
                [
                    f,
                    f,
                    dict(f, label="Why us?", occupied=True),
                    dict(f, label="Explain this", visible=False),
                    dict(f, label="Why now?", type="radio"),
                    dict(f, label="Why us?", name="expected_salary"),
                ]
            ),
            [dict(question=f["label"], language="es", word_limit=100, max_length=450)],
        )
        self.assertEqual(forms.limits("At least 100 words, max 1,200 characters"), {"max_length": 1200})

    def test_outbound(self):
        q = forms.Question(question="Describe a challenge", revision="excluded", language="en")
        payload = privacy.outbound("FormDraft", dict(notes="excluded"), example(), (q, ["b", "unconfirmed"]))
        self.assertEqual(list(payload["evidence"]), ["b"])
        self.assertNotIn("excluded", str(payload))
        for label in [
            "Why do you need sponsorship?",
            "Describe your salary expectations",
            "Describe tu nacionalidad",
            "Why us? demo@example.org",
        ]:
            with self.assertRaises(HTTPException):
                privacy.outbound("FormDraft", {}, example(), (q.model_copy(update={"question": label}), ["b"]))

    def test_constraints(self):
        for text, ids in [("Reduced costs 30%", ["b"]), ("OK", ["unknown"]), ("OK", [])]:
            with self.assertRaises(HTTPException):
                forms.checked(text, ids, {"b": "Reduced latency 20%"})
        for text in ["one two", "🚀🚀"]:
            with self.assertRaises(HTTPException):
                forms.validate_length(text, dict(max_length=3, word_limit=1))


class Flow(unittest.IsolatedAsyncioTestCase):
    async def test_review(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf = root / "1.pdf"
            pdf.write_bytes(b"synthetic")
            with closing(sqlite3.connect(root / "synthetic.db")) as db, db:
                seed(db)
                db.execute("UPDATE jobs SET status='ready_for_review'")
                db.execute(
                    """INSERT INTO applications(job_id,resume_pdf_path,selected_bullets_json)
                              VALUES(1,?,'["b"]')""",
                    (str(pdf),),
                )
            fake = isolated(root)
            fake["backend.profile"].load_profile = example
            ask = AsyncMock(return_value=forms.FormDraft(draft="I reduced latency by 20%.", evidence_ids=["b"], missing_facts=[]))
            fake["backend.pipeline.scoring"] = Obj(ask=ask)
            with patch.dict(sys.modules, fake):
                from api_isolation import isolated_app

                app = isolated_app()
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), headers={"X-Chamba": "1"}, base_url="http://testserver"
                ) as client:
                    url = "/jobs/1"
                    job = (await client.get(url)).json()
                    body = dict(question="Describe a project (50 words)", language="en", revision=job["answers_revision"])
                    denied = await client.post(url + "/draft", json=dict(body, question="Describe your salary"))
                    self.assertEqual(denied.status_code, 422)
                    ask.assert_not_called()
                    draft = (await client.post(url + "/draft", json=body)).json()
                    self.assertFalse(draft.pop("checks")["errors"])
                    self.assertEqual(draft["word_limit"], 50)
                    self.assertEqual((await client.get(url)).json()["answers"], [])
                    data = dict(draft, revision=body["revision"])
                    self.assertEqual((await client.put(url + "/answers", json=dict(data, max_length=2))).status_code, 422)
                    saved = (await client.put(url + "/answers", json=data)).json()
                    self.assertTrue(saved["answers"][0]["reviewed"])
                    self.assertEqual((await client.put(url + "/answers", json=data)).status_code, 409)
                    self.assertEqual((await client.get(url)).json()["answers"], saved["answers"])
                    with closing(sqlite3.connect(root / "synthetic.db")) as db, db:
                        db.execute("""UPDATE jobs SET llm_rationale_json=
                            '{"cv_report":{"narrative":{"sources":{"b":"changed"}}}}'""")
                    from backend.pipeline.cv_quality import digest

                    with closing(sqlite3.connect(root / "synthetic.db")) as db, db:
                        db.execute("UPDATE jobs SET llm_rationale_json=json_set(llm_rationale_json,'$.cv_report.sha256',?)", (digest(pdf),))
                    updated = (await client.get(url)).json()
                    self.assertTrue(updated["pdf"])
                    body["revision"] = updated["answers_revision"]
                    self.assertEqual((await client.post(url + "/draft", json=body)).status_code, 409)
                    ask.assert_awaited_once()
