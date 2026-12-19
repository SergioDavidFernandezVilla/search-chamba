import base64
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from backend import github_inventory as gh
from backend.routers.system import InventoryAction
from backend.settings import ROOT, Settings


class Inventory(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cfg = Settings(
            _env_file=None,
            database_path=directory / "jobs.db",
            master_profile_path=ROOT / "config/master_profile.example.yaml",
            chamba_github_token="test-only",
            github_app_client_id="example",
        )
        self.enterContext(patch.object(gh, "settings", cfg))
        self.enterContext(patch.object(gh, "paused", False))
        self.enterContext(patch.object(gh, "session", {}))
        self.enterContext(patch.object(gh, "pending", {}))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.MockTransport(self.reply)))
        self.calls = []
        self.sha = "a" * 40
        self.private = True
        self.truncated = False
        self.error = None
        self.user = 12
        self.oauth = {"error": "authorization_pending"}

    def reply(self, req):
        path = req.url.path
        self.calls.append(path)
        if req.url.host == "github.com":
            self.assertNotIn("authorization", req.headers)
            return httpx.Response(
                200,
                json=({"user_code": "SHOW", "device_code": "hidden", "expires_in": 300} if path == "/login/device/code" else self.oauth),
            )
        self.assertEqual(req.url.host, "api.github.com")
        self.assertEqual(req.method, "GET")
        self.assertIn(req.headers["Authorization"], ["Bearer test-only", "Bearer device-secret"])
        if self.error:
            return httpx.Response(self.error, headers={"Location": "https://other.invalid/"})
        repo = dict(id=123, full_name="example/tools", private=self.private, default_branch="main")
        files = [
            "requirements.txt",
            ".env",
            "tests/test_api.py",
            "scripts/benchmark.py",
            "backend/routers/health.py",
            ".github/workflows/ci.yaml",
            "Dockerfile",
            "vendor/go.mod",
        ]
        responses = {
            "/user": {"id": self.user, "login": "example"},
            "/user/repos": [repo],
            "/repositories/123": repo,
            "/repos/example/tools/commits/main": {
                "sha": self.sha,
                "commit": {"tree": {"sha": "b" * 40}, "committer": {"date": "2026-01-01T00:00:00Z"}},
            },
            "/repos/example/tools/git/trees/" + "b" * 40: {
                "truncated": self.truncated,
                "tree": [dict(type="blob", path=p, size=50, sha=str(i) * 40) for i, p in enumerate(files)],
            },
            "/repos/example/tools/git/blobs/" + "0" * 40: {
                "encoding": "base64",
                "content": base64.b64encode(b"fastapi==0.1\nPRIVATE_VALUE").decode(),
            },
            "/repos/example/tools/languages": {"Python": 200},
            "/repos/example/tools/commits": [{"author": {"id": 12}}, {"author": {"id": 99}}, {"author": None}],
        }
        if path == "/user/repos":
            self.assertEqual(req.url.params["page"], "2")
        return httpx.Response(200, json=responses[path])

    async def action(self, name, **params):
        return await gh.operate(InventoryAction(action=name, owner=12, **params), self.client)

    async def test_selection_and_incremental(self):
        self.assertFalse((await self.action("status"))["login"])
        await self.action("connect")
        self.assertEqual((await self.action("discover", page=2))["items"][0]["id"], 123)
        self.assertEqual((await self.action("sync"))["items"], [])
        with self.assertRaises(HTTPException):
            await self.action("select", key=123, policy="public")
        await self.action("select", key=123, policy="local")
        result = await self.action("sync")
        (item,) = result["items"]
        snapshot = item["snapshot"]
        self.assertEqual((snapshot["tests"], snapshot["benchmarks"], snapshot["own"]), (1, 1, 1))
        self.assertIn("API", snapshot["architecture"])
        self.assertIn("fastapi", snapshot["technologies"])
        self.assertNotIn("PRIVATE_VALUE", json.dumps(result))
        self.assertNotIn("test-only", json.dumps(result))
        self.calls.clear()
        self.assertEqual((await self.action("sync"))["totals"]["cached"], 1)
        self.assertEqual(len(self.calls), 2)
        self.sha = "c" * 40
        self.truncated = True
        result = await self.action("sync")
        self.assertEqual(result["totals"]["failed"], 1)
        self.assertEqual(result["items"][0]["snapshot"], snapshot)
        self.truncated = False
        self.assertEqual(len((await self.action("sync"))["items"][0]["history"]), 2)
        self.assertEqual((await self.action("select", key=123, policy="excluded"))["items"], [])
        with closing(gh.store()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM changes").fetchone()[0], 0)

    async def test_visibility_and_isolation(self):
        self.private = False
        await self.action("connect")
        await self.action("select", key=123, policy="public")
        self.private = True
        self.assertEqual((await self.action("sync"))["items"][0]["policy"], "local")
        await self.action("disconnect")
        self.assertIsNone(gh.token())
        self.user = 97
        self.assertEqual((await self.action("connect"))["items"], [])
        with self.assertRaises(HTTPException):
            await self.action("sync", key=123)

    async def test_device_flow(self):
        result = await self.action("device")
        self.assertNotIn("hidden", str(result))
        self.assertEqual((await self.action("poll"))["interval"], 5)
        gh.pending["next"] = 0
        self.oauth = {"error": "slow_down"}
        self.assertEqual((await self.action("poll"))["interval"], 10)
        self.oauth = {"access_token": "device-secret", "expires_in": 60}
        gh.pending["next"] = 0
        status = await self.action("poll")
        self.assertEqual(status["login"], "example")
        self.assertNotIn("device-secret", str(status))
        gh.session["expires"] = 0
        self.assertIsNone(gh.token())

    async def test_no_redirect_or_credentials_after_denial(self):
        self.error = 302
        with self.assertRaises(HTTPException):
            await self.action("connect")
        self.assertEqual(self.calls, ["/user"])
        self.error = None
        await self.action("connect")
        self.error = 401
        with self.assertRaises(HTTPException):
            await self.action("discover")
        self.assertIsNone(gh.status()["login"])
