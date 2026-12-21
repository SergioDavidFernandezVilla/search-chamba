import hashlib
import json
import sqlite3
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import patch

from fastapi import HTTPException

from backend.history import VERSION, original_pdf, snapshot
from backend.pipeline.assessment import Requirement, audit, priority
from backend.pipeline.cv_quality import evidence
from backend.pipeline.privacy import outbound
from backend.pipeline.review import Review, resolve, revision
from backend.tracking import applications, decide_job, interview_context


class PayloadTests(unittest.TestCase):
    def test_allowed_fields(self):
        bullet = Obj(id="A", text="Python demo test@example.org https://example.org +52 555 123 4567", verified=True)
        block = Obj(
            id="B",
            company="PRIVATE",
            role="Developer",
            dates="2024",
            location="PRIVATE",
            bullets=[bullet, Obj(id="X", text="PRIVATE", verified=False)],
        )
        profile = Obj(
            personal="PRIVATE",
            answers="PRIVATE",
            common_answers="PRIVATE",
            links="PRIVATE",
            summary="PRIVATE",
            skills=[Obj(category="Stack", items=["Python"])],
            experiences=[block],
            projects=[],
            languages={"English": "B2"},
            do_not_claim=[],
            tracks=Obj(backend_fullstack=[], ai_systems=[], graphics_gpu=[]),
        )
        for op in ("Score", "Plan"):
            msg = outbound(op, dict(title="Engineer", notes="PRIVATE"), profile, ["Why us?"])
            raw = json.dumps(msg)
            self.assertIn("Python", raw)
            for token in ("PRIVATE", "example.org", "555", "common_answers", "personal"):
                self.assertNotIn(token, raw)
            self.assertEqual("languages" in msg["profile"], op == "Score")
        with self.assertRaises(ValueError):
            outbound("Other", {}, profile)

    def test_mapping_without_values(self):
        payload = outbound(
            "Mappings",
            {},
            None,
            dict(
                available_keys=["backend", "phone"],
                questions=[dict(ref=1, label="API", type="text", value="PRIVATE", options=["PRIVATE"])],
                answers={"backend": "PRIVATE"},
            ),
        )
        self.assertEqual(payload["available_keys"], ["backend"])
        self.assertNotIn("PRIVATE", json.dumps(payload))


class LocalTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        schema = (Path(__file__).parents[1] / "backend/schema.sql").read_text()
        self.db.executescript(schema)
        self.db.executescript(schema)
        required = Requirement(name="Hours", kind="contract", status="met", evidence_ids=["A"], quote="UTC", explanation="Demo")
        rows = audit([required], ["UTC"], {"A"})
        self.assertEqual(rows[0]["status"], "unknown")
        import yaml

        from backend.dynamic import fingerprint
        from backend.profile import Profile

        self.profile = Profile.model_validate(yaml.safe_load(Path("config/master_profile.example.yaml").read_text()))
        self.profile_revision = fingerprint(self.profile)
        self.raw = json.dumps(
            dict(
                requirements=rows,
                missing_critical_requirements=["Hours"],
                track="ai_systems",
                algorithm=VERSION,
                profile_revision=self.profile_revision,
            )
        )
        with self.db as db:
            db.execute("INSERT INTO companies VALUES(1,'Demo','demo','demo',1,NULL)")
            db.execute(
                """INSERT INTO jobs(id,company_id,external_id,title,url,description,content_hash,
                first_seen_at,status,llm_rationale_json,match_score,remote_eligible)
                VALUES(1,1,'1','Demo','','UTC','abc','','scored',? ,90,'confirmed')""",
                (self.raw,),
            )

    def change(self, raw, **kwargs):
        return Review(index=0, decision="met", revision=revision("abc", raw), reason="LOCAL ONLY", **kwargs)

    def test_confirmation_is_local(self):
        event = self.change(self.raw)
        with self.db as db:
            self.assertEqual(resolve(db, 1, event, set(), self.profile_revision)["decision"], "clear")
        data = json.loads(self.db.execute("SELECT llm_rationale_json FROM jobs").fetchone()[0])
        self.assertNotIn("LOCAL ONLY", json.dumps(data))
        self.assertEqual(evidence(data["requirements"]), [])
        self.assertEqual(priority(dict(match_score=90, remote_eligible="incompatible"), data, 75)["decision"], "blocked")
        with self.assertRaises(HTTPException) as exc, self.db as db:
            resolve(db, 1, event, set(), self.profile_revision)
        self.assertEqual(exc.exception.status_code, 409)

    def test_technical_needs_evidence(self):
        data = json.loads(self.raw)
        data["requirements"][0]["kind"] = "mandatory"
        data["missing_critical_requirements"].append("Other")
        raw = json.dumps(data)
        with self.db as db:
            db.execute("UPDATE jobs SET llm_rationale_json=?", (raw,))
        with self.assertRaises(HTTPException), self.db as db:
            resolve(db, 1, self.change(raw, evidence_id="X"), {"A"}, self.profile_revision)
        with self.db as db:
            result = resolve(db, 1, self.change(raw, evidence_id="A"), {"A": "UTC Hours"}, self.profile_revision)
        self.assertEqual(result["decision"], "blocked")

    def test_original_survives_changes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "1.pdf"
            path.write_bytes(b"synthetic")
            with self.db as db:
                db.execute("UPDATE jobs SET status='ready_for_review'")
                db.execute(
                    """INSERT INTO applications(job_id,resume_pdf_path,drafted_answers_json)
                            VALUES(1,?,?)""",
                    (str(path), json.dumps([dict(question="Example", draft="Demo")])),
                )
            with self.db as db:
                decide_job(db, 1, "submitted", "", Path(tmp))
            path.write_bytes(b"changed")
            with self.db as db:
                db.execute("UPDATE jobs SET description='NEW', llm_rationale_json=NULL")
            with self.db as db:
                decide_job(db, 1, "submitted", "updated", Path(tmp))
            self.assertEqual(original_pdf(self.db, 1), b"synthetic")
            self.assertEqual(snapshot(self.db, 1)["drafts"][0]["draft"], "Demo")
            self.assertEqual(interview_context(self.db, 1)["excerpt"], "UTC")
            self.assertEqual(applications(self.db)[0]["archived"], 1)
            self.db.rollback()
            with self.assertRaises(sqlite3.IntegrityError), self.db as db:
                db.execute("UPDATE submission_snapshots SET snapshot_json='{}'")

    def test_poll_keeps_submission(self):
        with self.db as db:
            decide_job(db, 1, "submitted", "")
        settings = Obj(ROOT=Path("."), settings=Obj(database_path=None, poll_freshness_hours=24))
        with patch.dict(sys.modules, {"backend.settings": settings, "backend.ats": Obj(Board=None, Poller=None)}):
            from backend.poll import save

            job = Obj(external_id="1", published_at=None, model_dump_json=lambda: "new")
            self.assertEqual(save(self.db, Obj(ats="demo", board_token="demo"), [job], datetime.now(UTC)), (0, 0))
        row = self.db.execute("SELECT status,llm_rationale_json,match_score FROM jobs").fetchone()
        self.assertEqual(tuple(row), ("submitted", self.raw, 90))

    def test_bad_hash_rolls_back(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "1.pdf"
            path.write_bytes(b"changed")
            analysis = json.loads(self.raw)
            analysis["cv_report"] = {"sha256": hashlib.sha256(b"original").hexdigest()}
            with self.db as db:
                db.execute("UPDATE jobs SET status='ready_for_review',llm_rationale_json=?", (json.dumps(analysis),))
                db.execute("INSERT INTO applications(job_id,resume_pdf_path) VALUES(1,?)", (str(path),))
            with self.assertRaises(HTTPException), self.db as db:
                decide_job(db, 1, "submitted", "", Path(tmp))
            self.assertIsNone(snapshot(self.db, 1))
            self.assertEqual(self.db.execute("SELECT status FROM jobs").fetchone()[0], "ready_for_review")

    def test_api_with_synthetic_dependencies(self):
        import asyncio

        import httpx
        from pydantic import BaseModel

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.db"
            with sqlite3.connect(path) as disk:
                self.db.backup(disk)
            disk.close()
            stubs = {
                "backend.settings": Obj(
                    ROOT=Path(tmp), Settings=None, PLACEHOLDER=None, settings=Obj(resumes_output_dir=Path(tmp), min_match_score=75)
                ),
                "backend.ats": Obj(Board=BaseModel, Poller=None),
                "backend.autofill.runner": Obj(run=None, trusted=lambda *_: False),
                "backend.poll": Obj(database=lambda: sqlite3.connect(path), seed=None, save=None),
                "backend.profile": Obj(load_profile=lambda: self.profile),
                "backend.pipeline.__main__": Obj(process=None),
            }

            async def check(app):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://testserver", headers={"X-Chamba": "1"}
                ) as client:
                    job = (await client.get("/jobs/1")).json()
                    self.assertEqual(job["revision"], revision("abc", self.raw))
                    body = self.change(self.raw).model_dump()
                    res = await client.post("/jobs/1/review", json=body)
                    self.assertEqual(res.status_code, 200)
                    self.assertEqual((await client.get("/jobs/1")).json()["analysis"]["decision"], "clear")
                    self.assertEqual((await client.post("/jobs/1/review", json=body)).status_code, 409)
                    self.assertEqual((await client.get("/jobs/1/review")).json()[0]["reason"], "LOCAL ONLY")
                    self.assertIn("Mappings", (await client.get("/privacy")).json())
                    res = await client.put("/jobs/1", json={"status": "submitted", "notes": "Demo"})
                    self.assertEqual(res.status_code, 200)
                    saved = (await client.get("/applications/1/snapshot")).json()
                    self.assertEqual(saved["description"], "UTC")
                    self.assertNotIn("LOCAL ONLY", str(saved))
                    self.assertTrue((await client.get("/applications")).json()[0]["archived"])
                    self.assertEqual((await client.get("/jobs/1/pdf")).status_code, 404)

            with patch.dict(sys.modules, stubs):
                from api_isolation import isolated_app

                app = isolated_app()
                asyncio.run(check(app))
