"""No live data or Windows approval dialogs in this suite."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

try:
    import mcp
except ModuleNotFoundError:
    raise unittest.SkipTest("Instala requirements-mcp.txt")

from backend import migrations, mcp_tools as tools, mcp_writes as writes
from backend.mcp_server import build_server


class Writes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.db"
        self.enterContext(patch.object(tools.settings, "database_path", path))
        self.confirm = self.enterContext(patch.object(writes, "approve", return_value=True))
        self.db = self.enterContext(closing(sqlite3.connect(path)))
        migrations.migrate(self.db)
        with self.db as db:
            db.execute("INSERT INTO companies VALUES(1,'Example','lever','demo',1,NULL)")
            db.executemany("""INSERT INTO jobs(company_id,external_id,title,description,url,
                content_hash,first_seen_at,status) VALUES(1,?,'Engineer','','url','x','now',?)""",
                [('a','new'),('b','submitted')])
            db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(2,'now')")

    async def test_opt_in_and_schema(self):
        server = build_server(writes=True)
        names = {t.name for t in await server.list_tools() if not t.annotations.readOnlyHint}
        self.assertEqual(names, {"save_job", "record_interview", "update_application"})
        self.assertFalse(names.intersection(t.name for t in await build_server().list_tools()))
        for args in ({"stage": "wrong", "revision": 0}, {"stage": "screen", "revision": -1},
                     {"stage": "screen", "revision": 0, "note": "x"*251}):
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
