import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from backend import networking as net
from backend import tracking


def seed(db):
    db.row_factory = sqlite3.Row
    schema = (Path(__file__).parents[1] / "backend/schema.sql").read_text()
    db.executescript(schema)
    db.executescript(schema)
    with db:
        db.execute("INSERT INTO companies VALUES(1,'Demo','lever','demo',1,NULL)")
        db.execute("""INSERT INTO jobs(id,company_id,external_id,title,url,description,
            content_hash,first_seen_at,status) VALUES(1,1,'1','Demo','','','test','','scored')""")


def isolated(root):
    fake = Obj(ROOT=root, Settings=None, PLACEHOLDER=None, settings=Obj(resumes_output_dir=root, min_match_score=75))
    return {
        "backend.settings": fake,
        "backend.ats": Obj(Board=BaseModel, Poller=None),
        "backend.autofill.runner": Obj(run=None, trusted=lambda *_: False),
        "backend.poll": Obj(database=lambda: sqlite3.connect(root / "synthetic.db"), seed=None, save=None),
        "backend.profile": Obj(load_profile=None),
        "backend.pipeline.__main__": Obj(process=None),
    }


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        seed(self.db)
        self.person = net.Contact(alias="Example", company="Demo", kind="peer", revision=0)
        with self.db as db:
            net.save_contact(db, self.person)

    def test_reminders_and_revision(self):
        event = net.Interaction(kind="meeting", note="Demo", revision=1, next_action="Follow up", due="2027-01-01", job_id=1)
        with self.db as db:
            net.interaction(db, 1, event)
        with self.assertRaises(HTTPException) as err, self.db as db:
            net.interaction(db, 1, event)
        self.assertEqual(err.exception.status_code, 409)
        self.assertEqual(net.contact_list(self.db)[0]["due"], "2027-01-01")
        with self.db as db:
            net.interaction(db, 1, net.Interaction(kind="completed", revision=2, note="Done"))
        self.assertIsNone(net.contact_list(self.db)[0]["due"])
        self.assertEqual(len(net.timeline(self.db, 1)["events"]), 2)

    def test_referral_is_not_a_second_application(self):
        pending = net.Attribution(revision=0, channel="linkedin", referral="requested", contact_id=1)
        with self.db as db:
            net.attribute(db, 1, pending)
        with self.db as db:
            tracking.decide_job(db, 1, "submitted", "")
        with self.db as db:
            net.attribute(db, 1, net.Attribution(revision=1, channel="referral", referral="confirmed", contact_id=1))
        (row,) = tracking.applications(self.db)
        self.assertEqual((row["channel"], row["referral"], row["ats"]), ("referral", "confirmed", "lever"))
        self.assertNotIn("Example", str(row))
        self.assertEqual([e["note"] for e in net.timeline(self.db, 1)["events"]], ["confirmed", "requested"])

    def test_removal_preserves_channel(self):
        with self.db as db:
            net.attribute(db, 1, net.Attribution(revision=0, channel="recruiter", contact_id=1))
        with self.assertRaises(HTTPException), self.db as db:
            net.remove_contact(db, 1, net.Revision(revision=0))
        self.assertEqual(net.channel(self.db, 1)["contact_id"], 1)
        with self.db as db:
            net.remove_contact(db, 1, net.Revision(revision=1))
        self.assertIsNone(net.channel(self.db, 1)["contact_id"])
        self.assertEqual(net.channel(self.db, 1)["channel"], "recruiter")
        self.assertEqual(net.contact_list(self.db), [])

    def test_validation(self):
        with self.assertRaises(ValidationError):
            net.Attribution(revision=0, channel="referral", referral="requested")
        with self.assertRaises(ValidationError):
            net.Interaction(revision=1, kind="response", note="Demo", due="2027-01-02")
        with self.assertRaises(HTTPException), self.db as db:
            net.attribute(db, 1, net.Attribution(revision=0, channel="direct", contact_id=99))
        with self.assertRaises(HTTPException), self.db as db:
            net.attribute(db, 1, net.Attribution(revision=2, channel="direct"))

    def test_unknown_legacy(self):
        with self.db as db:
            tracking.decide_job(db, 1, "submitted", "")
        self.assertEqual(tracking.applications(self.db)[0]["channel"], "unknown")


class Routes(unittest.IsolatedAsyncioTestCase):
    async def test_contact_flow(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            db = sqlite3.connect(path / "synthetic.db")
            seed(db)
            db.close()
            with patch.dict(sys.modules, isolated(path)):
                from api_isolation import isolated_app

                app = isolated_app()
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
                    body = dict(alias="Test", company="Demo", kind="peer", revision=0)
                    self.assertEqual((await client.post("/contacts", json=body)).status_code, 403)
                    client.headers["X-Chamba"] = "1"
                    self.assertEqual((await client.post("/contacts", json=body)).status_code, 201)
                    self.assertEqual((await client.put("/contacts/1", json=dict(body, revision=1))).status_code, 200)
                    link = dict(channel="community", revision=0, contact_id=1)
                    self.assertEqual((await client.put("/jobs/1/channel", json=link)).status_code, 200)
                    self.assertEqual((await client.get("/jobs/1/channel")).json()["channel"], "community")
                    note = dict(kind="meeting", note="Local", job_id=1, revision=2)
                    self.assertEqual((await client.post("/contacts/1/events", json=note)).status_code, 201)
                    history = (await client.get("/contacts/1/events")).json()
                    self.assertEqual(len(history["links"]), 1)
                    self.assertEqual(len(history["events"]), 1)
                    self.assertEqual((await client.post("/contacts/1/remove", json={"revision": 3})).status_code, 200)
                    self.assertEqual((await client.get("/contacts")).json(), [])
