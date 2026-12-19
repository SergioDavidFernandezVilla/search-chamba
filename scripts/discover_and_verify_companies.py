"""Run with python -m scripts.discover_and_verify_companies [--reuse | --feeds]."""

import asyncio
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import yaml

from backend.ats import Board, Poller
from backend.pipeline.geo_prefilter import incompatible, target
from backend.pipeline.ghost_filter import blocked, rules

hosts = dict(
    zip(
        "jobs.ashbyhq.com job-boards.greenhouse.io boards.greenhouse.io jobs.lever.co apply.workable.com jobs.smartrecruiters.com".split(),
        "ashby greenhouse greenhouse lever workable smartrecruiters".split(),
    )
)
cache = Path("artifacts/boardsB")
cache.mkdir(parents=True, exist_ok=True)


def feed_candidates(rows, policy):
    from backend.pipeline.ghost_filter import norm

    allowed = {norm(line) for line in Path("config/feed_products.txt").read_text(encoding="utf8").splitlines()}
    seen = set()
    for _, name, job in rows:
        if norm(name) not in allowed or blocked(dict(job.model_dump(), company=name), policy):
            continue
        for link in re.findall(r"https://[a-zA-Z0-9.-]+/[a-zA-Z0-9_.-]+(?=[/?#\s]|$)", job.url + " " + job.description):
            url = urlsplit(link)
            ats = hosts.get(url.hostname)
            token = url.path[1:]
            if ats not in ("greenhouse", "ashby", "lever") or not re.fullmatch(r"[\w-][\w.-]*", token):
                continue
            key = (ats, token.lower())
            if key not in seen:
                seen.add(key)
                yield Board(name=name, ats=ats, board_token=token, active=True)


async def main():
    boards = {}
    policy = rules()
    for row in yaml.safe_load(Path("config/companies.yaml").read_text(encoding="utf8")):
        b = Board(**row)
        boards[b.board_token.lower()] = b
    for path in sorted(Path("config").glob("candidates*.txt")):
        for line in path.read_text().splitlines():
            url = urlsplit(line)
            token = url.path.split("/")[1]
            boards.setdefault(token.lower(), Board(ats=hosts[url.hostname], board_token=token, name=token, active=True))
    groups = yaml.safe_load(Path("config/segments.yaml").read_text())
    labels = {str(t).lower(): group for group, ts in groups.items() for t in ts}
    boards = {k: b for k, b in boards.items() if k in labels}
    async with httpx.AsyncClient(timeout=35) as client:
        p = Poller(client)
        if "--feeds" in sys.argv:
            from backend.ats.feeds import gather

            # Report only. A link in a description is not proof of board ownership.
            known = {(b.ats, b.board_token.lower()) for b in boards.values()}
            for b in feed_candidates(await gather(p), policy):
                if (b.ats, b.board_token.lower()) in known or blocked(b.model_dump(), policy):
                    continue
                try:
                    jobs = await p.fetch(b)
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    print("ERROR", b.ats, b.board_token, type(exc).__name__)
                    continue
                matches = [
                    j
                    for j in jobs
                    if target(j.title)
                    and re.search(r"(?<!new )\b(m[eé]xico|mx|latam|latin america|americas|worldwide|anywhere)\b", j.location, re.I)
                    and not incompatible(j.location, j.description)
                    and not blocked(dict(j.model_dump(), company=b.name), policy)
                ]
                if matches:
                    print("CANDIDATE", b.name, b.ats, b.board_token, len(matches), matches[0].url)
            return

        async def check(b):
            if not b.active:
                return b
            if blocked(b.model_dump(), policy):
                return
            file = cache / (b.ats + "-" + b.board_token + ".json")
            try:
                if "--reuse" in sys.argv and file.exists():
                    data = json.loads(file.read_text(encoding="utf8"))
                else:
                    data = [j.model_dump(mode="json") for j in await p.fetch(b)]
                    file.write_text(json.dumps(data), encoding="utf8")
                if any(target(j["title"]) and not blocked(dict(j, company=b.name), policy) for j in data):
                    print("OK", b.board_token, len(data), flush=True)
                    b.category = labels[b.board_token.lower()]
                    b.reputation_tier = {"remote_first_product": "priority_b", "consultancy": "priority_c"}.get(b.category, "priority_a")
                    return b
                print("EMPTY", b.board_token, flush=True)
            except Exception as e:
                print("ERROR", b.board_token, str(e)[:110], flush=True)

        verified = [b for b in await asyncio.gather(*(check(b) for b in boards.values())) if b]
    products = [b for b in verified if b.category != "consultancy"]
    consultants = [b for b in verified if b.category == "consultancy"]
    verified = products + consultants[: len(products) // 4]
    if not verified or len(verified) < len(yaml.safe_load(Path("config/companies.yaml").read_text(encoding="utf8"))) * 0.8:
        raise RuntimeError("Verification incomplete; previous configuration preserved")
    output = Path("config/companies.yaml")
    output.with_suffix(".tmp").write_text(
        yaml.safe_dump([b.model_dump() for b in verified], sort_keys=False, allow_unicode=True), encoding="utf8"
    )
    output.with_suffix(".tmp").replace(output)
    Path("artifacts/verified.json").write_text(json.dumps([b.model_dump() for b in verified]))


if __name__ == "__main__":
    asyncio.run(main())
