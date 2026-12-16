import unittest
from datetime import UTC, datetime, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path

import httpx

from backend.poll import database, save, seed
from backend.ats import Board, Job, Poller


class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_remote(self):
        def reply(request):
            self.assertEqual(request.url.params["includeCompensation"], "true")
            return httpx.Response(200, json={"jobs": [
                {"isRemote": True, "workplaceType": "Hybrid"},
                {"isRemote": True}
            ]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            board = Board(name="Test", ats="ashby", board_token="test", active=True)
            self.assertEqual(await Poller(client).fetch(board), [])

    def test_history(self):
        with TemporaryDirectory() as temp:
            db = database(Path(temp) / "jobs.db")
            try:
                board = seed(db)[0]
                now = datetime.now(UTC)
                job = Job(external_id="1", title="Developer", location="MX",
                          description="Python", url="https://example.org",
                          published_at=now - timedelta(days=22))
                self.assertEqual(save(db, board, [job], now), (0, 0))
                job.published_at = now + timedelta(hours=1)
                later = now + timedelta(days=4)
                self.assertEqual(save(db, board, [job, job], later), (1, 0))
                job.title = "Engineer"
                self.assertEqual(save(db, board, [job], later), (0, 1))
                self.assertEqual(db.execute("SELECT title,first_seen_at FROM jobs").fetchall(),
                                 [("Engineer", later.isoformat())])
            finally:
                db.close()
