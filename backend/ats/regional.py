import html
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree

from backend.pipeline import ghost_filter as ghost
from backend.pipeline.ghost_filter import clean
from backend.settings import settings

from . import Job

REGION = re.compile(r"\b(mx|m\xe9xico|mexico|latam|latin america|am[e\xe9]rica latina)\b", re.I)


def regional(job):
    return bool(REGION.search(job.location + " " + job.title))


def board_candidate(board, job, policy):
    row = dict(job.model_dump(), company=board.name, board_token=board.board_token)
    url = urlsplit(job.url)
    return regional(job) and ghost.target(job.title) and url.scheme == "https" and url.hostname and not ghost.blocked(row, policy)


ALGOLIA = "https://hn.algolia.com/api/v1/search_by_date"
REMOTIVE = "https://remotive.com/api/remote-jobs"


def timestamp(value):
    if value:
        dt = datetime.fromisoformat(value.replace(" UTC", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def fields(row, *keys):
    return " ".join(row.get(k) or "" for k in keys).strip()


async def board_jobs(p, board):
    token = board.board_token
    if board.ats == "recruitee":
        data = await p.get(f"https://{token}.recruitee.com/api/offers/")
        return [
            Job(
                external_id=str(r["id"]),
                title=r["title"],
                url=r.get("careers_apply_url") or r["careers_url"],
                location="; ".join(
                    filter(
                        None,
                        [
                            fields(r, "location", "city", "country"),
                            *(fields(loc, "name", "city", "country") for loc in r.get("locations") or []),
                        ],
                    )
                ),
                description=fields(r, "description", "requirements"),
                published_at=timestamp(r.get("published_at")),
            )
            for r in data["offers"]
            if r.get("status", "published") == "published"
        ]
    if board.ats == "pinpoint":
        data = await p.get(f"https://{token}.pinpointhq.com/postings.json")
        return [
            Job(
                external_id=str(r["id"]),
                title=r["title"],
                url=r["url"],
                location=fields(r, "workplace_type") + " " + fields(r.get("location") or {}, "name", "city", "country"),
                description=fields(r, "description", "key_responsibilities", "skills_knowledge_expertise", "benefits"),
                published_at=timestamp(r.get("published_at")),
            )
            for r in data["data"]
        ]
    xml = await p.get(f"https://{token}.teamtailor.com/jobs.rss", rss=True)
    try:
        items = ElementTree.fromstring(xml).findall(".//item")
    except ElementTree.ParseError as exc:
        raise ValueError("Invalid Teamtailor RSS") from exc
    jobs = []
    for item in items:
        places = [x.text for x in item.iter() if x.tag.split("}")[-1] in ("city", "country") and x.text]
        if item.findtext("remoteStatus") == "fully":
            places.insert(0, "Remote")
        date = item.findtext("pubDate")
        jobs.append(
            Job(
                external_id=item.findtext("guid") or item.findtext("link"),
                title=item.findtext("title"),
                url=item.findtext("link"),
                location=", ".join(dict.fromkeys(places)),
                description=item.findtext("description") or "",
                published_at=parsedate_to_datetime(date) if date else None,
            )
        )
    return jobs


async def hiring(p):
    stories = await p.get(ALGOLIA, tags="story,author_whoishiring", hitsPerPage=10)
    thread = next((s["objectID"] for s in stories["hits"] if s["title"].startswith("Ask HN: Who is hiring?")), None)
    if not thread:
        return
    for page in range(2):
        data = await p.get(ALGOLIA, tags=f"comment,story_{thread}", page=page, hitsPerPage=50)
        for row in data["hits"][:50]:
            body = row.get("comment_text")
            if not body or str(row.get("parent_id")) != thread:
                continue
            header = clean(re.split(r"<(?:p|br)\b", body, maxsplit=1, flags=re.I)[0])
            company, sep, title = header.partition("|")
            if not sep or not company.strip() or not title.strip():
                continue
            links = [html.unescape(x) for x in re.findall(r'href="([^"]+)"', body)]
            url = next(
                (x for x in links if x.startswith("https://") and re.search(r"jobs?|careers?|apply|greenhouse|lever\.co|ashbyhq", x, re.I)),
                None,
            )
            if not url or not urlsplit(url).hostname:
                continue
            yield (
                company.strip(),
                Job(
                    external_id=row["objectID"],
                    title=title.strip(),
                    location=title.strip(),
                    description=clean(body),
                    url=url,
                    published_at=row["created_at"],
                ),
            )
        if not data["hits"] or page + 1 >= data["nbPages"]:
            break


async def remotive_data(p):
    # Reserve before I/O so parallel polls and failed requests share the limit.
    path = settings.database_path.with_name("remotive-cache.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS cache(id INTEGER PRIMARY KEY, ts REAL, payload TEXT)")
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = db.execute("SELECT ts,payload FROM cache WHERE id=1").fetchone()
            if row and now - row[0] < 43200:
                if not row[1]:
                    raise ValueError("Remotive cooldown")
                return json.loads(row[1])
            db.execute("INSERT OR REPLACE INTO cache VALUES(1,?,NULL)", (now,))
        data = await p.get(REMOTIVE, category="software-dev", limit=50, attempts=1)
        with db:
            db.execute("UPDATE cache SET payload=? WHERE id=1", (json.dumps(data),))
        return data


async def remotive(p):
    data = await remotive_data(p)
    for r in data["jobs"][:50]:
        yield (
            r["company_name"],
            Job(
                external_id=str(r["id"]),
                title=r["title"],
                url=r["url"],
                location=r.get("candidate_required_location") or "Remote",
                description="Fuente: Remotive\n" + (r.get("description") or ""),
                published_at=timestamp(r["publication_date"]),
            ),
        )
