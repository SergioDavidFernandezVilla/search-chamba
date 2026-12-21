import json
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from test_phase15 import isolated, seed
from test_phase17 import example
from test_pr2_ats8_regressions import pdf_bytes

from backend.history import VERSION
from backend.pipeline import final_review as review
from backend.pipeline import narrative
from backend.pipeline.cv_quality import digest


class Preflight(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = sqlite3.connect(self.root / "synthetic.db")
        self.addCleanup(self.db.close)
        seed(self.db)
        self.pdf = self.root / "1.pdf"
        self.profile = example()
        self.enterContext(patch("backend.dynamic.fingerprint", return_value="current"))
        self.pdf.write_bytes(pdf_bytes(self.profile.experiences[0].bullets[0].text))
        self.analysis = dict(
            algorithm=VERSION,
            profile_revision="current",
            track="backend_fullstack",
            requirements=[dict(kind="mandatory", status="met", name="Performance", evidence_ids=["b"])],
            cv_report=dict(
                pages=1,
                sha256=digest(self.pdf),
                errors=[],
                job_hash="test",
                positioning=dict(track="backend_fullstack", proof={"performance": "b"}),
                narrative=dict(sources={"b": narrative.fingerprints(self.profile)["b"]}),
            ),
        )
        self.answer = dict(
            question="Describe a latency challenge",
            draft="I reduced latency by 20%.",
            reviewed=True,
            language="en",
            evidence_ids=["b"],
            job_hash="test",
            cv_hash=digest(self.pdf),
        )
        with self.db as db:
            db.execute(
                """UPDATE jobs SET status='ready_for_review',match_score=90,
                remote_eligible='confirmed',llm_rationale_json=?""",
                (json.dumps(self.analysis),),
            )
            db.execute(
                """INSERT INTO applications(job_id,resume_pdf_path,selected_bullets_json,
                drafted_answers_json) VALUES(1,?,'["b"]',?)""",
                (str(self.pdf), json.dumps([self.answer])),
            )

    def inspect(self):
        return review.inspect(self.db, 1, self.root, self.profile, 75)

    def save(self, *answers):
        with self.db as db:
            db.execute("UPDATE applications SET drafted_answers_json=?", (json.dumps(answers),))

    def test_rust_omitted_in_actual_document(self):
        self.profile.experiences[0].bullets[0].text = "Implemented a Rust service."
        self.analysis["requirements"] = [
            dict(
                name="Rust",
                kind="mandatory",
                status="met",
                quote="Rust required",
                quote_verified=True,
                evidence_ids=["b"],
                explanation="Verified",
            )
        ]
        self.analysis["cv_report"]["narrative"]["sources"] = {"b": narrative.fingerprints(self.profile)["b"]}
        self.profile.education = ""
        self.pdf.write_bytes(pdf_bytes("Implemented a web service."))
        self.analysis["cv_report"]["sha256"] = digest(self.pdf)
        with self.db as db:
            db.execute("UPDATE jobs SET description='Rust required',llm_rationale_json=? WHERE id=1", (json.dumps(self.analysis),))
        self.assertTrue(any("Requisito obligatorio sin acreditar en el PDF: Rust" in error for error in self.inspect()["errors"]))

    def test_email_approval(self):
        self.profile.personal = {"email": "base@example.org"}
        initial = self.inspect()
        with self.db as db:
            db.execute("INSERT INTO mail_choices VALUES(1,'form','other@example.org')")
        changed = self.inspect()
        self.assertNotEqual(initial["revision"], changed["revision"])
        self.assertTrue(any("correos" in w for w in changed["warnings"]))
        with self.db as db:
            db.execute("INSERT INTO mail_choices VALUES(1,'cv','other@example.org')")
        self.assertTrue(any("correo del CV" in e for e in self.inspect()["errors"]))

    def test_revisions(self):
        first = self.inspect()
        self.assertFalse(first["errors"])
        review.require(first, first["revision"])
        review.inventory(self.db, dict(id=1, content_hash="test"), [self.answer, dict(question="Why this company?", required=True)])
        result = self.inspect()
        self.assertEqual((result["matched"], result["detected"]), (1, 2))
        self.assertIn("obligatoria", str(result["warnings"]))
        self.assertNotIn("latency", str(result))
        with self.assertRaises(HTTPException):
            review.require(result, first["revision"])
        self.save(dict(self.answer, draft="Reduced latency by 20%."))
        with self.assertRaises(HTTPException):
            review.require(self.inspect(), result["revision"])

    def test_answer_errors(self):
        for change in [
            dict(draft="Reduced latency by 90%"),
            dict(draft="At [company]"),
            dict(cv_hash="different"),
            dict(job_hash="old"),
            dict(evidence_ids=["other"]),
        ]:
            self.save(self.answer | change)
            self.assertTrue(self.inspect()["errors"], change)
        self.save(self.answer)
        review.inventory(self.db, dict(id=1, content_hash="test"), [self.answer | dict(max_length=5)])
        self.assertIn("límite", str(self.inspect()["errors"]))

    def test_drift(self):
        self.profile.experiences[0].bullets[0].text = "Changed"
        self.assertIn("logros", str(self.inspect()["errors"]))
        self.pdf.write_bytes(b"modified")
        self.assertIn("PDF", str(self.inspect()["errors"]))
        self.analysis["track"] = "graphics_gpu"
        self.analysis["requirements"][0]["evidence_ids"] = ["other"]
        with self.db as db:
            db.execute("UPDATE jobs SET content_hash='other',llm_rationale_json=?", (json.dumps(self.analysis),))
        errors = str(self.inspect()["errors"])
        for s in ("especialidad", "obligatorio", "descripción"):
            self.assertIn(s, errors)

    def test_manual_checks(self):
        self.save(
            self.answer,
            dict(self.answer, question="Why us?"),
            dict(self.answer, question="Describe a project", draft="Built an app with CUDA"),
        )
        result = self.inspect()
        self.assertFalse(result["errors"])
        self.assertIn("repetido", str(result["warnings"]))
        self.assertIn("CUDA", str(result["warnings"]))
        self.save(dict(self.answer, draft="I want to join Elsewhere. I increased latency by 20%."))
        warnings = str(self.inspect()["warnings"])
        self.assertIn("empresa", warnings)
        self.assertIn("opuesto", warnings)

    async def test_gate(self):
        fake = isolated(self.root)
        fake["backend.profile"].load_profile = example
        fake["backend.autofill.runner"].trusted = lambda *_: True
        fake["backend.pipeline.scoring"] = type("Score", (), {"band": staticmethod(lambda _: "priority")})
        with patch.dict(sys.modules, fake):
            from api_isolation import isolated_app

            app = isolated_app()
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), headers={"X-Chamba": "1"}, base_url="http://testserver/jobs/1/"
            ) as client:
                first = (await client.post("final-review")).json()
                self.assertFalse(first["errors"])
                self.assertEqual((await client.post("autofill")).status_code, 409)
                self.save()
                body = dict(confirmed=True, revision=first["revision"])
                self.assertEqual((await client.post("autofill", json=body)).status_code, 409)
