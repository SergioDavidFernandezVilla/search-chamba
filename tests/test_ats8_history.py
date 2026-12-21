import sqlite3
import unittest
from contextlib import nullcontext
from unittest.mock import patch

from backend import mcp_cv, mcp_cv_reports


class HistoryTests(unittest.TestCase):
    def test_selected_report_isolated_from_unreadable_siblings(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE jobs(id, status, llm_rationale_json);
            CREATE TABLE cv_versions(id, job_id, created_at);
            CREATE TABLE tailored_cv_reports(version_id, revision, report);
            CREATE TABLE ats_documents(version_id, packet, reviewer, critique);
            CREATE TABLE ats_outcomes(version_id, format);
            INSERT INTO jobs VALUES(1, 'ready_for_review', '{"cv_report":{"version":2}}');
            INSERT INTO cv_versions VALUES(1,1,1),(2,1,2),(3,1,3),(4,2,4);
            INSERT INTO tailored_cv_reports VALUES(1,'a','{'),(2,'a','{"version":99}'),(3,'b','{}'),(4,'c','{}');
        """)
        with (
            patch.object(mcp_cv, "reader", side_effect=lambda: nullcontext(db)),
            patch.object(mcp_cv_reports, "load_profile", side_effect=OSError),
            patch.object(mcp_cv, "public_report", side_effect=lambda item: item),
        ):
            self.assertEqual([r["version"] for r in mcp_cv_reports.reports(db, 1)], [3, 2])
            with self.assertRaisesRegex(LookupError, "dañado"):
                mcp_cv.get_cv_report(1, 1)
            current = mcp_cv.get_cv_report(1)
            self.assertEqual(current["latest_version"], 3)
            self.assertEqual(current["report"]["version"], 2)
            self.assertTrue(current["report"]["stale"])
            self.assertEqual(mcp_cv.get_cv_report(1, 3)["report"]["version"], 3)
            with self.assertRaises(LookupError):
                mcp_cv.get_cv_report(1, 4)
            with self.assertRaises(LookupError):
                mcp_cv.get_cv_report(99)
