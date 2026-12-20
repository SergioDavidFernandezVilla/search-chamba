import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import patch

import test_cv_quality as fixtures
from fastapi import HTTPException
from pypdf import PdfReader

from backend.history import snapshot
from backend.pipeline.positioning import FOCUS, Choice, apply_position, choose, focus_instruction
from backend.pipeline.review import revision
from backend.tracking import decide_job


def example():
    base = fixtures.CVTests()
    base.setUp()
    cv = base.cv
    cv.experiences = []
    cv.skills = [Obj(category="Stack", items=["Vulkan", "FastAPI", "PyTorch", "CUDA"])]
    for name in ("Vulkan", "FastAPI", "PyTorch"):
        b = Obj(id=name, text=f"Tested {name} under controlled workloads.", verified=True, priority=2, tags=[])
        cv.projects.append(fixtures.Block(name="Sample " + name, stack=name, id="p" + name, url="https://example.org/" + name, bullets=[b]))
    return cv


class PositionTests(unittest.TestCase):
    def test_distinct_profiles(self):
        original = example()
        expected = dict(ai_systems="PyTorch", backend_fullstack="FastAPI", graphics_gpu="Vulkan")
        for track, term in expected.items():
            cv = original.model_copy(deep=True)
            position = apply_position(cv, track, [])
            self.assertEqual(cv.projects[0].stack, term)
            self.assertEqual(cv.skills[0].items[0], term)
            self.assertIn(term, cv.summary)
            self.assertNotIn("CUDA", cv.summary)
            self.assertIn(position["headline"], focus_instruction(track))
        self.assertEqual(original.personal["headline"], "Software Engineer")
        self.assertEqual(original.skills[0].items[0], "Vulkan")

    def test_critical_and_trimmed(self):
        cv = example()
        apply_position(cv, "ai_systems", [dict(kind="mandatory", evidence_ids=["Vulkan"])])
        self.assertEqual(cv.projects[0].stack, "Vulkan")
        cv.projects = [g for g in cv.projects if g.stack != "PyTorch"]
        p = apply_position(cv, "ai_systems", [])
        self.assertEqual(p["proof"], {})
        self.assertNotIn("PyTorch", p["summary"])
        self.assertNotIn("My work includes", p["summary"])

    def test_unverified_does_not_support_claims(self):
        cv = example()
        cv.projects[0].bullets[0].verified = False
        self.assertEqual(apply_position(cv, "graphics_gpu", [])["proof"], {})
        self.assertIsNone(apply_position(cv, None, []))

    def test_change_and_archive(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript((Path(__file__).parents[1] / "backend/schema.sql").read_text())
        raw = json.dumps(
            dict(
                track="backend_fullstack",
                decision="clear",
                cv_report={"sha256": "demo"},
                requirements=[dict(kind="mandatory", name="SQL", status="met", evidence_ids=["A"])],
            )
        )
        with db:
            db.execute("INSERT INTO companies VALUES(1,'Demo','demo','demo',1,NULL)")
            db.execute(
                """INSERT INTO jobs(id,company_id,external_id,title,url,description,content_hash,
                first_seen_at,status,match_score,remote_eligible,llm_rationale_json)
                VALUES(1,1,'1','Demo','','','demo','','ready_for_review',91,'confirmed',?)""",
                (raw,),
            )
            db.execute("INSERT INTO applications(job_id,notes,resume_pdf_path) VALUES(1,'Demo','old.pdf')")
        choice = Choice(track="graphics_gpu", revision=revision("demo", raw))
        with db:
            choose(db, 1, choice)
        row = db.execute("SELECT * FROM jobs").fetchone()
        analysis = json.loads(row["llm_rationale_json"])
        self.assertEqual(row["match_score"], 91)
        self.assertEqual(row["status"], "scored")
        self.assertEqual(analysis["suggested_track"], "backend_fullstack")
        self.assertNotIn("cv_report", analysis)
        self.assertEqual(tuple(db.execute("SELECT notes,resume_pdf_path FROM applications").fetchone()), ("Demo", None))
        with self.assertRaises(HTTPException), db:
            choose(db, 1, choice)
        with db:
            decide_job(db, 1, "submitted", "Demo")
        self.assertEqual(snapshot(db, 1)["analysis"]["track"], "graphics_gpu")
        with self.assertRaises(HTTPException), db:
            choose(db, 1, Choice(track="ai_systems", revision=revision("demo", row["llm_rationale_json"])))

    @unittest.skipUnless(shutil.which("tectonic") or shutil.which("pdflatex"), "Tectonic or pdfLaTeX required")
    def test_three_pdfs(self):
        fake = Obj(ROOT=Path("."), settings=None, Settings=None, PLACEHOLDER=None)
        with patch.dict(sys.modules, {"backend.settings": fake}), TemporaryDirectory() as tmp:
            from backend.pipeline import tailor

            def cached(folder):
                cmd = ["tectonic", "--only-cached"] if shutil.which("tectonic") else ["pdflatex", "-no-shell-escape", "-halt-on-error"]
                subprocess.run([*cmd, "resume.tex"], cwd=folder, check=True, capture_output=True, timeout=45)
                return len(PdfReader(folder / "resume.pdf").pages)

            cv = example()
            versions = set()
            with patch.object(tailor, "compile_once", cached):
                for track in FOCUS:
                    report = {}
                    path = Path(tmp) / (track + ".pdf")
                    ids = tailor.compile_cv(cv, path, [], report, track)
                    self.assertEqual(report["pages"], 1)
                    self.assertEqual(report["positioning"]["track"], track)
                    self.assertIn(ids[0], report["positioning"]["proof"].values())
                    versions.add(report["positioning"]["summary"])
            self.assertEqual(len(versions), 3)
            self.assertEqual(cv.personal["headline"], "Software Engineer")
