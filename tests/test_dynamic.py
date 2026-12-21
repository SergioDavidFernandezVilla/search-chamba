import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend import dynamic
from backend.history import VERSION
from backend.maintenance import needs_score
from backend.profile_editor import parse
from backend.settings import ROOT


class DynamicTests(unittest.TestCase):
    def setUp(self):
        self.profile = parse((ROOT / "config/master_profile.example.yaml").read_bytes())
        self.a, self.b = self.profile.projects
        self.key = dynamic.key(self.a)
        self.snapshot = dict(sha="a" * 40, tests=8, benchmarks=0, architecture=["CI"], own=1)

    def test_complement(self):
        duplicate = self.a.model_copy(deep=True)
        duplicate.id = "z"
        for b in duplicate.bullets:
            b.id += "z"
        self.profile.projects.append(duplicate)
        req = dict(name="Go", kind="mandatory", status="met", evidence_ids=[self.a.bullets[1].id])
        result = dynamic.ranking(self.profile, dict(title="Go Python"), [req], "backend_fullstack", {})
        self.assertEqual(result["selected"], [self.a.id, self.b.id])
        cv = self.profile.model_copy(deep=True)
        dynamic.personalize(cv, self.profile, result)
        self.assertEqual(cv.projects[0].bullets[0].id, self.a.bullets[1].id)
        self.assertEqual(len(cv.projects), 2)
        self.assertTrue(all(r["score"] <= 100 for r in result["projects"]))

    def test_unverified_quote(self):
        req = dict(name="Go", kind="mandatory", status="unknown", quote_verified=False)
        self.assertFalse(dynamic.ranking(self.profile, dict(title="go remote"), [req], None, {})["selected"])

    def test_private(self):
        self.b.confidential = True
        result = dynamic.usable(self.profile, {self.key: None})
        self.assertEqual(result.projects, [])
        self.assertNotIn(self.b.id, str(dynamic.outbound("Score", {}, self.profile)))

    def test_proposal_and_stale(self):
        records = {self.key: self.snapshot}
        hint = dynamic.suggestions(self.profile, records)[0]
        self.assertIn("8 test files", hint["proposal"])
        self.a.bullets[0].source_sha = hint["sha"]
        self.assertFalse(dynamic.suggestions(self.profile, records)[0]["proposal"])
        self.snapshot["sha"] = "b" * 40
        self.assertTrue(dynamic.suggestions(self.profile, records)[0]["warnings"])
        self.assertNotIn(self.a.bullets[0], dynamic.usable(self.profile, records).projects[0].bullets)
        self.snapshot["own"] = 0
        self.assertIsNone(dynamic.suggestions(self.profile, records)[0]["proposal"])

    def test_revision(self):
        raw = dict(requirements=[], algorithm=VERSION, profile_revision=dynamic.fingerprint(self.profile))
        self.profile.personal["email"] = "different@example.org"
        self.assertFalse(needs_score(raw, self.profile))
        self.a.confidential = True
        self.assertTrue(needs_score(raw, self.profile))

    def test_local_metrics(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "sample.db"
        db = sqlite3.connect(path)
        db.execute("create table companies(active integer)")
        db.close()
        self.a.id = "proj_chamba"
        self.a.bullets[0].text = "200 active company boards"
        self.assertIn("200", dynamic.suggestions(self.profile, {}, path)[0]["warnings"][0])
