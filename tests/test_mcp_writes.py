"""No live data or Windows approval dialogs in this suite."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

try:
    import mcp  # noqa: F401
except ModuleNotFoundError:
    raise unittest.SkipTest("Instala requirements-mcp.txt")

from backend import mcp_tools as tools
from backend import mcp_writes as writes
from backend import migrations
from backend.mcp_server import build_server


class Writes(unittest.IsolatedAsyncioTestCase):
    def test_ats_counts_only_linked_visible_evidence(self):
        from backend.pipeline.assistant_cv import coverage

        req = dict(name="Python", kind="mandatory", status="met", quote="Python required", evidence_ids=["p"], explanation="source")
        rows = [
            req,
            dict(req, name="Rust", status="unknown", kind="learnable", evidence_ids=[]),
            dict(req, name="Location", kind="contract"),
        ]
        for text, expected in [(None, 0), ("Built services", 0), ("Built Python services", 80)]:
            report = coverage({"title": "Python required"}, rows, {"p": ("Developed APIs with Python", text)})
            self.assertEqual(report["percent"], expected)
            self.assertEqual(report["supported_percent"], 100 if expected else 0)
            self.assertEqual(report["contracts"], ["Location"])
        self.assertIsNone(coverage({}, [], {})["percent"])

    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.db"
        self.enterContext(patch.object(tools.settings, "database_path", path))
        self.confirm = self.enterContext(patch.object(writes, "approve", return_value=True))
        self.db = self.enterContext(closing(sqlite3.connect(path)))
        migrations.migrate(self.db)
        with self.db as db:
            db.execute("INSERT INTO companies VALUES(1,'Example','lever','demo',1,NULL)")
            db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,description,url,
                content_hash,first_seen_at,status) VALUES(1,?,'Engineer','','url','x','now',?)""",
                [("a", "new"), ("b", "submitted")],
            )
            db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(2,'now')")

    async def test_assistant_scoring(self):
        self.enterContext(patch.object(tools.settings, "master_profile_path", Path("config/master_profile.example.yaml").resolve()))
        with self.db as db:
            db.execute("UPDATE jobs SET title='Backend Engineer',description='Python required',location='Mexico'")
            db.execute("""INSERT INTO jobs(company_id,external_id,title,description,url,content_hash,
                        first_seen_at,status,location) VALUES(1,'c','Backend Engineer','Python required',
                        'url','y','now','new','Mexico')""")
            db.execute(
                """INSERT INTO vacancy_checks(job_id,state,checked_at,cause)
                        SELECT id,'active',?,'test' FROM jobs""",
                (datetime.now(UTC).isoformat(),),
            )
        server = build_server(evaluations=True)

        async def call(name, **args):
            result = await server.call_tool(name, args)
            self.assertFalse(result.is_error)
            self.assertIsNotNone(result.structured_content)
            return result.structured_content

        shared = (await call("get_professional_profile"))["profile"]
        self.assertIn("education", shared)
        self.assertIn("summary", shared)
        for private in ("personal", "links", "answers", "common_answers"):
            self.assertNotIn(private, shared)
        pending = await call("get_pending_evaluations")
        self.assertEqual({j["job_id"] for j in pending["items"]}, {1, 3})
        with self.assertRaisesRegex(Exception, "no disponible"):
            await call("get_evaluation_context", job_id=2)

        async def item(key):
            ctx = await call("get_evaluation_context", job_id=key)
            self.assertEqual(shared, ctx["data"]["profile"])
            self.assertNotIn("personal", ctx["data"]["profile"])
            self.assertNotIn("answers", ctx["data"]["profile"])
            return dict(
                job_id=key,
                revision=ctx["revision"],
                score=dict(
                    track="backend_fullstack",
                    remote_eligible="confirmed",
                    geo_evidence="Mexico",
                    core_stack_match=35,
                    domain_and_systems_match=20,
                    seniority_and_scope_fit=15,
                    nice_to_have_and_bonus=10,
                    matched_requirements=[],
                    missing_critical_requirements=[],
                    red_flags=[],
                    requirements=[
                        dict(
                            name="Python",
                            kind="mandatory",
                            status="met",
                            quote="Python required",
                            evidence_ids=["fake"],
                            explanation="test",
                        )
                    ],
                ),
            )

        first, second = await item(1), await item(3)
        args = dict(engine="codex", model="test", evaluations=[first, second])
        self.confirm.return_value = False
        self.assertFalse((await call("submit_evaluations_batch", **args))["changed"])
        self.confirm.return_value = True
        second["score"]["requirements"][0]["quote"] = "not in source"
        with self.assertRaisesRegex(Exception, "citas"):
            await call("submit_evaluations_batch", **args)
        self.assertEqual((await call("get_pending_evaluations"))["total"], 2)
        second["score"]["requirements"][0]["quote"] = "Python required"
        result = await call("submit_evaluations_batch", **args)
        self.assertEqual([x["decision"] for x in result["items"]], ["review", "review"])
        self.assertEqual((await call("get_pending_evaluations"))["total"], 0)
        with self.assertRaisesRegex(Exception, "cambió"):
            await call("submit_evaluations_batch", **args)
        await call("submit_evaluation", engine="gemini", model="test", evaluation=await item(1))
        blind = await call("get_blind_competencies", job_ids=[1])
        self.assertEqual(blind["jobs"][0]["criteria"], "Python required")
        self.assertNotIn("coverage", str(blind))
        self.assertNotIn("match_score", str(blind))
        history = (await call("compare_evaluations", job_id=1))["items"]
        self.assertEqual([x["engine"] for x in history], ["gemini", "codex"])
        self.assertEqual(history[0]["score"], 80)
        ctx = await call("get_cv_context", job_id=1)
        self.assertEqual(shared, ctx["data"]["profile"])
        self.assertNotIn("personal", ctx["data"]["profile"])
        cv = dict(
            job_id=1,
            engine="gemini",
            model="test-model",
            revision_token=ctx["revision"],
            draft=dict(
                language="en",
                headline="Backend Engineer",
                skills=["Python"],
                summary="Backend engineer developing web applications.",
                bullets=[dict(id="exp_acme_b1")],
            ),
        )
        with self.assertRaisesRegex(Exception, "cambió"):
            await call("generate_cv", **{**cv, "revision_token": "0" * 64})
        with self.assertRaisesRegex(Exception, "verificados"):
            await call("generate_cv", **{**cv, "draft": {**cv["draft"], "bullets": [dict(id="bad")]}})
        with (
            patch("backend.mcp_cv.documents", return_value=(b"docx", dict(order=True, readability=100))),
            patch("backend.mcp_cv.render_pdf", return_value=(b"%PDF-1.7", "Backend Engineer Python", 10)),
            patch.object(writes, "approve_cv", return_value=False) as approve,
        ):
            preview = await call(
                "preview_cv", job_id=1, revision_token=ctx["revision"], drafts=[{**cv["draft"], "skills": ["fake"]}, cv["draft"]]
            )
            self.assertEqual(preview["best_index"], 1)
            self.assertEqual(preview["variants"][1]["report"]["ats"]["keywords"]["percent"], 100)
            approve.assert_not_called()
            self.assertIsNone((await call("get_cv_report", job_id=1))["report"])
            self.assertFalse((await call("generate_cv", **cv))["changed"])
            self.assertIsNone((await call("get_cv_report", job_id=1))["report"])
            approve.return_value = True
            result = await call("generate_cv", **cv)
            self.assertTrue(result["changed"])
            self.assertEqual((await call("get_cv_report", job_id=1))["report"]["version"], result["version"])
            self.assertFalse((await call("pending_cv_reviews", engine="gemini"))["items"])
            review = dict(job_id=1, engine="codex", version=result["version"])
            packet = await call("get_blind_cv", **review)
            self.assertNotIn("percent", packet["data"])
            self.assertNotIn("email", packet["data"])
            feedback = dict(decision="revise", strengths="Backend", gaps="SQL", changes="Revisar")
            self.assertTrue((await call("submit_cv_review", **review, token=packet["token"], feedback=feedback))["changed"])
            self.assertFalse((await call("pending_cv_reviews", engine="codex"))["items"])
            self.assertEqual(self.db.execute("SELECT status FROM jobs WHERE id=1").fetchone()[0], "scored")
        batch3 = await call("preview_ats_batch", job_ids=[1])
        args3 = dict(job_ids=[1], engine="codex", revision_token=batch3["revision"])
        with patch.object(writes, "approve_queue", return_value=False):
            self.assertFalse((await call("save_ats_batch", **args3))["changed"])
        with patch.object(writes, "approve_queue", return_value=True):
            self.assertEqual((await call("save_ats_batch", **args3))["count"], 1)
            with self.assertRaisesRegex(Exception, "cambió"):
                await call("save_ats_batch", **args3)
        with self.db as db:
            db.execute("UPDATE jobs SET location='Remote - USA', status='new',match_score=NULL,llm_rationale_json=NULL WHERE id=3")
        filtered = (await call("get_geographic_exclusions"))["items"]
        self.assertEqual([x["job_id"] for x in filtered], [3])
        batch = dict(engine="codex", model="test", evaluations=[await item(1)], excluded=[dict(job_id=3, revision=filtered[0]["revision"])])
        with patch.object(writes, "approve_queue", return_value=False):
            self.assertFalse((await call("review_evaluation_queue", **batch))["changed"])
        self.assertEqual(self.db.execute("SELECT status FROM jobs WHERE id=3").fetchone()[0], "new")
        with patch.object(writes, "approve_queue", return_value=True):
            self.assertEqual((await call("review_evaluation_queue", **batch))["filtered"], [3])
        self.assertEqual(self.db.execute("SELECT status FROM jobs WHERE id=3").fetchone()[0], "rejected_filter")
        self.assertEqual(self.db.execute("SELECT status FROM jobs WHERE id=2").fetchone()[0], "submitted")

    async def test_opt_in_and_schema(self):
        server = build_server(writes=True)
        names = {t.name for t in await server.list_tools() if not t.annotations.read_only_hint}
        self.assertEqual(
            names,
            {
                "save_job",
                "record_interview",
                "update_application",
                "submit_evaluation",
                "submit_evaluations_batch",
                "review_evaluation_queue",
                "generate_cv",
                "submit_cv_review",
                "confirm_profile_evidence",
                "record_sent_cv",
                "save_ats_batch",
            },
        )
        self.assertFalse(names.intersection(t.name for t in await build_server().list_tools()))
        for args in (
            {"stage": "wrong", "revision": 0},
            {"stage": "screen", "revision": -1},
            {"stage": "screen", "revision": 0, "note": "x" * 251},
        ):
            with self.assertRaisesRegex(Exception, "validation error"):
                await server.call_tool("record_interview", dict(job_id=2, **args))
        self.confirm.assert_not_called()
        self.confirm.return_value = False
        await server.call_tool("save_job", {"job_id": 1, "confirm": True})
        self.confirm.assert_called_once()
        self.assertFalse(tools.search_jobs(saved_only=True)["items"])

    def test_save(self):
        from backend import api_dependencies, job_queries
        from backend.poll import database

        self.enterContext(patch.object(api_dependencies, "database", lambda: database(tools.settings.database_path)))
        self.assertTrue(writes.save_job(1)["changed"])
        page = job_queries.list_jobs(page=1, saved_only=True)
        self.assertEqual([(item["id"], item["saved"]) for item in page["items"]], [(1, True)])
        self.assertFalse(writes.save_job(1)["changed"])
        self.assertEqual([j["id"] for j in tools.search_jobs(saved_only=True)["items"]], [1])
        self.assertEqual(tools.get_job_details(1)["status"], "new")

    def test_cancel(self):
        self.confirm.return_value = False
        self.assertFalse(writes.record_interview(2, "screen", 0)["changed"])
        self.assertEqual(tools.get_job_details(2)["application_revision"], 0)

    def test_events(self):
        rev = writes.update_application(2, "reply", 0)["revision"]
        self.assertEqual(tools.get_job_details(2)["application_revision"], rev)
        with self.assertRaises(LookupError):
            writes.record_interview(2, "technical", 0)
        new = writes.record_interview(2, "technical", rev, "private")["revision"]
        self.assertNotIn("private", str(tools.get_job_details(2)))
        end = writes.update_application(2, "hired", new)["revision"]
        with self.assertRaises(LookupError):
            writes.update_application(2, "reply", end)

    def test_concurrent_update(self):
        def race(_):
            with self.db as db:
                db.execute("INSERT INTO application_events(job_id,recorded_at,stage) VALUES(2,'now','offer')")
            return True

        self.confirm.side_effect = race
        with self.assertRaises(LookupError):
            writes.record_interview(2, "technical", 0)
        self.assertEqual(self.db.execute("SELECT stage FROM application_events").fetchall(), [("offer",)])

    def test_invalid_targets(self):
        for args in [(1, "reply", 0), (2, "reply", 0, "abc\n123")]:
            with self.assertRaises(LookupError):
                writes.update_application(*args)
        with self.assertRaises(LookupError):
            writes.save_job(999)
        self.confirm.assert_not_called()
