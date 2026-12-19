import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from backend import market
from backend.poll import database


class MarketTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = database(root / "market.db")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("INSERT INTO companies VALUES(1,'Demo','lever','demo',1,NULL)")
        self.profile = SimpleNamespace(skills=[SimpleNamespace(items=["Python 3.12", "Postgres", "Go (chi)"])])
        self.now = datetime(2026, 1, 8, tzinfo=UTC)

    def job(self, n, text, date="2026-01-04", title="Backend Developer", mx="likely", score=70, duplicate=None):
        self.db.execute(
            """INSERT INTO jobs(id,company_id,external_id,title,url,description,content_hash,
             published_at,first_seen_at,status,remote_eligible,match_score,duplicate_of)
             VALUES(?,1,?,?,'url',?,?,?,'2026-01-05','scored',?,?,?)""",
            (n, str(n), title, text, str(n) + text, date, mx, score, duplicate),
        )

    def report(self, **kwargs):
        self.db.commit()
        data = market.report(self.db, self.profile, now=self.now, **kwargs)
        self.db.rollback()
        return data

    def test_technology_boundaries(self):
        self.assertEqual(
            market.technologies("Golang, Go, k8s, Kubernetes, postgres, PostgreSQL, NodeJS, Node.js"),
            {"Go", "Kubernetes", "PostgreSQL", "Node.js"},
        )
        self.assertEqual(
            market.technologies("JavaScript, C++20, C#, React.js, go to market, Django"), {"JavaScript", "C++", "C#", "React", "Django"}
        )

    def test_comparable_windows(self):
        for i in range(1, 6):
            self.job(i, "Salario mensual entre 50,000 y 70,000 pesos mexicanos")
            self.job(i + 5, "Salario mensual MXN 40,000 a 60,000", "2025-12-27")
        self.job(11, "Annual salary between CHF 80k and 90k")
        data = {r["currency"]: r for r in self.report()["salaries"]}
        self.assertAlmostEqual(data["MXN"]["delta_pct"], 20)
        self.assertEqual(data["MXN"]["prior_mid"], 600000)
        self.assertIsNone(data["CHF"]["delta_pct"])

    def test_amounts(self):
        for text, expected in [
            ("Annual salary USD $100k – $120k", ("USD", 100000, 120000)),
            ("Salario mensual de $40,000 a $50,000 MXN", ("MXN", 480000, 600000)),
            ("Annual pay range €73.300 — €115.900 EUR", ("EUR", 73300, 115900)),
            ("CAD 8,000 to 9,000 per month", ("CAD", 96000, 108000)),
            ("Salary range $10,000 to $15,000 annually", None),
            ("Salary USD 80,000 - 100,000", None),
            ("Annual salary USD 1 - 1", None),
            ("Salary USD 50 to 70 per hour", None),
            ("Annual OTE compensation USD 150k-200k", None),
            ("Annual salary USD 120k - EUR 150k", None),
            ("Annual salary USD 80k-100k. Annual salary USD 90k-120k", None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(market.salary(text), expected)

    def test_windows_aliases_and_filters(self):
        self.job(1, "Python Python, Docker. Annual salary USD 100k to 120k")
        self.job(2, "Go, Python, K8s", None, "Data Engineer", "incompatible")
        self.job(3, "Docker", "2026-01-01")
        self.job(4, "Rust", "2025-12-25")
        self.job(5, "Scala", "2026-01-09")
        self.job(6, "Java", duplicate=1)
        data = self.report()
        self.assertEqual((data["total"], data["previous"], data["fallback"], data["eligible"]), (2, 1, 1, 1))
        results = {r["name"]: r for r in data["technologies"]}
        self.assertEqual(results["Docker"]["delta"], -50)
        self.assertEqual(results["Python"]["count"], 2)
        self.assertEqual(data["salaries"][0]["mid"], 110000)
        self.assertEqual([r["name"] for r in data["recommendations"]], ["Docker"])
        self.assertEqual(self.report(mexico=True)["total"], 1)
        self.assertEqual(self.report(role="Datos")["total"], 1)
        self.assertEqual(self.report(role="Backend")["total"], 1)
        self.assertEqual(self.report(role="Datos")["recommendations"], [])

    def test_no_prior_and_small_scores(self):
        self.job(1, "Go, Golang, PostgreSQL", date="invalid")
        self.job(2, "Java", score=54)
        result = self.report()
        self.assertEqual(result["recommendations"], [])
        self.assertTrue(result["limited"])
        self.assertTrue(all(r["delta"] is None for r in result["technologies"]))

    def test_career_cohorts(self):
        self.job(1, "Python")
        self.db.execute("UPDATE jobs SET status='submitted'")
        self.db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(1,'2025-12-01T00:00:00Z')")
        for stage in ("screen", "technical", "offer", "hired"):
            self.db.execute("INSERT INTO application_events(job_id,stage,recorded_at) VALUES(1,?,'2026-01-01')", (stage,))
        rows = self.report(months=6, role="Datos")["outcomes"]
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-2], dict(month="2025-12", total=1, recent=0, reply=1, interview=1, offer=1, hired=1))
        self.assertEqual(rows[-1]["total"], 0)
