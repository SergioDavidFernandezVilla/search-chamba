import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from backend.ats import Board, Job
from backend.ats.feeds import read
from backend.ats.regional import remotive
from backend.ats.sources import direct
from scripts.source_quality import compare


class Quality(unittest.IsolatedAsyncioTestCase):
    def test_credit(self):
        now = datetime.now(UTC)
        job = Job(
            external_id="1",
            title="Software Engineer",
            location="Mexico",
            url="https://example.org/apply?id=7&utm_source=test",
            description="",
            published_at=now,
        )
        other = job.model_copy(update=dict(url="https://example.org/apply?id=7"))
        result = compare(
            {"recruitee": [("A", "a", job)], "hn": [("Dropbox", "dropbox", other), ("Unknown", "unknown", job)], "pinpoint": []}, now
        )
        self.assertEqual(result["recruitee"]["per100"], 100)
        self.assertEqual(result["hn"]["imported"], 2)
        self.assertEqual(result["hn"]["duplicates"], 1)
        self.assertEqual(result["hn"]["useful"], 0)
        self.assertEqual(result["hn"]["excluded"], {"unverified_company": 1})
        global_job = job.model_copy(update=dict(location="Remote Americas"))
        stats = compare({"remotive": [("Dropbox", "dropbox", global_job)]}, now)["remotive"]
        self.assertEqual(stats["excluded"], {"region": 1})
        self.assertEqual(stats["broader_before_dedup"], 1)
        self.assertEqual(stats["useful"], 0)
        self.assertIsNone(result["pinpoint"]["per100"])

    async def test_comments(self):
        p = AsyncMock()
        comment = dict(
            objectID="2",
            parent_id=1,
            created_at="2026-12-01T00:00:00Z",
            comment_text='Dropbox | Software Engineer | LATAM<p><a href="https:&#x2F;&#x2F;example.org/apply?id=2&amp;x=3">Apply</a>',
        )
        p.get.side_effect = [
            dict(hits=[dict(title="Ask HN: Who is hiring? (December)", objectID="1")]),
            dict(hits=[dict(comment, parent_id=2)], nbPages=5),
            dict(hits=[comment], nbPages=5),
        ]
        rows = [j async for _, j in read(p, "hn")]
        self.assertEqual([j.url for j in rows], ["https://example.org/apply?id=2&x=3"])
        self.assertEqual([c.kwargs["page"] for c in p.get.await_args_list[1:]], [0, 1])

    async def test_remotive_limit(self):
        p = AsyncMock()
        p.get.return_value = dict(
            jobs=[
                dict(
                    company_name="Dropbox",
                    id=i,
                    title="Developer",
                    url="https://remotive.com/jobs/1",
                    publication_date="2026-12-01T12:00:00",
                )
                for i in range(55)
            ]
        )
        with TemporaryDirectory() as d, patch("backend.ats.regional.settings") as cfg:
            cfg.database_path = Path(d) / "jobs.db"
            for _ in range(2):
                self.assertEqual(len([j async for j in remotive(p)]), 50)
            p.get.assert_awaited_once()
            self.assertEqual(p.get.await_args.kwargs["attempts"], 1)

    async def test_boards(self):
        p = AsyncMock()
        url = "https://example.org/apply"
        row = dict(id=1, title="Software Engineer", url=url)
        p.get.side_effect = [
            dict(offers=[dict(row, careers_apply_url=url, published_at="2026-12-01 10:00:00 UTC", locations=[dict(name="LATAM")])]),
            dict(data=[dict(row, location=dict(name="Mexico")), dict(row, id=2, location=dict(name="UK"))]),
            b'<rss xmlns:t="urn:test"><channel><item><title>Software Engineer</title>'
            b"<link>https://example.org/apply</link><t:country>Mexico</t:country></item></channel></rss>",
        ]
        for ats in ("recruitee", "pinpoint", "teamtailor"):
            jobs = await direct(p, Board(name="Acme", ats=ats, board_token="acme", active=True))
            self.assertEqual([j.url for j in jobs], [url])
