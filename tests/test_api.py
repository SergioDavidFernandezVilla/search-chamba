import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from backend import api
from backend.poll import database

HEADERS = {"X-Chamba":"1"}


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "test.db"
        self.enterContext(patch.object(api, "database", lambda: database(self.path)))
        boards = folder / "companies.yaml"
        boards.write_text("[]")
        self.enterContext(patch.object(api.cfg, "companies_config_path", boards))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app),base_url="http://testserver"))
        with api.closing(api.connect()) as db, db:
            db.execute("INSERT INTO companies(name,ats,board_token,active) VALUES('A','lever','a',1)")
            db.execute("""INSERT INTO jobs(company_id,external_id,title,url,description,
                content_hash,first_seen_at) VALUES(1,'a','Backend','https://jobs.lever.co/a',
                '&lt;p&gt;Remote&lt;/p&gt;','hash','2026-12-15')""")

    async def test_decision(self):
        self.assertEqual(len((await self.client.get("/jobs")).json()),1)
        for status in ["skipped","submitted"]:
            response=await self.client.put("/jobs/1",headers=HEADERS,json={"status":status,"notes":"test"})
            self.assertEqual(response.status_code,200)
            detail=(await self.client.get("/jobs/1")).json()
            self.assertEqual((detail["status"],detail["notes"],detail["description"]),(status,"test","Remote"))
            self.assertFalse(detail["can_open"])

    async def test_guards(self):
        self.assertEqual((await self.client.post("/sync")).status_code,403)
        self.assertEqual((await self.client.post("/sync",headers={**HEADERS,"Origin":"https://elsewhere.example"})).status_code,403)
        self.assertEqual((await self.client.post("/jobs/1/autofill",headers=HEADERS)).status_code,409)
        self.assertEqual((await self.client.get("/jobs/1/pdf")).status_code,404)
        self.assertEqual((await self.client.get("/jobs/999")).status_code,404)

    async def test_block(self):
        path=self.path.with_suffix(".yaml")
        path.write_bytes(api.ghost.BLOCKLIST.read_bytes())
        with patch.object(api.ghost,"BLOCKLIST",path):
            r=await self.client.post("/jobs/1/block",headers=HEADERS)
            self.assertEqual(r.json(),{"blocked":"A"})
            self.assertIn("A",api.ghost.rules()["custom_blocked"]["company_name"])
            self.assertEqual((await self.client.get("/jobs/1")).json()["status"],"rejected_filter")

    async def test_boards(self):
        for enabled in [True,False]:
            data=dict(name="A",ats="lever",board_token="a",active=enabled)
            r=await self.client.put("/companies",headers=HEADERS,json=data)
            self.assertEqual(r.json(),[data])
            self.assertEqual((await self.client.get("/companies")).json(),[data])
