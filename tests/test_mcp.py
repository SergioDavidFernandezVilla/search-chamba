"""Protocol, privacy and provider tests. No outbound HTTP and no live credentials."""

import asyncio
import json
import os
import secrets
import socket
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import uvicorn

try:
    import httpx2
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Instala requirements-mcp.txt para ejecutar MCP") from exc

from backend import history, mcp_tools, migrations
from backend.mcp_server import build_server, http_app
from scripts import mcp_client

CALLS = {
    "search_jobs": {"query": "python", "minimum_score": 70, "limit": 1},
    "get_job_details": {"job_id": 1},
    "get_daily_priorities": {},
    "explain_match": {"job_id": 1},
    "compare_jobs": {"job_ids": [1, 2]},
    "get_skill_gaps": {},
    "get_application_stats": {},
    "get_source_performance": {},
    "find_duplicates": {},
    "get_calibration_report": {"dataset": "validation"},
}


class Protocol(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.file = root / "jobs.db"
        self.enterContext(patch.dict(os.environ, DATABASE_PATH=str(self.file)))
        self.enterContext(patch.object(mcp_tools.settings, "database_path", self.file))
        from backend.dynamic import fingerprint
        from backend.profile import load_profile

        profile_path = Path("config/master_profile.example.yaml").resolve()
        self.enterContext(patch.dict(os.environ, MASTER_PROFILE_PATH=str(profile_path)))
        self.enterContext(patch.object(mcp_tools.settings, "master_profile_path", profile_path))
        current = fingerprint(load_profile())
        db = sqlite3.connect(self.file)
        migrations.migrate(db)
        with db:
            db.execute("INSERT INTO companies VALUES(1,'Example','lever','demo',1,NULL)")
            raw = json.dumps(
                dict(
                    algorithm=history.VERSION,
                    profile_revision=current,
                    core_stack_match=32,
                    summary="SECRET_INTERNAL",
                    requirements=[
                        dict(
                            kind="preferred",
                            name="Docker",
                            status="missing",
                            quote_verified=True,
                            quote="Docker",
                            explanation="SECRET_INTERNAL",
                            evidence_ids=["SECRET_INTERNAL"],
                        )
                    ],
                )
            )
            db.executemany(
                """INSERT INTO jobs(company_id,external_id,title,location,description,url,content_hash,
                first_seen_at,status,match_score,remote_eligible,llm_rationale_json)
                VALUES(1,?,'Python developer','remote a@example.org','SECRET_INTERNAL','https://example.com/private',
                       ?,datetime('now'),'scored',90,'confirmed',?)""",
                [(str(i), str(i), raw) for i in (1, 2)],
            )
            db.execute("INSERT INTO applications(job_id,notes) VALUES(1,'SECRET_INTERNAL')")
            db.execute("INSERT INTO vacancy_checks(job_id,state,checked_at,cause) VALUES(1,'active','now','ok')")
        db.close()

    async def exercise(self, client):
        await client.initialize()
        tools = (await client.list_tools()).tools
        self.assertEqual({t.name for t in tools}, set(CALLS))
        for tool in tools:
            self.assertTrue(tool.annotations.read_only_hint)
            self.assertFalse(tool.annotations.destructive_hint)
            self.assertFalse(tool.annotations.open_world_hint)
        metric_fields = {
            "initial_fit_score",
            "verified_coverage",
            "evidence_adjusted_fit",
            "historical_verified_coverage",
            "historical_evidence_adjusted_fit",
            "needs_reevaluation",
            "document_quality_score",
            "priority",
        }

        def serialized_metrics(result):
            self.assertFalse(result.is_error)
            payload = result.structured_content
            self.assertEqual(json.loads(result.content[0].text), payload)
            for item in payload.get("items", [payload]):
                self.assertTrue(metric_fields <= item.keys(), item)
            return payload

        results = {}
        for name, params in CALLS.items():
            result = await client.call_tool(name, params)
            self.assertFalse(result.is_error, (name, result.content))
            for value in ("SECRET_INTERNAL", "a@example.org", "/private", str(self.file)):
                self.assertNotIn(value, result.model_dump_json())
            if name in ("search_jobs", "get_job_details", "get_daily_priorities", "explain_match", "compare_jobs"):
                results[name] = serialized_metrics(result)
            else:
                results[name] = result.structured_content
        self.assertEqual(results["search_jobs"]["next_offset"], 1)
        self.assertEqual(results["get_job_details"]["score"], 90)
        self.assertEqual(results["get_job_details"]["initial_fit_score"], 90)
        self.assertEqual(results["get_job_details"]["verified_coverage"], 0)
        self.assertEqual(results["get_job_details"]["evidence_adjusted_fit"], 0)
        self.assertIsNone(results["get_job_details"]["historical_verified_coverage"])
        self.assertFalse(results["get_job_details"]["needs_reevaluation"])
        self.assertEqual(results["get_daily_priorities"]["items"][0]["id"], 1)
        self.assertEqual(results["explain_match"]["components"]["core_stack_match"], 32)
        self.assertEqual(len(results["compare_jobs"]["items"]), 2)
        self.assertEqual(results["get_skill_gaps"]["items"][0]["skill"], "docker")
        self.assertEqual(results["get_application_stats"]["overall"]["total"], 0)
        self.assertEqual(results["get_source_performance"]["sources"][0]["total"], 2)
        self.assertEqual(results["find_duplicates"]["total"], 1)
        self.assertFalse(results["get_calibration_report"]["available"])
        for name, args in [
            ("search_jobs", {"limit": 21}),
            ("get_job_details", {"job_id": 999}),
            ("compare_jobs", {"job_ids": [1, 1]}),
            ("get_calibration_report", {"dataset": "other"}),
            ("save_answer", {}),
        ]:
            self.assertTrue((await client.call_tool(name, args)).is_error)
        missing = await client.call_tool("get_job_details", {"job_id": 999})
        self.assertIn("no está disponible", missing.content[0].text)
        # Change the actual SQLite evaluation, then cross the same protocol boundary again.
        db = sqlite3.connect(self.file)
        with db:
            raw = json.loads(db.execute("SELECT llm_rationale_json FROM jobs WHERE id=1").fetchone()[0])
            raw["profile_revision"] = "obsolete"
            raw["cv_report"] = {"ats": {"readability": 85}}
            db.execute("UPDATE jobs SET llm_rationale_json=? WHERE id=1", (json.dumps(raw),))
        db.close()
        for name, args in (
            ("get_job_details", {"job_id": 1}),
            ("explain_match", {"job_id": 1}),
            ("compare_jobs", {"job_ids": [1, 2]}),
        ):
            payload = serialized_metrics(await client.call_tool(name, args))
            stale = payload["items"][0] if name == "compare_jobs" else payload
            self.assertTrue(stale["needs_reevaluation"])
            self.assertIsNone(stale["priority"])
            self.assertIsNone(stale["verified_coverage"])
            self.assertIsNone(stale["evidence_adjusted_fit"])
            self.assertEqual(stale["historical_verified_coverage"], 0)
            self.assertEqual(stale["historical_evidence_adjusted_fit"], 0)
            self.assertEqual(stale["document_quality_score"], 85)

    async def test_stdio(self):
        async with mcp_client.session() as client:
            await self.exercise(client)

    async def test_http(self):
        token = "a" * 48
        server = build_server()
        with self.assertRaises(ValueError):
            http_app(server, "short")
        with self.assertRaises(ValueError):
            http_app(server, token, public_host="https://example.org")
        app = http_app(server, token, public_host="mcp.example.org")
        async with server.session_manager.run(), httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as web:
            url = "http://127.0.0.1:8765/mcp"
            self.assertEqual((await web.post(url)).status_code, 401)
            self.assertEqual((await web.post(url, headers={"Authorization": "Bearer other"})).status_code, 401)
            self.assertEqual((await web.post(url, headers=[("Authorization", "Bearer " + token)] * 2)).status_code, 401)
            web.headers["Authorization"] = "Bearer " + token
            for header in [{"Origin": "https://other.invalid"}, {"Host": "other.invalid"}]:
                self.assertIn((await web.post(url, headers=header, json={})).status_code, (400, 403, 421))
            # A configured public hostname remains valid; arbitrary origins do not.
            request = {
                "jsonrpc": "2.0",
                "method": "initialize",
                "id": 1,
                "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
            }
            response = await web.post(
                url, headers={"Host": "mcp.example.org", "Accept": "application/json, text/event-stream"}, json=request
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["result"]["serverInfo"]["name"], "search_chamba")
            async with streamable_http_client(url, http_client=web) as streams, ClientSession(*streams) as client:
                await self.exercise(client)

    async def test_streamable_http_over_loopback(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            token = secrets.token_urlsafe(32)
            server = uvicorn.Server(uvicorn.Config(http_app(build_server(), token, port=port), log_level="error", access_log=False))
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(15):
                    while not server.started:
                        if task.done():
                            await task
                            self.fail("HTTP server did not start")
                        await asyncio.sleep(0.02)
                    async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + token}, trust_env=False) as web:
                        async with streamable_http_client(f"http://127.0.0.1:{port}/mcp", http_client=web) as streams:
                            async with ClientSession(*streams) as client:
                                await self.exercise(client)
            finally:
                server.should_exit = True
                await task

    def test_stale_payload_and_gaps(self):
        with patch.object(mcp_tools, "current_revision", return_value="new"):
            stale = mcp_tools.get_job_details(1)
            self.assertTrue(stale["needs_reevaluation"])
            self.assertIsNone(stale["verified_coverage"])
            self.assertIsNone(stale["evidence_adjusted_fit"])
            self.assertEqual(stale["historical_verified_coverage"], 0)
            self.assertEqual(mcp_tools.get_skill_gaps()["items"], [])

    def test_read_only(self):
        with mcp_tools.reader() as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("UPDATE jobs SET status='submitted'")
        self.assertEqual(mcp_tools.search_jobs(query="' OR 1=1")["items"], [])
        with patch.object(mcp_tools.settings, "database_path", self.file.with_name("absent.db")):
            with self.assertRaisesRegex(ValueError, "Datos locales"):
                mcp_tools.search_jobs()
            self.assertFalse(mcp_tools.settings.database_path.exists())

    async def test_gemini_sdk(self):
        from google import genai
        from google.genai import types

        requests = []

        def handler(req):
            requests.append(json.loads(req.content))
            part = {"functionCall": {"name": "search_jobs", "args": {"query": "Python"}}} if len(requests) == 1 else {"text": "OK"}
            return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}]})

        async with mcp_client.session() as session, httpx.AsyncClient(transport=httpx.MockTransport(handler)) as web:
            with genai.Client(api_key="dummy", http_options=types.HttpOptions(httpx_async_client=web)) as sdk:
                self.assertEqual(await mcp_client.gemini(sdk, session, "gemini-test", "Test"), "OK")
        self.assertEqual(len(requests), 2)
        self.assertIn("Python developer", json.dumps(requests[1]))
        self.assertNotIn("SECRET_INTERNAL", json.dumps(requests))

    async def test_openai_sdk(self):
        from openai import AsyncOpenAI

        requests = []

        def handler(req):
            requests.append(json.loads(req.content))
            if len(requests) == 1:
                item = dict(type="function_call", call_id="c1", name="get_job_details", arguments='{"job_id":1}')
            else:
                item = dict(
                    type="message",
                    role="assistant",
                    status="completed",
                    id="m1",
                    content=[dict(type="output_text", text="OK", annotations=[])],
                )
            return httpx.Response(200, json=dict(id="resp_test", object="response", output=[item], model="demo", created_at=0))

        async with (
            mcp_client.session() as session,
            AsyncOpenAI(api_key="dummy", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))) as sdk,
        ):
            self.assertEqual(await mcp_client.openai(sdk, session, "test", "Test"), "OK")
        self.assertEqual(len(requests[0]["tools"]), 10)
        self.assertFalse(requests[0]["store"])
        self.assertIn("Python developer", json.dumps(requests[1]))
        self.assertNotIn("SECRET_INTERNAL", json.dumps(requests))
