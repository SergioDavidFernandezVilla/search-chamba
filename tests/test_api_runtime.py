import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from backend import api_dependencies, ingest
from backend import api_runtime as runtime
from backend.api import app
from backend.poll import database
from backend.routers import autofill, system

SYNC = "/sync"
FORM = "/jobs/7/autofill"


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(runtime.state, running=False, browser=None, logs=[], error=None))
        self.enterContext(patch.object(runtime, "tasks", set()))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
                headers={"X-Chamba": "1"},
            )
        )
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.failure = None

        # Keep the real cycle, open_form, launch and cleanup paths. Pause only external work.
        db = self.enterContext(patch.object(system, "connect")).return_value
        db.execute.return_value.fetchall.return_value = []
        self.enterContext(patch.object(system, "seed", return_value=[]))
        self.enterContext(patch.object(system, "load_profile"))
        self.enterContext(patch.object(system, "httpx"))
        self.enterContext(patch.object(system, "Poller"))
        self.enterContext(patch.object(system.ghost, "prepare"))
        self.ingest = self.enterContext(patch.object(ingest, "sync", AsyncMock(side_effect=self.pause)))
        self.enterContext(patch.object(autofill, "detail", return_value={"can_open": True}))
        self.enterContext(patch.object(autofill, "preflight"))
        self.enterContext(patch.object(autofill.final_review, "require"))
        self.run = self.enterContext(patch.object(autofill, "run", AsyncMock(side_effect=self.pause)))
        self.addAsyncCleanup(self.cancel_pending)

    async def pause(self, *args):
        self.started.set()
        await self.release.wait()
        if self.failure:
            raise self.failure

    async def cancel_pending(self):
        pending = list(runtime.tasks)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    async def activity(self):
        response = await self.client.get("/activity")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), runtime.state)
        return response.json()

    async def start(self, path):
        self.started.clear()
        self.release.clear()
        response = await self.client.post(path)
        self.assertEqual(response.status_code, 202)
        await asyncio.wait_for(self.started.wait(), timeout=3)
        state = await self.activity()
        self.assertEqual(response.json(), state)
        self.assertEqual(state["running"], path == SYNC)
        self.assertEqual(state["browser"], 7 if path == FORM else None)
        self.assertIsNone(state["error"])
        self.assertEqual(len(runtime.tasks), 1)

    async def finish(self):
        self.release.set()
        await asyncio.wait_for(asyncio.gather(*runtime.tasks), timeout=3)
        self.assertFalse(runtime.tasks)
        state = await self.activity()
        self.assertFalse(state["running"])
        self.assertIsNone(state["browser"])
        return state

    async def assert_busy(self):
        before = await self.activity()
        active = runtime.tasks.copy()
        for path in (SYNC, FORM, "/jobs/8/autofill"):
            with self.subTest(path=path):
                response = await self.client.post(path)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(await self.activity(), before)
                self.assertEqual(runtime.tasks, active)

    async def test_sync_excludes_browser_and_second_sync(self):
        await self.start(SYNC)
        await self.assert_busy()
        self.ingest.assert_awaited_once()
        self.run.assert_not_called()
        self.assertIsNone((await self.finish())["error"])
        await self.start(FORM)
        self.assertIsNone((await self.finish())["error"])

    async def test_browser_excludes_sync_and_second_browser(self):
        await self.start(FORM)
        await self.assert_busy()
        self.run.assert_awaited_once_with(7, False, None)
        self.ingest.assert_not_called()
        self.assertIsNone((await self.finish())["error"])
        await self.start(SYNC)
        self.assertIsNone((await self.finish())["error"])

    async def test_simultaneous_requests_admit_only_one(self):
        responses = await asyncio.gather(self.client.post(SYNC), self.client.post(FORM))
        codes = [r.status_code for r in responses]
        self.assertCountEqual(codes, [202, 409])
        await asyncio.wait_for(self.started.wait(), timeout=3)
        self.assertEqual(len(runtime.tasks), 1)
        self.assertEqual(self.ingest.await_count + self.run.await_count, 1)
        self.assertEqual(await self.activity(), responses[codes.index(202)].json())
        self.assertIsNone((await self.finish())["error"])

    async def test_failures_release_state_and_allow_retry(self):
        for path, retry, message in (
            (SYNC, FORM, "No se completó el ciclo (RuntimeError)"),
            (FORM, SYNC, "No se pudo abrir la vacante 7 (RuntimeError)"),
        ):
            with self.subTest(path=path):
                self.failure = RuntimeError("internal details")
                await self.start(path)
                state = await self.finish()
                self.assertEqual(state["error"], message)
                self.assertTrue(state["logs"][-1].endswith(message))
                self.failure = None
                await self.start(retry)
                self.assertIsNone((await self.finish())["error"])

    async def test_cancellation_releases_state_and_task_references(self):
        for path in (SYNC, FORM):
            with self.subTest(path=path):
                await self.start(path)
                (task,) = runtime.tasks
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertFalse(runtime.tasks)
                state = await self.activity()
                self.assertFalse(state["running"])
                self.assertIsNone(state["browser"])

    async def test_log_limit_and_sync_reset(self):
        for i in range(205):
            runtime.log(f"event-{i}")
        logs = (await self.activity())["logs"]
        self.assertEqual([line[10:] for line in logs], [f"event-{i}" for i in range(5, 205)])
        await self.start(SYNC)
        logs = (await self.activity())["logs"]
        self.assertEqual(len(logs), 1)
        self.assertTrue(logs[0].endswith("Consultando portales activos"))
        await self.finish()

    async def test_persistent_runs(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "runs.db"
        self.enterContext(patch.object(api_dependencies, "database", lambda: database(path)))
        async with runtime.lifespan(app):
            await self.start(SYNC)
            await self.finish()
            await self.start(FORM)
            await self.cancel_pending()
            with runtime.journal:
                runtime.journal.execute("INSERT INTO task_runs(kind) VALUES ('sync')")
        async with runtime.lifespan(app):
            with patch.object(system, "connect", api_dependencies.connect):
                rows = (await self.client.get("/runs")).json()
            self.assertEqual([row["status"] for row in rows], ["interrupted", "interrupted", "completed"])
            self.assertTrue(rows[2]["logs"][-1].endswith("procesadas con IA"))
            self.assertEqual(rows[1]["job_id"], 7)
