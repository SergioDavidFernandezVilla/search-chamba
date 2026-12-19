import asyncio
import random
import re
from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import unquote_plus, urlsplit
from xml.etree import ElementTree

import httpx
from pydantic import AwareDatetime, BaseModel, Field, field_validator

from backend.settings import settings

MAX_RSS_BYTES = 10 * 1024 * 1024


def parse_rss(xml):
    if len(xml) > MAX_RSS_BYTES:
        raise ValueError("Feed RSS demasiado grande")
    return ElementTree.fromstring(xml)


def canonical_url(url):
    """Keep application identifiers and signed query values intact."""
    parts = urlsplit(url)
    query = "&".join(pair for pair in parts.query.split("&") if not unquote_plus(pair.partition("=")[0]).lower().startswith("utm_"))
    return parts._replace(query=query, netloc=parts.netloc.lower()).geturl()


def normalize_category(value):
    return "consultancy" if value == "vetted_consultancy" else value


class Board(BaseModel):
    name: str
    ats: Literal["greenhouse", "lever", "ashby", "workable", "smartrecruiters", "recruitee", "pinpoint", "teamtailor"]
    board_token: str = Field(pattern=r"^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$")
    active: bool
    reputation_tier: Literal["priority_a", "priority_b", "priority_c"] | None = None
    category: (
        Literal["ai_startup", "devtools_infra", "gpu_graphics_sim", "remote_first_product", "latam_usd_tech", "consultancy"] | None
    ) = None

    # Accept existing local and Docker configurations on upgrade.
    @field_validator("reputation_tier", "category", mode="before")
    @classmethod
    def normalize_legacy_labels(cls, value, info):
        if not isinstance(value, str):
            return value
        if info.field_name == "category":
            return normalize_category(value)
        return {"tier1_product": "priority_a", "tier2_remote_tech": "priority_b", "vetted_consultancy": "priority_c"}.get(value, value)


class Job(BaseModel):
    external_id: str
    title: str
    location: str
    description: str
    url: str
    published_at: AwareDatetime | None


def ashby_locations(job):
    locations = [job.get("location") or ""]
    remote = job.get("isRemote") or job.get("workplaceType") == "Remote"
    for entry in job.get("secondaryLocations") or []:
        if isinstance(entry, str):
            locations.append(entry)
        else:
            locations.append(entry.get("location") or entry.get("name") or "")
            remote = remote or entry.get("isRemote") or entry.get("workplaceType") == "Remote"
    label = "; ".join(dict.fromkeys(filter(None, locations)))
    if re.search(r"\bremote\b", label, re.I):
        return label
    if remote:
        return "Remote " + label


class Poller:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.slots = asyncio.Semaphore(settings.ats_concurrency)
        self.locks: defaultdict[str | None, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.interval = settings.ats_interval

    async def get(self, url, *, rss=False, attempts=3, **params):
        async with self.locks[httpx.URL(url).host]:
            for attempt in range(attempts):
                await asyncio.sleep(self.interval + random.uniform(0.05, 0.35))
                async with self.slots:
                    response = await self.client.get(url, params=params)
                if response.status_code not in (429, 502, 503, 504) or attempt == attempts - 1:
                    response.raise_for_status()
                    if response.status_code != 200:
                        raise ValueError(response.status_code)
                    return response.content if rss else response.json()
                delay = response.headers.get("Retry-After", "")
                if delay.isdigit() and int(delay) > 90:
                    response.raise_for_status()
                await asyncio.sleep(int(delay) if delay.isdigit() else 2**attempt)

    async def questions(self, board: Board, job_id: int):
        if board.ats != "greenhouse":
            raise ValueError(board.ats)
        return await self.get(f"https://boards-api.greenhouse.io/v1/boards/{board.board_token}/jobs/{int(job_id)}", questions="true")

    async def fetch(self, board: Board):
        if board.ats in ("workable", "smartrecruiters", "recruitee", "pinpoint", "teamtailor"):
            from .sources import direct

            return await direct(self, board)
        token = board.board_token
        if board.ats == "greenhouse":
            data = await self.get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", content="true")
            return [
                Job(
                    external_id=str(j["id"]),
                    title=j["title"],
                    location=j["location"]["name"],
                    url=j["absolute_url"],
                    description=j.get("content") or "",
                    published_at=j.get("first_published"),
                )
                for j in data["jobs"]
            ]
        if board.ats == "lever":
            data = await self.get(f"https://api.lever.co/v0/postings/{token}", mode="json")
            return [
                Job(
                    external_id=j["id"],
                    title=j["text"],
                    location=j["categories"].get("location") or "",
                    url=j["applyUrl"],
                    description="\n".join(
                        [
                            j.get("descriptionPlain") or "",
                            *(s["text"] + "\n" + s["content"] for s in j.get("lists", [])),
                            j.get("additionalPlain") or "",
                            j.get("workplaceType") or "",
                        ]
                    ),
                    published_at=datetime.fromtimestamp(j["createdAt"] / 1000, UTC) if j.get("createdAt") else None,
                )
                for j in data
            ]
        data = await self.get(f"https://api.ashbyhq.com/posting-api/job-board/{token}", includeCompensation="true")
        return [
            Job(
                external_id=j["id"],
                title=j["title"],
                location=location,
                url=j["applyUrl"],
                description=j["descriptionPlain"],
                published_at=j.get("publishedAt"),
            )
            for j in data["jobs"]
            if j.get("isListed", True) and (location := ashby_locations(j))
        ]
