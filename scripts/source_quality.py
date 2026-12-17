"""Compare candidate sources without writing to the jobs database."""
import asyncio
import re
from collections import Counter
import json
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
import yaml

from backend.ats import Board, Poller, canonical_url
from backend.ats.regional import hiring, remotive, board_jobs, regional as in_region
from backend.pipeline import ghost_filter as ghost
from backend.settings import ROOT, settings

BOARDS = ("recruitee", "pinpoint", "teamtailor")


def compare(samples, now):
    policy = ghost.rules()
    allowed = {ghost.norm(n) for n in (ROOT/"config/feed_products.txt").read_text(
        encoding="utf8").splitlines() if n.strip()}
    urls, roles = set(), set()
    report = {}
    for source, rows in samples.items():
        n = len(rows)
        excluded = Counter()
        broader = 0
        useful = regional = missing = duplicates = 0
        for company, token, job in rows:
            missing += job.published_at is None
            local = in_region(job)
            regional += local
            if not local:
                excluded["region"] += 1
                # Diagnostic only. Never credit broader locations as regional.
                if source in BOARDS or not re.search(
                        r"\b(americas|global|worldwide|anywhere)\b", job.location, re.I):
                    continue
            row = dict(job.model_dump(), company=company, board_token=token)
            url = urlsplit(job.url)
            if source not in BOARDS and ghost.norm(company) not in allowed:
                reason = "unverified_company"
            elif not job.published_at:
                reason = "undated"
            elif job.published_at < now-timedelta(hours=settings.poll_freshness_hours):
                reason = "stale"
            elif url.scheme != "https" or not url.hostname:
                reason = "invalid_url"
            else:
                reason = ghost.reject(row, policy=policy, now=now, country_code="MX")
            if not local:
                broader += not reason
                continue
            if reason:
                excluded[reason] += 1
                continue
            canonical = canonical_url(job.url)
            role = ghost.norm(company), ghost.norm(job.title)
            if canonical in urls or role in roles:
                duplicates += 1
                continue
            urls.add(canonical)
            roles.add(role)
            useful += 1
        report[source] = dict(imported=n, regional=regional, undated=missing,
                              duplicates=duplicates, useful=useful,
                              excluded=dict(excluded), broader_before_dedup=broader,
                              per100=round(100*useful/n, 2) if n else None)
    return report


async def sample(p):
    boards = [Board(**r) for r in yaml.safe_load(settings.companies_config_path.read_text(
        encoding="utf8")) if r["ats"] in BOARDS]
    samples = {s: [] for s in BOARDS}
    policy = ghost.rules()
    for board in boards:
        rows = samples[board.ats]
        if len(rows) >= 100 or ghost.blocked(board.model_dump(), policy):
            continue
        jobs = await board_jobs(p, board)
        rows.extend((board.name, board.board_token, j) for j in jobs[:min(50, 100-len(rows))])
    for source, reader in (("hn", hiring), ("remotive", remotive)):
        samples[source] = [(name, ghost.norm(name), j) async for name, j in reader(p)]
    now = datetime.now(UTC)
    print(json.dumps(dict(at=now.isoformat(), hours=settings.poll_freshness_hours,
                          sources=compare(samples, now)), indent=2))


async def main():
    async with httpx.AsyncClient(timeout=30) as client:
        await sample(Poller(client))


if __name__ == "__main__":
    asyncio.run(main())
