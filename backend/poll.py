import argparse
import asyncio
import hashlib
import sqlite3
from datetime import UTC, datetime, timedelta

import httpx
import yaml
from pydantic import TypeAdapter

from backend import vacancies
from backend.ats import Board, Poller, canonical_url
from backend.settings import settings


def database(path=None):
    from backend.migrations import migrate

    target = settings.database_path if path is None else path
    target.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(target, timeout=15)
    try:
        migrate(db)
        return db
    except Exception:
        db.close()
        raise


def seed(db):
    from backend.pipeline.ghost_filter import blocked, rules

    policy = rules()
    boards = TypeAdapter(list[Board]).validate_python(yaml.safe_load(settings.companies_config_path.read_text(encoding="utf8")))
    boards = [b for b in boards if not blocked(b.model_dump(), policy)]
    with db:
        from backend.ats.feeds import FEEDS, OPTIONAL

        active = [n for n in FEEDS if OPTIONAL.get(n, True)]
        db.execute("UPDATE companies SET active=0 WHERE ats NOT IN (" + ",".join("?" for _ in active) + ")", active)
        db.executemany(
            """INSERT INTO companies(name,ats,board_token,active)
            VALUES(:name,:ats,:board_token,:active)
            ON CONFLICT(ats,board_token) DO UPDATE SET name=excluded.name,active=excluded.active""",
            [b.model_dump() for b in boards],
        )
    return [b for b in boards if b.active]


def save(db, board, jobs, now, *, complete=False, known_urls=None):
    jobs = list(jobs)
    company, last = db.execute(
        "SELECT id,last_poll_at FROM companies WHERE ats=? AND board_token=?", (board.ats, board.board_token)
    ).fetchone()
    cutoff = now - timedelta(hours=settings.poll_freshness_hours)

    inserted = updated = 0
    with db:
        for job in jobs:
            old = db.execute(
                "SELECT id,content_hash,status FROM jobs WHERE company_id=? AND external_id=?", (company, job.external_id)
            ).fetchone()
            if not old and job.published_at and job.published_at < cutoff:
                continue
            digest = hashlib.sha256(job.model_dump_json().encode()).hexdigest()
            if old and (old[2] == "submitted" or digest == old[1]):
                continue
            values = dict(job.model_dump(mode="json"), digest=digest, company=company, seen=now.isoformat())
            if old:
                db.execute(
                    """UPDATE jobs SET title=:title,location=:location,url=:url,
                    description=:description,published_at=:published_at,content_hash=:digest,
                    status=CASE WHEN status IN ('submitted','skipped') THEN status ELSE 'new' END,
                    match_score=NULL,llm_rationale_json=NULL,remote_eligible=NULL
                    WHERE company_id=:company AND external_id=:external_id AND status<>'submitted'""",
                    values,
                )
                updated += 1
            else:
                if known_urls is not None:
                    key = canonical_url(job.url)
                    if key in known_urls:
                        continue
                    known_urls.add(key)
                db.execute(
                    """INSERT INTO jobs(company_id,external_id,title,location,url,description,
                    published_at,content_hash,first_seen_at) VALUES(:company,:external_id,:title,
                    :location,:url,:description,:published_at,:digest,:seen)""",
                    values,
                )
                inserted += 1
        vacancies.reconcile(db, company, board.ats, {j.external_id for j in jobs}, now, complete=complete)
        db.execute("UPDATE companies SET last_poll_at=? WHERE id=?", (now.isoformat(), company))
    return inserted, updated


async def run(tokens, smoke):
    db = database()
    boards = seed(db)
    successful = set()
    known_urls = {canonical_url(url) for (url,) in db.execute("SELECT url FROM jobs WHERE url IS NOT NULL")}
    async with httpx.AsyncClient(timeout=40) as client:
        poller = Poller(client)

        async def collect(b):
            now = datetime.now(UTC)
            try:
                jobs = await poller.fetch(b)
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                vacancies.failed_board(db, b, now)
                print(b.name, "ERROR", str(exc)[:180], flush=True)
                return
            added, changed = save(db, b, jobs, now, complete=True, known_urls=known_urls)
            if smoke:
                before = db.total_changes
                assert save(db, b, jobs, now, known_urls=known_urls) == (0, 0)
                assert db.total_changes == before + 1  # Only the poll timestamp
            if jobs:
                successful.add(b.ats)
            print(b.ats, b.board_token, len(jobs), "new", added, "updated", changed, flush=True)

        await asyncio.gather(*(collect(b) for b in boards if not tokens or b.board_token in tokens))
        if not tokens and not smoke:
            from backend.ingest import sync

            await sync(db, poller)
            from backend.pipeline.ghost_filter import prepare

            metrics = {}
            prepare(db, metrics=metrics)
            print(metrics)
    if smoke:
        print(
            db.execute("""SELECT ats,count(*) FROM jobs JOIN companies ON companies.id=company_id
                          GROUP BY ats""").fetchall()
        )
        assert successful >= {"greenhouse", "lever", "ashby"}
    db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("tokens", nargs="*")
    args = parser.parse_args()
    asyncio.run(run(args.tokens, args.smoke))
