import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import HTTPException

from backend import calibration, evaluation, intelligence, migrations
from backend.pipeline.assessment import Requirement, assessment, audit


class Quality(unittest.TestCase):
    def test_concept_validation(self):
        for requirement, text, expected in [
            ("Integración continua", "Maintained GitHub Actions pipelines", "met"),
            ("Sistemas distribuidos", "Operated distributed systems", "met"),
            ("Pruebas unitarias", "Built automated tests with pytest", "met"),
            ("Python", "Built a service in Django", "met"),
            ("Liderazgo de equipos", "Developed a CSS framework", "unknown"),
            ("Python", "Never used Python in production", "unknown"),
            ("3 years of Python", "Used Python for 1 year", "unknown"),
            ("3 years of Python", "Used Python for 4 years", "met"),
            ("Kubernetes", "Managed Docker images", "unknown"),
            ("Python and Rust", "Built FastAPI applications", "unknown"),
            ("Rust or Python", "Maintained Python APIs", "met"),
        ]:
            with self.subTest(requirement=requirement, text=text):
                req = Requirement(
                    kind="mandatory", name=requirement, quote=requirement, status="met", explanation="demo", evidence_ids=["b"]
                )
                entry = audit([req], [requirement], {"b": text})[0]
                self.assertEqual(entry["status"], expected)
                self.assertEqual(entry["evidence_ids"], ["b"] if expected == "met" else [])

    def test_weighted_coverage(self):
        rows = [
            dict(kind=kind, name=kind, status=status)
            for kind, status in [("mandatory", "met"), ("preferred", "unknown"), ("learnable", "unknown")]
        ]
        result = assessment(dict(requirements=rows))
        self.assertEqual(result["coverage"], 57)
        rows[0]["status"] = "missing"
        self.assertEqual(assessment(dict(requirements=rows))["decision"], "blocked")

    def test_calibration(self):
        labels = {str(i): i >= 20 for i in range(40)}
        scores = {str(i): 50 + i for i in range(40)}
        self.assertIsNone(intelligence.calibrate({}, scores, 75))
        self.assertIsNone(intelligence.calibrate({k: True for k in labels}, scores, 75))
        result = intelligence.calibrate(labels, scores, 75)
        self.assertEqual(result["suggested"], 70)
        self.assertEqual(result["n"], 40)
        self.assertLessEqual(result["fn"], 1)

    def test_paired_latency(self):
        run = dict(
            provider="local",
            model="m",
            scores={"1": 80, "2": 60, "3": 30},
            latency_ms={"1": 50, "2": 150, "3": 999},
            errors={"4": "Timeout"},
            cost_usd=0.3,
        )
        data = intelligence.provider_stats(run, {"1", "2"})
        self.assertEqual((data["p50"], data["p95"], data["errors"]), (100, 150, 1))
        self.assertAlmostEqual(data["cost_per_success"], 0.1)


class LocalData(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(evaluation, "folder", return_value=self.root))
        db = self.db = self.enterContext(closing(sqlite3.connect(":memory:")))
        db.row_factory = sqlite3.Row
        migrations.migrate(db)
        with db:
            db.executemany(
                "INSERT INTO companies VALUES(?,?,?,?,1,NULL)", [(1, "Example Inc", "lever", "example"), (2, "Example", "ashby", "example")]
            )
            text = " ".join("word" + str(i) for i in range(90))
            raw = json.dumps(dict(requirements=[dict(name="Python", kind="mandatory", status="met")]))
            db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,description,url,location,
                content_hash,first_seen_at,match_score,status,llm_rationale_json)
                VALUES(?,?,?,?,?,'Remote',?,'2026-01-01',?,'scored',?)""",
                [
                    (
                        1 + i % 2,
                        str(i),
                        "Backend Engineer" if i < 2 else "Other " + str(i),
                        text + " extra" * i if i < 2 else "unrelated",
                        "url" + str(i),
                        str(i),
                        65 + i,
                        raw,
                    )
                    for i in range(12)
                ],
            )

    def test_field_isolation(self):
        evaluation.sample(self.db, self.root / "prior", 1)
        for name in ("cases.json", "historical.json", "labels.json"):
            (self.root / "prior" / name).rename(self.root / name)
        with self.db:
            self.db.execute("""INSERT INTO calibration_cases(dataset,job_id,title,content_hash,description)
                VALUES('validation',2,'Engineer','1','demo')""")
        self.assertEqual(evaluation.field_sample(self.db, self.root), 10)
        cases = evaluation.load(self.root / "field/cases.json")
        self.assertFalse({"0", "1"} & {r["content_hash"] for r in cases})
        self.assertEqual(len({r["ats"] for r in cases}), 2)
        with self.assertRaises(FileExistsError):
            evaluation.field_sample(self.db, self.root)
        key = cases[0]["id"]
        calibration.annotate(self.db, "field", key, True, 0)
        self.assertEqual(calibration.dashboard(self.db, "field", None)["metrics"]["n"], 1)
        self.assertEqual(evaluation.load(self.root / "labels.json"), {})
        with self.assertRaises(HTTPException):
            calibration.annotate(self.db, "field", key, False, 0)

    def test_candidates_never_merge(self):
        result = intelligence.duplicates(self.db)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["pairs"][0]["left"]["ats"], "lever")
        self.assertEqual(self.db.execute("SELECT count(duplicate_of) FROM jobs").fetchone()[0], 0)
        self.assertEqual(sum(r["total"] for r in intelligence.sources(self.db)), 12)
        self.assertTrue(all(r["rate"] is None for r in intelligence.sources(self.db)))

    def test_frozen_ranking(self):
        name = calibration.snapshot(self.db, "ranking", "demo", list(range(1, 13)))
        labels = {str(i): i > 6 for i in range(1, 13)}
        self.assertEqual(intelligence.rank_experiment(self.db, name, {}), [])
        result = intelligence.rank_experiment(self.db, name, labels)
        self.assertEqual(len(result), 4)
        self.assertGreater(result[1]["ndcg"], result[0]["ndcg"])
        self.db.execute("UPDATE jobs SET match_score=0")
        self.assertEqual(result, intelligence.rank_experiment(self.db, name, labels))
