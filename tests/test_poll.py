import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from backend.ats import Board, Job, Poller
from backend.poll import database, save, seed


class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_remote(self):
        def reply(request):
            self.assertEqual(request.url.params["includeCompensation"], "true")
            base = dict(title="Developer", location="London", applyUrl="https://example.org", descriptionPlain="")
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        dict(base, id="1", isRemote=True, workplaceType="Hybrid"),
                        dict(base, id="2", secondaryLocations=[{"location": "Remote - Mexico"}]),
                        dict(base, id="3", isRemote=True, isListed=False),
                        dict(base, id="4", workplaceType="OnSite"),
                    ]
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            board = Board(name="Test", ats="ashby", board_token="test", active=True)
            jobs = await Poller(client).fetch(board)
            self.assertEqual([j.external_id for j in jobs], ["1", "2"])
            self.assertIn("Mexico", jobs[1].location)

    def test_history(self):
        with TemporaryDirectory() as temp:
            db = database(Path(temp) / "jobs.db")
            try:
                board = seed(db)[0]
                now = datetime.now(UTC)
                job = Job(
                    external_id="1",
                    title="Developer",
                    location="MX",
                    description="Python",
                    url="https://example.org",
                    published_at=now - timedelta(days=22),
                )
                self.assertEqual(save(db, board, [job], now), (0, 0))
                job.published_at = now + timedelta(hours=1)
                later = now + timedelta(days=4)
                self.assertEqual(save(db, board, [job, job], later), (1, 0))
                job.title = "Engineer"
                self.assertEqual(save(db, board, [job], later), (0, 1))
                self.assertEqual(db.execute("SELECT title,first_seen_at FROM jobs").fetchall(), [("Engineer", later.isoformat())])
            finally:
                db.close()
