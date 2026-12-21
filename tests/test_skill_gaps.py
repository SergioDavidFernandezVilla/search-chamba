import json
import sqlite3
import unittest
from types import SimpleNamespace as NS

from backend import skill_gaps as gaps
from backend.history import VERSION


def profile():
    def bullet(k, text, verified=True):
        return NS(id=k, text=text, verified=verified)

    return NS(
        skills=[NS(items=["AWS", "Java"])],
        projects=[
            NS(confidential=True, stack="Java", bullets=[bullet("secret", "Used Kubernetes.")]),
            NS(
                confidential=False,
                stack="Python",
                bullets=[bullet("b", "CI checks with LocalStack emulating AWS."), bullet("c", "Used Java.", False)],
            ),
        ],
        experiences=[],
    )


class SkillGapTests(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE companies(id,name,active);
        CREATE TABLE jobs(id,title,description,location,match_score,remote_eligible,duplicate_of,status,llm_rationale_json,company_id);
        CREATE TABLE applications(job_id,submitted_at);
        CREATE TABLE vacancy_checks(job_id,state);
        INSERT INTO companies VALUES(1,'Example',1);
        """)
        q = "Python or Java and Kubernetes."
        req = dict(kind="mandatory", quote=q, quote_verified=True, name="Test", status="unknown")
        data = json.dumps(
            dict(
                algorithm=VERSION,
                profile_revision="current",
                requirements=[req, dict(req, quote="Go"), dict(req, quote="AWS", quote_verified=False)],
                decision="review",
                track="backend_fullstack",
            )
        )
        for i in range(1, 7):
            db.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,1)",
                (
                    i,
                    "Engineer",
                    q + " AWS.",
                    "",
                    60,
                    "likely" if i == 1 else "confirmed",
                    1 if i == 2 else None,
                    "rejected_filter" if i == 5 else "scored",
                    data if i != 5 else None,
                ),
            )
            db.execute("INSERT INTO vacancy_checks VALUES(?,?)", (i, "closed" if i == 3 else "active"))
        db.execute("INSERT INTO applications VALUES(4,'sent')")
        self.db = db
        self.d = gaps.snapshot(db, "current")

    def test_profile_revision_excludes_active_gaps_without_erasing_history(self):
        state = self.db.total_changes
        before = self.db.execute("SELECT id,llm_rationale_json FROM jobs ORDER BY id").fetchall()
        self.assertEqual(gaps.simulate(self.d, profile())["cohort"], 2)
        stale = gaps.snapshot(self.db, "new")
        self.assertFalse(any(j["active"] for j in stale["jobs"]))
        self.assertEqual(gaps.simulate(stale, profile())["cohort"], 0)
        self.assertEqual(gaps.simulate(stale, profile(), scope="evaluated")["cohort"], 4)
        self.assertEqual(before, self.db.execute("SELECT id,llm_rationale_json FROM jobs ORDER BY id").fetchall())
        self.assertEqual(state, self.db.total_changes)

    def test_workflow_target_is_partial_cloud_evidence(self):
        p = profile()
        p.projects[1].bullets[0].text = "Built a CI/CD workflow targeting AWS ECR and EKS."
        proven, _, _, partial = gaps.inventory(p)
        self.assertIn("ci/cd", proven)
        self.assertNotIn("aws", proven)
        self.assertIn("aws", partial)

    def test_filters_and_citations(self):
        d = self.d
        self.assertEqual((d["total"], d["duplicates"], d["evaluated"]), (6, 1, 4))
        self.assertEqual((d["market"]["aws"], d["unique"]["aws"]), (6, 5))
        r = gaps.simulate(d, profile())
        self.assertEqual(r["cohort"], 2)
        self.assertEqual(gaps.simulate(d, profile(), scope="confirmed")["cohort"], 1)
        self.assertEqual(gaps.simulate(d, profile(), scope="evaluated")["cohort"], 4)
        self.assertEqual(gaps.simulate(d, profile(), scope="review")["cohort"], 2)
        self.assertEqual(gaps.simulate(d, profile(), minimum=75)["before"], None)
        self.assertEqual(gaps.simulate(d, profile(), track="other")["analyzed"], 0)
        self.assertEqual(next(s for s in r["choices"] if s["key"] == "aws")["demand"], 0)

    def test_evidence_boundaries(self):
        proven, stack, declared, partial = gaps.inventory(profile())
        self.assertIn("aws", partial)
        self.assertEqual(stack, {"python"})
        self.assertIn("java", declared)
        self.assertFalse(proven & {"kubernetes", "aws", "java"})

    def test_or_alias_overlap_and_no_persistence(self):
        def run(*keys):
            return gaps.simulate(self.d, profile(), selected=keys)

        self.assertEqual(run("Java")["scenario"]["gain"], 0)
        r = run("K8s", "Kubernetes", "python", "Java")
        self.assertEqual(r["before"], 50)
        self.assertEqual(r["scenario"]["after"], 100)
        self.assertEqual(r["scenario"]["completed"], 2)
        self.assertEqual(r["combinations"][0]["gain"], 50)
        self.assertEqual(run()["scenario"]["gain"], 0)
        self.assertEqual(run()["path"][0]["key"], "kubernetes")

    def test_overrides_and_empty(self):
        self.assertFalse(gaps.demands((("Java", "mandatory", ()),), (("java", "ignored"),)))
        self.assertEqual(gaps.simulate(self.d, profile(), minimum=99)["scenario"]["after"], None)

    def test_inactive_company_preserves_historical_gaps(self):
        before = self.db.execute("SELECT id,llm_rationale_json FROM jobs ORDER BY id").fetchall()
        self.db.execute("UPDATE companies SET active=0")
        result = gaps.snapshot(self.db, "current")
        self.assertEqual(gaps.simulate(result, profile())["cohort"], 0)
        self.assertEqual(gaps.simulate(result, profile(), scope="evaluated")["cohort"], 4)
        self.assertEqual(before, self.db.execute("SELECT id,llm_rationale_json FROM jobs ORDER BY id").fetchall())
