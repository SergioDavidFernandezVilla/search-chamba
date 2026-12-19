import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx

from backend import automation as auto
from backend import backup, gmail
from backend.poll import database
from backend.settings import Settings


class Scheduler(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cfg = Settings(
            _env_file=None,
            database_path=self.root / "jobs.db",
            automation_enabled=True,
            automation_search_hours=0,
            automation_backup=False,
            automation_daily_hour=0,
            automation_gmail_minutes=30,
        )
        self.db = database(self.cfg.database_path)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.enterContext(patch.dict(auto.state, running=False, browser=None, error=None, logs=[]))

    async def test_idle_digest_and_gmail(self):
        auto.state["browser"] = 1
        await auto.tick(self.db, self.cfg)
        self.assertEqual(auto.status(self.db, self.cfg)["jobs"], [])
        auto.state["browser"] = None
        with patch("backend.routers.applications.sync_mail", return_value={"checked": 2, "added": 1}) as mail:
            for _ in range(3):
                await auto.tick(self.db, self.cfg)
            mail.assert_called_once()
        jobs = auto.status(self.db, self.cfg)["jobs"]
        self.assertEqual(len(jobs), 2)
        self.assertTrue(any("Últimas" in j["result"] for j in jobs))

    async def test_fault_and_recovery(self):
        self.cfg.automation_gmail_minutes = 0
        with patch.object(auto, "execute", side_effect=ValueError("secret")):
            await auto.tick(self.db, self.cfg)
        alert = auto.status(self.db, self.cfg)["jobs"][0]["alert"]
        self.assertIn("Falló", alert)
        self.assertNotIn("secret", alert)
        with self.db:
            self.db.execute("UPDATE schedules SET due=0")
        now = 1700000000
        for index in range(2):
            name, key = auto.claim(self.db, self.cfg, now)
            self.assertEqual(name, "digest")
            self.assertIsNone(auto.claim(self.db, self.cfg, now))
            with self.db:
                self.db.execute("UPDATE task_runs SET status='interrupted' WHERE id=?", (key,))
            self.assertIsNone(auto.claim(self.db, self.cfg, now))
            self.assertEqual(auto.status(self.db, self.cfg)["jobs"][0]["retry"], 1 - index)
            now += 300

    async def test_no_paid_processing(self):
        with patch("backend.routers.system.cycle") as cycle:
            await auto.execute("search", self.db, self.cfg)
            cycle.assert_awaited_once_with(0, search_only=True)

    def test_calendar(self):
        now = datetime.now(UTC)
        event = dict(id="private", summary="Entrevista con Example", start=dict(dateTime=(now + timedelta(days=1)).isoformat()))
        with self.db:
            self.db.execute("INSERT INTO companies VALUES(1,'Example','lever','demo',1,NULL)")
            self.db.execute("""INSERT INTO jobs(company_id,external_id,title,url,description,content_hash,first_seen_at)
                              VALUES(1,'id','Backend','url','Job','hash','now')""")
            self.db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(1,'today')")

        def responder(request):
            self.assertEqual(request.method, "GET")
            if "pageToken" in request.url.params:
                return httpx.Response(200, json={"items": [event]})
            return httpx.Response(
                200,
                json={
                    "items": [
                        dict(event, id="2", status="cancelled"),
                        dict(event, id="3", summary="Coffee"),
                        dict(event, id="4", attendees=[{"self": True, "responseStatus": "declined"}]),
                    ],
                    "nextPageToken": "more",
                },
            )

        with patch.object(gmail, "access", return_value="token") as access:
            with httpx.Client(transport=httpx.MockTransport(responder)) as client:
                auto.calendar(client, self.db, now)
                access.assert_called_once_with(client, calendar=True)
            with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503))) as client:
                with self.assertRaises(httpx.HTTPError):
                    auto.calendar(client, self.db, now)
        (row,) = self.db.execute("SELECT * FROM interviews")
        self.assertEqual(row["job_id"], 1)
        self.assertNotIn("private", str(tuple(row)))
        with self.assertRaises(gmail.SetupError):
            gmail.check_scope({"scope": gmail.SCOPE}, gmail.CALENDAR)

    def test_backup(self):
        sample = self.root / "test.yaml"
        sample.write_text("[]")
        self.cfg.master_profile_path = self.cfg.companies_config_path = self.cfg.blocklist_path = sample
        self.cfg.resumes_output_dir = self.root
        name = auto.archive(self.cfg)
        target = self.root / "restored"
        backup.restore(self.root / "backups" / name, target)
        backup.verify(target / "jobs.db")
