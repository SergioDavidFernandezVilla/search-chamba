import unittest

import httpx

from backend.ats import Board, Poller
from backend.ats.feeds import CATEGORIES, read
from backend.pipeline.geo_prefilter import incompatible, target


class Geography(unittest.TestCase):
    def test_strict(self):
        for v in (
            "US Only",
            "United States Only",
            "must be located in the US",
            "must reside in Texas",
            "US Work Authorization required",
            "No sponsorship / US Citizen",
            "EU Only",
            "UK Only",
            "Canada Only",
            "EMEA Only",
            "APAC Only",
            "On-site in London",
            "Berlin (Hybrid)",
        ):
            self.assertTrue(incompatible(v), v)

    def test_ambiguous(self):
        for v in (
            "Remote",
            "Americas",
            "LATAM",
            "Mexico",
            "Global",
            "Worldwide",
            "Work from anywhere",
            "Remote (US/LATAM)",
            "Hybrid Mexico",
            "On-site",
            "Remote US",
            "not US only",
            "Must reside in the US or Mexico",
            "US Citizen",
            "No security clearance required",
            "401k (US only)",
            "The base salary range applies to residents of the United States only.",
            "[US Only] Acme provides equal employment opportunities.",
        ):
            self.assertFalse(incompatible(v), v)

    def test_training_contract(self):
        from backend.pipeline.ghost_filter import reject

        job = dict(title="Senior Software Engineer - AI Data (MX)", description="Judge the AI's work.")
        self.assertEqual(reject(job), "ai_training_gig")

    def test_roles(self):
        for t in (
            "Software Engineer II",
            "Intermediate Developer",
            "AI Infrastructure Engineer",
            "GPU Software Engineer",
            "C++ Systems Engineer",
            "Founding Engineer",
            "Staff Engineer",
        ):
            self.assertTrue(target(t))
        for t in ("Intern Engineer", "VP Engineering", "Principal Software Engineer", "Director of Engineering"):
            self.assertFalse(target(t))


class Sources(unittest.IsolatedAsyncioTestCase):
    async def fetch(self, name, *responses):
        values = iter(responses * len(CATEGORIES) if name == "getonbrd" else responses)

        def handler(req):
            v = next(values)
            return httpx.Response(200, **({"content": v} if isinstance(v, bytes) else {"json": v}))

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            p = Poller(c)
            p.interval = 0
            if name in ("smartrecruiters", "workable"):
                jobs = await p.fetch(Board(ats=name, name="Acme", board_token="acme", active=True))
            else:
                jobs = [j async for company, j in read(p, name) if company == "Acme"]
            self.assertEqual(jobs[0].title, "Engineer")
            self.assertIsNotNone(jobs[0].published_at.tzinfo)

    def test_merge_workable(self):
        from backend.ats import Job
        from backend.ats.sources import merge_locations

        j = Job(external_id="1", title="Engineer", location="Mexico", url="https://example.org", description="", published_at=None)
        merged = merge_locations([j, j.model_copy(update={"location": "Canada"}), j])
        self.assertEqual([r.location for r in merged], ["Canada; Mexico"])

    async def test_workable(self):
        await self.fetch(
            "workable", dict(jobs=[dict(shortcode="1", title="Engineer", url="https://example.org", published_on="2026-12-10")])
        )

    async def test_smart(self):
        await self.fetch(
            "smartrecruiters",
            dict(totalFound=1, content=[dict(id="1", name="Engineer", location=dict(country="mx"), releasedDate="2026-12-10T00:00:00Z")]),
            dict(postingUrl="https://example.org", jobAd=dict(sections={})),
        )

    async def test_getonbrd(self):
        await self.fetch(
            "getonbrd",
            dict(
                meta=dict(total_pages=1),
                data=[
                    dict(
                        id="a",
                        links=dict(public_url="https://example.org"),
                        attributes=dict(title="Engineer", published_at=1700000000, company=dict(data=dict(attributes=dict(name="Acme")))),
                    )
                ],
            ),
        )

    async def test_himalayas(self):
        await self.fetch(
            "himalayas",
            dict(
                offset=0,
                totalCount=1,
                jobs=[
                    dict(
                        companyName="Acme",
                        title="Engineer",
                        guid="1",
                        locationRestrictions=["Mexico"],
                        description="Python",
                        applicationLink="https://example.org",
                        pubDate=1700000000,
                    )
                ],
            ),
        )

    async def test_wwr(self):
        xml = b"<rss><item><title>Acme: Engineer</title><guid>1</guid><link>https://example.org</link><pubDate>Thu, 19 Nov 2026 16:12:15 +0000</pubDate></item></rss>"
        await self.fetch("wwr", xml, b"<rss/>", b"<rss/>")

    async def test_remote_regions(self):
        from unittest.mock import AsyncMock, patch

        from backend.ats.sources import direct

        p = AsyncMock()
        rows = [
            dict(id=str(i), name="Developer", location=dict(country="us", city=city, remote=True), releasedDate="2026-12-10T00:00:00Z")
            for i, city in enumerate(["Americas", "Global", "Austin"])
        ]
        detail = dict(postingUrl="https://example.org", jobAd=dict(sections={}))
        p.get.side_effect = [dict(totalFound=3, content=rows), detail, detail]
        with patch("backend.ats.sources.country", return_value="MX"):
            jobs = await direct(p, Board(ats="smartrecruiters", name="A", board_token="a", active=True))
        self.assertNotIn("country", p.get.await_args_list[0].kwargs)
        self.assertEqual([j.external_id for j in jobs], ["0", "1"])

    def test_candidates_and_duplicates(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from backend.ats import Job, canonical_url
        from backend.ingest import ingest
        from backend.poll import database
        from scripts.discover_and_verify_companies import feed_candidates

        url = "https://jobs.lever.co/product/123?id=5"
        job = Job(
            external_id="1",
            title="Developer",
            location="Mexico",
            published_at=None,
            description="https://jobs.ashbyhq.com/team/1 https://boards.greenhouse.io/acme/jobs/2",
            url=url + "&UTM_source=a",
        )
        self.assertEqual(canonical_url(job.url), url)
        rows = [
            ("himalayas", "Dropbox", job),
            ("wwr", "Dropbox", job.model_copy(update=dict(external_id="2", title="Software Engineer", url=url))),
        ]
        self.assertEqual({b.board_token for b in feed_candidates(rows, {})}, {"team", "acme", "product"})
        with TemporaryDirectory() as temp:
            db = database(Path(temp) / "jobs.db")
            try:
                self.assertEqual(ingest(db, rows)["inserted"], 1)
                self.assertEqual(ingest(db, rows[1:])["inserted"], 0)
                other = job.model_copy(update=dict(external_id="3", location="Chile", url="https://example.org/3"))
                self.assertEqual(ingest(db, [("himalayas", "Dropbox", other)])["inserted"], 1)
            finally:
                db.close()
