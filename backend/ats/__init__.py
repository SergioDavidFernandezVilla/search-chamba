import asyncio
from backend.settings import settings
import random
from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal

import httpx
from pydantic import BaseModel, Field, AwareDatetime


class Board(BaseModel):
    name: str
    ats: Literal["greenhouse", "lever", "ashby","workable","smartrecruiters"]
    board_token: str = Field(pattern=r"^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$")
    active: bool
    reputation_tier: Literal["tier1_product","tier2_remote_tech","vetted_consultancy"] | None = None
    category: Literal["ai_startup","devtools_infra","gpu_graphics_sim","remote_first_product","latam_usd_tech","vetted_consultancy"] | None = None


class Job(BaseModel):
    external_id: str
    title: str
    location: str
    description: str
    url: str
    published_at: AwareDatetime | None


class Poller:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.slots = asyncio.Semaphore(settings.ats_concurrency)
        self.locks = defaultdict(asyncio.Lock)
        self.interval = settings.ats_interval

    async def get(self, url, *, rss=False, **params):
        async with self.locks[httpx.URL(url).host]:
            for attempt in range(3):
                await asyncio.sleep(self.interval + random.uniform(.05, .35))
                async with self.slots:
                    response = await self.client.get(url, params=params)
                if response.status_code not in (429, 502, 503, 504) or attempt == 2:
                    response.raise_for_status()
                    if response.status_code != 200:
                        raise ValueError(response.status_code)
                    return response.content if rss else response.json()
                delay = response.headers.get("Retry-After", "")
                if delay.isdigit() and int(delay)>90:
                    response.raise_for_status()
                await asyncio.sleep(int(delay) if delay.isdigit() else 2 ** attempt)

    async def questions(self, board: Board, job_id: int):
        if board.ats != "greenhouse":
            raise ValueError(board.ats)
        return await self.get(
            f"https://boards-api.greenhouse.io/v1/boards/{board.board_token}/jobs/{int(job_id)}",
            questions="true")

    async def fetch(self, board: Board):
        if board.ats in ("workable","smartrecruiters"):
            from .sources import direct
            return await direct(self,board)
        token = board.board_token
        if board.ats == "greenhouse":
            data = await self.get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
                                  content="true")
            return [Job(external_id=str(j["id"]), title=j["title"],
                        location=j["location"]["name"], url=j["absolute_url"],
                        description=j.get("content") or "", published_at=j.get("first_published"))
                    for j in data["jobs"]]
        if board.ats == "lever":
            data = await self.get(f"https://api.lever.co/v0/postings/{token}", mode="json")
            return [Job(external_id=j["id"], title=j["text"],
                        location=j["categories"].get("location") or "", url=j["applyUrl"],
                        description="\n".join([j.get("descriptionPlain") or "",
                            *(s["text"] + "\n" + s["content"] for s in j.get("lists", [])),
                            j.get("additionalPlain") or "", j.get("workplaceType") or ""]),
                        published_at=datetime.fromtimestamp(j["createdAt"]/1000, UTC)
                        if j.get("createdAt") else None) for j in data]
        data = await self.get(f"https://api.ashbyhq.com/posting-api/job-board/{token}",
                              includeCompensation="true")
        return [Job(external_id=j["id"], title=j["title"], location=j["location"],
                    url=j["applyUrl"], description=j["descriptionPlain"],
                    published_at=j.get("publishedAt"))
                for j in data["jobs"] if j.get("workplaceType") == "Remote"
                and j.get("isListed", True)]
