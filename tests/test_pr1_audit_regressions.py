import json
import sqlite3
import unittest
from datetime import UTC, date, datetime
from types import SimpleNamespace as Obj
from unittest.mock import patch

from backend.pipeline.assessment import Requirement, audit, technologies
from backend.pipeline.geo_prefilter import incompatible, location_barrier
from backend.pipeline.ghost_filter import classify, reject
from backend.pipeline.profile_evidence import enrich

NOW = datetime(2026, 5, 1, tzinfo=UTC)


def requirement(name, quote, status="met", ids=None):
    return Requirement(name=name, quote=quote, kind="mandatory", status=status, evidence_ids=ids or [], explanation="")


def job(key=1, title="Backend Engineer", description="Build web services.", location="Remote Mexico", external=None):
    return dict(
        id=key,
        company_id=1,
        title=title,
        location=location,
        description=description,
        external_id=external or str(key),
        url=f"https://example.com/jobs/{key}",
        published_at=NOW.isoformat(),
    )


class EvidenceRegressions(unittest.TestCase):
    def test_semantic_contradictions_and_controls(self):
        cases = [
            ("Python", "Python en producción", "Prototipo desarrollado con Python", False),
            ("Python", "Python avanzado", "Proyecto básico con Python", False),
            ("Python", "Python 3.12", "Proyecto con Python 2.7", False),
            ("AWS", "Experiencia con AWS", "Entorno simulado con LocalStack", False),
            ("Python", "Experiencia con Python", "Intención de aprender Python", False),
            ("Go", "Lenguaje Go", "Had to go home", False),
            ("Go", "Go in production", "Deployed Go services to production", True),
            ("Python", "Python 3.12 in production", "Deployed Python 3.12 APIs in production", True),
        ]
        for name, quote, fact, expected in cases:
            with self.subTest(quote=quote):
                row = audit([requirement(name, quote, ids=["a"])], [quote], {"a": fact})[0]
                self.assertEqual(row["status"] == "met", expected, row)

    def test_degree_cannot_prove_rust(self):
        quote = "Bachelor degree in computer science and Rust required"
        profile = Obj(education="Bachelor in computer science", experiences=[], projects=[])
        row = audit([requirement("Rust", quote, "unknown")], [quote], {}, profile)[0]
        self.assertNotIn(row["status"], ("met", "equivalent"))
        self.assertFalse(row["evidence_ids"])

    def test_role_duration_is_not_skill_duration(self):
        profile = Obj(
            education="",
            experiences=[Obj(role="Software Engineer", dates="Jan 2018 – Jan 2024", bullets=[Obj(id="a", verified=True)])],
            projects=[Obj(bullets=[Obj(id="p", verified=True)])],
        )
        quote = "6 years of Python"
        entry = dict(requirement("Python", quote, "unknown").model_dump(), quote_verified=True)
        enrich(entry, profile, {"a": "Built a prototype in Python", "p": "Created a Python API"}, technologies, date(2026, 5, 1))
        self.assertEqual(entry["role_tenure_months"], 72)
        self.assertIsNone(entry["skill_tenure_months"])
        self.assertEqual(entry["project_evidence_ids"], ["p"])
        self.assertNotIn(entry["status"], ("met", "equivalent"))


class FilterRegressions(unittest.TestCase):
    def test_geography(self):
        for location, description in [
            ("Remote", "Must reside in California."),
            ("Remote", "Must live in Texas."),
            ("Remote", "Must reside in Canada."),
            ("Remote", "Debe residir en Alemania."),
            ("Remote", "Must work from our office."),
            ("Remote", "On-site required."),
            ("CDMX onsite", ""),
            ("Remote", "Presencial en Ciudad de México."),
            ("Hybrid Mexico City", ""),
            ("Remote", "Híbrido en México."),
        ]:
            with self.subTest(location=location, description=description):
                self.assertTrue(incompatible(location, description) or location_barrier(location, description))
                self.assertEqual(
                    reject(job(description=description, location=location), policy={}, now=NOW, country_code="MX"),
                    "geo_incompatible_deterministic",
                )
        location, description = "Remote Mexico / LATAM", "Work remotely from Mexico or Latin America."
        self.assertFalse(incompatible(location, description))
        self.assertFalse(location_barrier(location, description))

    def test_talent_pool_and_training(self):
        self.assertIsNone(
            reject(job(description="Build APIs. We retain resumes for future opportunities."), policy={}, now=NOW, country_code="MX")
        )
        self.assertIsNone(
            reject(job(title="ML Engineer", description="Build RLHF data annotation platforms."), policy={}, now=NOW, country_code="MX")
        )
        self.assertEqual(reject(job(title="Freelance AI Trainer"), policy={}, now=NOW, country_code="MX"), "ai_training_gig")
        self.assertEqual(reject(job(title="Engineering talent pool"), policy={}, now=NOW, country_code="MX"), "talent_pool")

    def test_distinct_requisitions_and_titles(self):
        with patch("backend.preferences.country", return_value="MX"):
            rows = [job(i, location=f"Remote Mexico team {i}") for i in range(1, 4)]
            self.assertEqual(classify(rows, now=NOW, policy={}), ({}, {}))
            rows = [job(1, external="same"), job(2, title="Frontend Engineer", external="same", location="Remote LATAM")]
            self.assertEqual(classify(rows, now=NOW, policy={}), ({}, {}))
            rows[1]["title"] = rows[0]["title"]
            self.assertEqual(classify(rows, now=NOW, policy={}), ({}, {2: 1}))


class HistoryRegressions(unittest.TestCase):
    def test_bad_middle_report_is_isolated(self):
        from backend import mcp_cv_reports

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE jobs(id, status, llm_rationale_json);
            CREATE TABLE cv_versions(id, job_id, created_at);
            CREATE TABLE tailored_cv_reports(version_id, revision, report);
            CREATE TABLE ats_documents(version_id, packet, reviewer, critique);
            CREATE TABLE ats_outcomes(version_id, format);
            INSERT INTO jobs VALUES(1, 'ready_for_review', '{}');
            INSERT INTO cv_versions VALUES(1,1,1),(2,1,2),(3,1,3);
        """)
        db.executemany(
            "INSERT INTO tailored_cv_reports VALUES(?, 'a', ?)",
            [(1, json.dumps({"percent": 40})), (2, "{"), (3, json.dumps({"percent": 80}))],
        )
        with patch.object(mcp_cv_reports, "load_profile", side_effect=OSError):
            with self.assertLogs(mcp_cv_reports.__name__, level="WARNING") as logged:
                history = mcp_cv_reports.reports(db, 1)
        self.assertEqual([(r["version"], r["percent"]) for r in history], [(3, 80), (1, 40)])
        self.assertIn("version 2", logged.output[0])
