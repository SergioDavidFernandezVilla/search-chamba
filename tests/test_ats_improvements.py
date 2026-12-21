"""Regression tests for ATS parsing, keyword segmentation, validation, and promotion."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch

import httpx
import yaml
from docx import Document
from test_pr2_ats8_regressions import pdf_bytes as real_pdf

from backend import ats_diagnostics, mcp_cv, migrations
from backend.history import VERSION
from backend.pipeline import (
    assistant_cv,
    ats4,
    ats_documents,
    ats_keywords,
    ats_structure,
    capabilities,
    claims,
    cv_quality,
    final_review,
    ghost_filter,
    positioning,
    scoring,
)
from backend.profile import Profile, render, resume_filename


def sample_profile():
    example = Path(__file__).resolve().parents[1] / "config/master_profile.example.yaml"
    return Profile.model_validate(yaml.safe_load(example.read_text(encoding="utf8")))


class ATSImprovementsTests(unittest.TestCase):
    def test_claims_thousands_vs_decimal_comma(self):
        facts = {"a": "Processed 10,000 daily events and cut latency by 12.5%."}
        self.assertFalse(claims.audit("Processed 10000 daily events.", facts)["errors"])
        self.assertFalse(claims.audit("Reduje la latencia en un 12,5%.", facts)["errors"])
        self.assertTrue(claims.audit("Processed 10 daily events.", facts)["errors"])

    def test_experience_stays_reverse_chronological(self):
        profile = sample_profile()
        # Requirement matches only the OLDER experience (exp_nimbus).
        reqs = [dict(name="Next.js", kind="mandatory", status="met", evidence_ids=["exp_nimbus_b1"])]
        cv = profile.model_copy(deep=True)
        cv_quality.optimize(cv, profile, reqs)
        self.assertEqual([e.id for e in cv.experiences], ["exp_acme", "exp_nimbus"])

        cv2 = profile.model_copy(deep=True)
        positioning.apply_position(cv2, "backend_fullstack", reqs)
        self.assertEqual([e.id for e in cv2.experiences], ["exp_acme", "exp_nimbus"])

    def test_skill_alias_and_dual_form_resolution(self):
        profile = sample_profile()
        groups = mcp_cv._resolve_skills(
            profile,
            ["PostgreSQL (Postgres)", "TS", "Golang", "Python"],
        )
        flat = [item for g in groups for item in g.items]
        self.assertEqual(flat, ["PostgreSQL (Postgres)", "TS", "Golang", "Python"])
        # Duplicate canonical skill must fail.
        with self.assertRaises(LookupError):
            mcp_cv._resolve_skills(profile, ["PostgreSQL", "Postgres"])
        # Mismatched dual-form must fail.
        with self.assertRaises(LookupError):
            mcp_cv._resolve_skills(profile, ["Python (Kubernetes)"])

    def test_summary_allows_cross_block_synthesis_and_do_not_claim(self):
        facts = {"exp1_b1": "Developed a Go service.", "exp2_b1": "Built a React dashboard."}
        # Individual bullet wording still rejects cross-block mixing.
        with self.assertRaises(LookupError):
            mcp_cv.validate_wording("Built a Go and React platform.", facts)
        # Summary allows combining verified skills across blocks.
        mcp_cv.validate_wording(
            "Software engineer building Go services and React dashboards with PostgreSQL.",
            facts,
            summary=True,
            extra_terms=["Go", "React", "PostgreSQL", "CLI"],
        )
        # do_not_claim blocks forbidden claims everywhere.
        with self.assertRaises(LookupError):
            mcp_cv.validate_wording("Software engineer with PhD degree.", facts, summary=True, do_not_claim=["PhD degree"])

    def test_document_markup_docx_structure_and_spacing(self):
        profile = sample_profile()
        html_out = assistant_cv.markup(profile, "en", False)
        self.assertIn('<html lang="en">', html_out)
        self.assertIn("+52 55 0000 0000", html_out)
        self.assertIn("Backend Engineer | Acme Cloud", html_out)
        self.assertIn("Remote", html_out)
        self.assertIn("Go, PostgreSQL, Docker", html_out)
        self.assertIn("<h2>Education</h2>", html_out)
        self.assertIn("<h2>Languages</h2>", html_out)
        self.assertIn("font-variant-ligatures:none", html_out)
        self.assertIn("overflow-wrap:break-word", html_out)

        html_es = assistant_cv.markup(profile, "es", False)
        self.assertIn('<html lang="es">', html_es)
        self.assertIn("<h2>Educación</h2>", html_es)
        self.assertIn("<h2>Idiomas</h2>", html_es)
        self.assertIn("Inglés:", html_es)
        self.assertIn("Lenguajes:", html_es)

        rows = list(ats_documents.sections(profile, "en", False))
        docx_bytes = ats_documents.word(
            rows,
            font_size=9.8,
            links=assistant_cv.link_items(profile),
            project_urls={p.name: p.url for p in profile.projects},
        )
        doc = Document(BytesIO(docx_bytes))
        rel_targets = {rel.target_ref for rel in doc.part.rels.values() if rel.is_external}
        self.assertIn("https://github.com/alex-rivera-example", rel_targets)
        self.assertIn("https://github.com/alex-rivera-example/event-gateway", rel_targets)
        text = ats_documents._docx_text(doc)
        self.assertTrue(ats_structure.verify(text, profile)["valid"])

        # Spacing and ligature detection.
        self.assertFalse(ats_documents.inspect([("skills", "Python")], "PythonandGo", tokens=["Python"])["spacing"])
        self.assertTrue(ats_documents.inspect([("skills", "Python")], "Python, Go", tokens=["Python"])["spacing"])
        self.assertTrue(ats_documents.inspect([("skills", "workflow")], "work\ufb02ow")["ligatures"])
        self.assertFalse(ats_documents.inspect([("skills", "workflow")], "work\ufb02ow")["encoding"])

    def test_resume_filename_and_latex_template(self):
        profile = sample_profile()
        self.assertEqual(resume_filename(profile, "Backend Engineer (Remote)", "pdf"), "Alex_Rivera_Backend_Engineer_Resume.pdf")
        tex = render(profile)
        self.assertIn(r"\documentclass[letterpaper]{article}", tex)
        self.assertIn(r"\usepackage[hidelinks]{hyperref}", tex)
        self.assertIn("+52 55 0000 0000", tex)
        self.assertIn(r"\href{https://github.com/alex-rivera-example}", tex)

    def test_jd_segmentation_overrides_slashes_and_novel(self):
        desc = (
            "<h3>About Us</h3><p>We process payments using Kafka and Kubernetes across NYC.</p>"
            "<h3>Requirements</h3><ul><li>Python, HTML/CSS and PostgreSQL required.</li><li>Experience with CI/CD.</li></ul>"
            "<h3>Nice to Have</h3><ul><li>Docker is a bonus.</li></ul>"
            "<h3>Benefits</h3><p>Great AWS perks, PTO, AEDT timezone, RRSP.</p>"
        )
        reqs = [dict(kind="mandatory", quote="Python, HTML/CSS and PostgreSQL required.")]
        kw = ats_keywords.scan({"title": "Backend Engineer", "description": desc}, reqs, "Python HTML CSS Postgres")
        terms = {row["term"]: row["kind"] for row in kw["terms"]}
        # Background sections skipped.
        self.assertNotIn("kafka", terms)
        self.assertNotIn("kubernetes", terms)
        self.assertNotIn("aws", terms)
        # Optional section stays preferred, not review.
        self.assertEqual(terms.get("docker"), "preferred")
        # Conjunctive HTML/CSS split into two separate mandatory terms.
        self.assertEqual(terms.get("html"), "mandatory")
        self.assertEqual(terms.get("css"), "mandatory")
        # Override moves review term to ignored.
        self.assertIn("ci/cd", kw["review"])
        kw2 = ats_keywords.scan({"title": "Backend Engineer", "description": desc}, reqs, "Python HTML CSS", overrides={"ci/cd": "ignored"})
        self.assertNotIn("ci/cd", kw2["review"])
        # novel() ignores CD/NYC/AEDT/RRSP and catches lowercase technical phrases.
        nov = ats4.novel({"description": desc + "<h3>Requirements</h3><p>Event-driven architecture and rate limiting.</p>"}, reqs)
        for noisy in ("CD", "NYC", "AEDT", "RRSP", "PTO"):
            self.assertNotIn(noisy, nov)
        self.assertIn("event-driven", nov)
        self.assertIn("rate limiting", nov)

    def test_domain_deduplication_and_english_language_keys(self):
        kw = ats_keywords.scan(
            {"description": "Manage payment and payments plus migration and migrations."},
            [],
            "",
        )
        terms = [row["term"] for row in kw["terms"]]
        self.assertEqual(terms.count("payments"), 1)
        self.assertEqual(terms.count("migrations"), 1)

        cv = Obj(experiences=[], languages={"en": "C1"}, skills=[])
        rows = [dict(quote="Strong English communication skills", quote_verified=True, status="unknown", kind="mandatory", name="English")]
        self.assertIn(0, capabilities.partial_evidence(rows, {}, {}, cv))

    def test_score_prompt_requests_keywords_and_optimize_lines_case_insensitive(self):
        profile = sample_profile()
        prompt, _ = scoring.score_prompt({"title": "Backend", "description": "Python"}, profile)
        self.assertIn("keywords", prompt.lower())
        draft = mcp_cv.Draft(
            language="en",
            headline="Backend Engineer",
            summary="Backend engineer using Python.",
            skills=["Docker", "Python"],
            bullets=[{"id": "exp_acme_b1", "wording": "Used postgres for transactional services."}],
        )
        opt = ats4.optimize_lines(
            draft,
            profile,
            {"title": "Backend Engineer", "description": "PostgreSQL and Python"},
            [dict(kind="mandatory", quote="PostgreSQL and Python", status="met", evidence_ids=["exp_acme_b1"])],
        )
        self.assertIn("PostgreSQL", opt.bullets[0].wording)
        self.assertEqual(opt.skills[0], "Python")

    def test_providers_and_provisional_technical_score(self):
        self.assertEqual(ats_diagnostics.destination("https://apply.workable.com/acme")[0], "Workable")
        self.assertEqual(ats_diagnostics.destination("https://acme.teamtailor.com/jobs/1")[0], "Teamtailor")
        self.assertEqual(ats_diagnostics.destination("https://acme.recruitee.com/o/dev")[0], "Recruitee")
        self.assertEqual(ats_diagnostics.destination("https://acme.pinpointhq.com/postings/1")[0], "Pinpoint")

        report = dict(
            percent=100,
            supported_percent=100,
            bullet_ids=["a"],
            requirements=[dict(kind="mandatory", state="included", evidence_ids=["a"], reason=None)],
            ats=dict(
                order=True,
                readability=100,
                document_pass=True,
                top_evidence=1,
                writing=dict(weak=[], repeated=[], long=[], measured=["a"]),
                keywords=dict(
                    percent=100,
                    supported_total=3,
                    supported_found=3,
                    low_confidence=True,
                    quote_uncertain=False,
                    review=["kafka"],
                ),
            ),
        )
        analysis = dict(requirements=[dict(kind="mandatory", name="Python", quote="Python", status="met")])
        draft = Obj(headline="Backend", summary="Short summary.")
        diag = ats_diagnostics.diagnose(report, analysis, draft, [("a", "Built Python service")])
        self.assertEqual(diag["components"]["technical"], 100)
        self.assertTrue(diag["technical_provisional"])

    def test_blocks_preserves_html_boundaries(self):
        lines = ghost_filter.blocks("<h3>Nice to Have</h3><ul><li>Docker</li><li>Redis</li></ul>")
        self.assertEqual(lines, ["Nice to Have", "Docker", "Redis"])


class ATSApiAndPromotionTests(unittest.IsolatedAsyncioTestCase):
    async def test_promote_sent_override_and_duplicate_generate(self):
        from backend import api_dependencies, mcp_tools, mcp_writes
        from backend.api import app
        from backend.poll import database
        from backend.settings import settings

        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        db_path = tmp / "test.db"
        resumes_dir = tmp / "resumes"
        profile_path = tmp / "profile.yaml"
        db = self.enterContext(closing(database(db_path)))
        migrations.migrate(db)
        profile = sample_profile()
        profile.experiences[0].company = "Example Corp"
        profile.experiences[0].bullets[0].text = "Implemented Python and Rust API for Example Corp."
        profile_path.write_text(yaml.safe_dump(profile.model_dump(mode="json")), encoding="utf8")
        pdf_bytes = real_pdf(profile.experiences[0].bullets[0].text)
        analysis = dict(
            track="backend_fullstack",
            decision="clear",
            algorithm=VERSION,
            profile_revision=mcp_cv.fingerprint(profile),
            requirements=[
                dict(
                    name="Python",
                    kind="mandatory",
                    status="met",
                    quote="Python required",
                    quote_verified=True,
                    evidence_ids=["exp_acme_b1"],
                    explanation="Verified",
                )
            ],
        )
        with db:
            db.execute("INSERT INTO companies VALUES(1,'Acme','greenhouse','acme',1,NULL)")
            db.execute(
                """INSERT INTO jobs(id,company_id,external_id,title,location,url,description,
                   content_hash,first_seen_at,status,match_score,remote_eligible,llm_rationale_json)
                   VALUES(1,1,'101','Backend Engineer','Mexico','https://boards.greenhouse.io/acme/jobs/101',
                   'Python required. Experience with CI/CD.','hash1','now','scored',90,'confirmed',?)""",
                (json.dumps(analysis),),
            )
            db.execute("INSERT INTO vacancy_checks(job_id,state,checked_at,cause) VALUES(1,'active','now','ok')")

        def fake_connect():
            c = database(db_path)
            c.row_factory = sqlite3.Row
            return c

        with (
            patch.object(settings, "database_path", db_path),
            patch.object(settings, "resumes_output_dir", resumes_dir),
            patch.object(settings, "master_profile_path", profile_path),
            patch.object(mcp_tools.settings, "database_path", db_path),
            patch.object(mcp_tools.settings, "master_profile_path", profile_path),
            patch.object(api_dependencies, "database", lambda: database(db_path)),
            patch("backend.mcp_cv.documents", return_value=(b"docx", dict(order=True, readability=100))),
            patch("backend.mcp_cv.render_pdf", return_value=(pdf_bytes, "Backend Engineer Python", 10)),
            patch.object(mcp_writes, "approve_cv", return_value=True),
        ):
            ctx = mcp_cv.get_cv_context(1)
            draft = mcp_cv.Draft(
                language="en",
                headline="Backend Engineer",
                summary="Software engineer building API services with Python.",
                skills=["Python"],
                bullets=[mcp_cv.Line(id="exp_acme_b1")],
            )
            first = mcp_cv.generate_cv(1, ctx["revision"], "gemini", "test", draft)
            self.assertTrue(first["changed"])
            from backend.mcp_ats import get_blind_cv

            packet = get_blind_cv(1, first["version"], "codex")["data"]
            self.assertEqual(packet["achievements"], ["Implemented Python and Rust API for [omitido]."])
            self.assertNotIn("Example Corp.", json.dumps(packet))
            self.assertNotIn("local_achievements", first["report"])
            with closing(fake_connect()) as conn:
                stored = json.loads(conn.execute("SELECT report FROM tailored_cv_reports").fetchone()[0])
                self.assertEqual(stored["local_achievements"], [profile.experiences[0].bullets[0].text])
            # Duplicate PDF returns changed=False without IntegrityError.
            dup = mcp_cv.generate_cv(1, ctx["revision"], "gemini", "test", draft)
            self.assertFalse(dup["changed"])
            self.assertEqual(dup["result"], "duplicate")
            version = first["version"]
            with closing(fake_connect()) as conn, conn:
                conn.execute("UPDATE tailored_cv_reports SET revision='old'")
            refreshed = mcp_cv.generate_cv(1, ctx["revision"], "gemini", "test", draft)
            self.assertEqual(refreshed["result"], "refreshed")
            with closing(fake_connect()) as conn:
                self.assertEqual(conn.execute("SELECT revision FROM cv_report_history").fetchone()[0], "old")

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                headers={"X-Chamba": "1"},
                base_url="http://testserver",
            ) as client:
                from backend.mcp_cv_reports import revision, revisions

                with closing(fake_connect()) as conn:
                    job = dict(conn.execute("SELECT * FROM jobs WHERE id=1").fetchone())
                legacy = revision(job, profile, legacy=True)
                self.assertIn(legacy, revisions(job, profile))
                self.assertNotIn(legacy, revisions(dict(job, title="Changed"), profile))

                active = dict(job, status="ready_for_review")
                self.assertIn(ctx["revision"], revisions(active, profile))
                self.assertNotIn(ctx["revision"], revisions(dict(active, title="Changed"), profile))

                # Keyword override works on scored job.
                ov = await client.put("/jobs/1/keyword-overrides", json={"term": "ci/cd", "kind": "ignored"})
                self.assertEqual(ov.status_code, 200)
                self.assertEqual(ov.json()["keyword_overrides"], {"ci/cd": "ignored"})

                with closing(fake_connect()) as conn, conn:
                    conn.execute("UPDATE tailored_cv_reports SET revision='obsolete'")
                rejected = await client.post(f"/jobs/1/versions/{version}/promote")
                self.assertEqual(rejected.status_code, 409)
                self.assertFalse((resumes_dir / "1.pdf").exists())
                with closing(fake_connect()) as conn, conn:
                    conn.execute("UPDATE tailored_cv_reports SET revision=?", (ctx["revision"],))

                # Promote activates the PDF for FinalReview and moves to ready_for_review.
                pr = await client.post(f"/jobs/1/versions/{version}/promote")
                self.assertEqual(pr.status_code, 200, pr.text)
                self.assertEqual(pr.json()["status"], "ready_for_review")
                self.assertTrue(pr.json()["pdf"])
                self.assertTrue((resumes_dir / "1.pdf").is_file())

                # Final review passes on the promoted MCP CV.
                with closing(fake_connect()) as check_db:
                    fr = final_review.inspect(check_db, 1, resumes_dir, profile, 75)
                    changed = profile.model_copy(update={"education": "Changed"})
                    stale = final_review.inspect(check_db, 1, resumes_dir, changed, 75)
                    self.assertTrue(any("perfil profesional" in err for err in stale["errors"]))
                self.assertEqual(fr["errors"], [])

                current = mcp_cv.get_cv_report(1)
                self.assertEqual(current["active_version"], version)
                self.assertEqual(current["report"]["keyword_overrides"], {"ci/cd": "ignored"})
                self.assertEqual(mcp_cv.get_cv_report(1, version)["report"]["version"], version)

                # Friendly filename on download.
                dl = await client.get(f"/jobs/1/versions/{version}/pdf")
                self.assertIn("Alex_Rivera_Backend_Engineer_Resume.pdf", dl.headers["content-disposition"])

                # Mark submitted and record sent DOCX.
                sub = await client.put("/jobs/1", json={"status": "submitted", "notes": "ok"})
                self.assertEqual(sub.status_code, 200)
                sent = await client.post(f"/jobs/1/versions/{version}/sent", json={"format": "docx"})
                self.assertEqual(sent.status_code, 200)
                self.assertEqual(sent.json()["format"], "docx")
                repeat = await client.post(f"/jobs/1/versions/{version}/sent", json={"format": "pdf"})
                self.assertEqual(repeat.status_code, 409)
