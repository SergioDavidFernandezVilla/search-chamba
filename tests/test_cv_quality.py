import copy
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import patch

from backend.history import VERSION
from backend.pipeline.cv_quality import InvalidCV, inspect_text, optimize, removable, validate_pdf


class Block(Obj):
    def model_copy(self, deep=False, update=None):
        return Block(**{**copy.deepcopy(vars(self)), **(update or {})})


class CVTests(unittest.TestCase):
    def setUp(self):
        self.a = Obj(id="A", text="Built Python services for 500 users.", verified=True, priority=5)
        self.b = Obj(id="B", text="Automated nightly builds.", verified=True, priority=1)
        self.cv = Block(
            personal=dict(first_name="Test", last_name="Demo", email="test@example.org", location="Demo", headline="Software Engineer"),
            preferences=Obj(timezone="UTC"),
            links={k: "https://example.org/" + k for k in ("github", "linkedin", "portfolio")},
            summary="Software engineer with experience building tools.",
            skills=[Obj(category="Languages", items=["Python", "Go"])],
            experiences=[Block(id="E", role="Engineer", company="Demo", dates="2025", location="Remote", bullets=[self.a, self.b])],
            projects=[],
            education="Computer Science",
            answers=dict(languages="English"),
        )
        self.req = [dict(name="Python", kind="mandatory", status="met", evidence_ids=["A"])]
        self.text = (
            "test@example.org example.org/github example.org/linkedin example.org/portfolio "
            "Summary Technical skills Python Go Experience " + self.a.text + " " + self.b.text + " Education"
        )

    def test_excluded_cv_domains(self):
        from backend import settings as config
        from backend.pipeline.assistant_cv import link_items
        from backend.pipeline.cv_quality import excluded_link
        from backend.profile import render

        self.cv.links["portfolio"] = "https://www.studio.example/path"
        with patch.object(config, "settings", Obj(cv_excluded_domains="studio.example")):
            self.assertTrue(excluded_link("https://STUDIO.EXAMPLE"))
            self.assertFalse(excluded_link("https://notstudio.example"))
            self.assertEqual(len(link_items(self.cv)), 2)
            self.assertNotIn("studio.example", render(self.cv))
            self.assertFalse(inspect_text(self.text.replace("example.org/portfolio", ""), self.cv, self.req)["errors"])
        self.assertEqual(self.cv.links["portfolio"], "https://www.studio.example/path")

    def test_restore_and_protect(self):
        selected = self.cv.model_copy(deep=True)
        selected.experiences[0].bullets.pop(0)
        optimize(selected, self.cv, self.req)
        self.assertEqual(selected.experiences[0].bullets[0].id, "A")
        self.assertEqual(removable(selected, self.req).id, "B")
        self.assertIsNone(removable(selected, self.req + [dict(self.req[0], evidence_ids=["B"])]))

    def test_unverified(self):
        self.a.verified = False
        with self.assertRaises(InvalidCV):
            optimize(self.cv.model_copy(deep=True), self.cv, self.req)

    def test_report(self):
        report = inspect_text(self.text, self.cv, self.req)
        self.assertFalse(report["errors"])
        self.assertEqual(report["covered"], 1)
        self.assertNotIn("test@example.org", str(report))

    def test_reject(self):
        for bad in (
            "",
            self.text + " TODO_COMPLETAR",
            self.text + self.b.text,
            self.text + "\ufffd",
            self.text.replace("linkedin", "broken"),
            self.text.replace(self.a.text, ""),
            self.text.replace("Technical skills", ""),
            self.text.replace(" Go ", " "),
        ):
            with self.subTest(length=len(bad)):
                self.assertTrue(inspect_text(bad, self.cv, self.req)["errors"])

    @unittest.skipUnless(shutil.which("tectonic") or shutil.which("pdflatex"), "Tectonic or pdfLaTeX required")
    def test_real_pdf(self):
        # Only a synthetic profile. Never import the local settings.
        with patch.dict(sys.modules, {"backend.settings": Obj(ROOT=Path("."), settings=None)}):
            from backend.profile import render

            source = render(self.cv)

        from concurrent.futures import ThreadPoolExecutor

        def compile_and_check(_):
            with TemporaryDirectory() as tmp:
                path = Path(tmp)
                (path / "resume.tex").write_text(source, encoding="utf8")
                cmd = ["tectonic", "--only-cached"] if shutil.which("tectonic") else ["pdflatex", "-no-shell-escape", "-halt-on-error"]
                result = subprocess.run([*cmd, "resume.tex"], cwd=tmp, capture_output=True, timeout=45)
                self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-500:])
                report = validate_pdf(path / "resume.pdf", self.cv, self.req)
                self.assertEqual(report["covered"], 1)
                self.assertEqual(len(report["sha256"]), 64)

        # Separate working directories prevent one render from masking another's failure.
        with ThreadPoolExecutor(max_workers=2) as workers:
            list(workers.map(compile_and_check, range(64)))

    def test_in_memory_pipeline(self):
        import asyncio
        import json
        import sqlite3
        from unittest.mock import AsyncMock

        from backend.pipeline.cv_quality import digest

        stubs = {
            "backend.settings": Obj(ROOT=Path("."), settings=None, Settings=None, PLACEHOLDER=None),
            "backend.poll": Obj(database=None),
        }
        with patch.dict(sys.modules, stubs), TemporaryDirectory() as tmp:
            from backend.pipeline import __main__ as pipeline

            db = sqlite3.connect(":memory:")
            self.addCleanup(db.close)
            db.row_factory = sqlite3.Row
            db.executescript((Path(__file__).parents[1] / "backend/schema.sql").read_text())
            db.execute("INSERT INTO companies VALUES(1,'Demo','demo','demo',1,NULL)")
            analysis = json.dumps(dict(requirements=self.req, decision="clear", algorithm=VERSION, profile_revision="current"))

            def compile_mock(cv, path, requirements, report, track=None, mode="auto"):
                if cv is None:
                    raise InvalidCV(dict(errors=["PDF ilegible"]))
                path.write_bytes(b"synthetic")
                report.update(sha256=digest(path), errors=[])
                return ["A"]

            for job_id, cv in [(1, self.cv), (2, None)]:
                db.execute(
                    """INSERT INTO jobs(id,company_id,external_id,title,url,description,
                        content_hash,first_seen_at,status,match_score,remote_eligible,llm_rationale_json)
                        VALUES(?,1,?,'Demo','','','test','','scored',98,'confirmed',?)""",
                    (job_id, str(job_id), analysis),
                )
                job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
                with (
                    patch.object(pipeline, "tailor", AsyncMock(return_value=(cv, []))),
                    patch.object(pipeline, "compile_cv", compile_mock),
                    patch("backend.dynamic.fingerprint", return_value="current"),
                    patch("backend.pipeline.document_review.check_pdf", return_value={"errors": [], "matrix": []}),
                ):
                    asyncio.run(pipeline.process(db, None, job, self.cv, 75, Path(tmp)))
                status, raw = db.execute("SELECT status,llm_rationale_json FROM jobs WHERE id=?", (job_id,)).fetchone()
                report = json.loads(raw)["cv_report"]
                self.assertEqual(status, "ready_for_review" if cv else "scored")
                self.assertEqual(bool(report["errors"]), not cv)
                self.assertEqual((Path(tmp) / f"{job_id}.pdf").exists(), bool(cv))
            self.assertEqual(db.execute("SELECT count(*) FROM applications").fetchone()[0], 1)
