import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx

from backend import api, api_dependencies
from backend.poll import database

HEADERS = {"X-Chamba": "1"}


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = folder / "test.db"
        self.enterContext(patch.object(api_dependencies, "database", lambda: database(self.path)))
        boards = folder / "companies.yaml"
        boards.write_text("[]")
        self.enterContext(patch.object(api.cfg, "companies_config_path", boards))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://testserver")
        )
        with closing(api.connect()) as db, db:
            db.execute("INSERT INTO companies(name,ats,board_token,active) VALUES('A','lever','a',1)")
            db.execute("""INSERT INTO jobs(company_id,external_id,title,url,description,
                content_hash,first_seen_at) VALUES(1,'a','Backend','https://jobs.lever.co/a',
                '&lt;p&gt;Remote&lt;/p&gt;','hash','2026-12-15')""")

    async def test_favorites(self):
        from backend import mcp_tools

        self.enterContext(patch.object(mcp_tools.settings, "database_path", self.path))
        url = "/jobs/1/favorite?saved=true"

        async def favorites(extra=""):
            return (await self.client.get("/queue?saved_only=true" + extra)).json()

        self.assertEqual((await favorites())["total"], 0)
        self.assertEqual((await self.client.put(url)).status_code, 403)
        self.assertEqual((await self.client.put("/jobs/9/favorite?saved=true", headers=HEADERS)).status_code, 404)
        for changed in [True, False]:
            response = await self.client.put(url, headers=HEADERS)
            self.assertEqual(response.json(), {"changed": changed, "saved": True})
        self.assertEqual((await favorites("&status=submitted"))["total"], 0)
        self.assertTrue((await favorites("&q=backend"))["items"][0]["saved"])
        self.assertEqual(mcp_tools.search_jobs(saved_only=True)["items"][0]["id"], 1)
        response = await self.client.put("/jobs/1/favorite?saved=false", headers=HEADERS)
        self.assertTrue(response.json()["changed"])
        self.assertEqual((await favorites())["total"], 0)
        self.assertEqual(mcp_tools.search_jobs(saved_only=True)["items"], [])
        self.assertFalse((await self.client.get("/queue")).json()["items"][0]["saved"])

    async def test_queue(self):
        with closing(api.connect()) as db, db:
            for n in range(5):
                db.execute(
                    """INSERT INTO jobs(company_id,external_id,title,url,description,
                    content_hash,first_seen_at,status,match_score,remote_eligible)
                    VALUES(1,?,?,'url','text','h','2026-01-01','scored',?,'likely')""",
                    (str(n), f"Programación {n}", 81 + n),
                )
        page = (await self.client.get("/queue?status=auto&size=2&page=2")).json()
        self.assertEqual((page["status"], page["total"], page["page"]), ("scored", 5, 2))
        self.assertEqual([j["match_score"] for j in page["items"]], [83, 82])
        page = (await self.client.get("/queue?size=2&focus=1")).json()
        self.assertEqual(page["page"], 3)
        self.assertEqual(page["items"][-1]["id"], 1)
        params = dict(q="CIÓN", region="likely", ats="lever", tier="recommended", minimum=83)
        page = (await self.client.get("/queue", params=params)).json()
        self.assertEqual(page["total"], 2)
        self.assertEqual((await self.client.get("/queue?size=101")).status_code, 422)
        self.assertEqual((await self.client.get("/queue?decision=absent")).json()["total"], 0)

    async def test_decision(self):
        self.assertEqual(len((await self.client.get("/jobs")).json()), 1)
        for status in ["skipped", "submitted"]:
            response = await self.client.put("/jobs/1", headers=HEADERS, json={"status": status, "notes": "test"})
            self.assertEqual(response.status_code, 200)
            detail = (await self.client.get("/jobs/1")).json()
            self.assertEqual((detail["status"], detail["notes"], detail["description"]), (status, "test", "Remote"))
            self.assertFalse(detail["can_open"])

    async def test_guards(self):
        self.assertEqual((await self.client.post("/sync")).status_code, 403)
        self.assertEqual((await self.client.post("/sync", headers={**HEADERS, "Origin": "https://elsewhere.example"})).status_code, 403)
        self.assertEqual((await self.client.post("/jobs/1/autofill", headers=HEADERS)).status_code, 409)
        self.assertEqual((await self.client.get("/jobs/1/pdf")).status_code, 404)
        self.assertEqual((await self.client.get("/jobs/999")).status_code, 404)

    async def test_block(self):
        path = self.path.with_suffix(".yaml")
        path.write_bytes((api.ghost.ROOT / "config/blocklist.example.yaml").read_bytes())
        with patch.object(api.ghost, "BLOCKLIST", path):
            r = await self.client.post("/jobs/1/block", headers=HEADERS)
            self.assertEqual(r.json(), {"blocked": "A"})
            self.assertIn("A", api.ghost.rules()["custom_blocked"]["company_name"])
            self.assertEqual((await self.client.get("/jobs/1")).json()["status"], "rejected_filter")

    async def test_boards(self):
        for enabled in [True, False]:
            data = dict(name="A", ats="lever", board_token="a", active=enabled)
            r = await self.client.put("/companies", headers=HEADERS, json=data)
            self.assertEqual(r.json(), [data])
            self.assertEqual((await self.client.get("/companies")).json(), [data])

    async def test_market(self):
        with closing(api.connect()) as db, db:
            db.execute("UPDATE jobs SET published_at=datetime('now','-1 day'),description='Python Python'")
        result = await self.client.get("/market")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["total"], 1)
        self.assertNotIn("Python Python", result.text)
        for query in ("days=0", "months=100", "role=invalid"):
            self.assertEqual((await self.client.get("/market?" + query)).status_code, 422)
