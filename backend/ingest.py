from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit

from backend.ats import canonical_url
from backend.pipeline import ghost_filter as ghost
from backend.pipeline.geo_prefilter import GEO
from backend.poll import save
from backend.settings import ROOT, settings
from backend.vacancies import observe


def ingest(db, rows):
    now = datetime.now(UTC)
    from backend.preferences import country

    code = country()
    policy = ghost.rules()
    counts = Counter()
    allowed = {ghost.norm(s) for s in (ROOT / "config/feed_products.txt").read_text(encoding="utf8").splitlines()}
    grouped = defaultdict(list)
    seen = set()
    urls = {canonical_url(url) for (url,) in db.execute("SELECT url FROM jobs WHERE url IS NOT NULL")}
    for source, name, j in rows:
        counts["collected"] += 1
        token = ghost.norm(name)
        if db.execute("SELECT 1 FROM companies WHERE ats=? AND board_token=? AND active=0", (source, token)).fetchone():
            counts["paused"] += 1
            continue
        url = urlsplit(j.url)
        row = dict(j.model_dump(), company=name, board_token=token)
        if ghost.blocked(row, policy) or token not in allowed or url.scheme != "https" or not url.hostname:
            counts["unverified_or_blocked"] += 1
            continue
        previous = db.execute(
            """SELECT j.url FROM jobs j JOIN companies c ON c.id=j.company_id
            WHERE c.ats=? AND c.board_token=? AND j.external_id=?
            AND j.status NOT IN ('submitted','skipped')""",
            (source, token, j.external_id),
        ).fetchone()
        canonical = canonical_url(j.url)
        if previous and canonical_url(previous[0]) == canonical:
            j = j.model_copy(update={"url": previous[0]})
            grouped[source, token, name].append((row, j))
            counts["existing_or_duplicate"] += 1
            continue
        if j.published_at and j.published_at < now - timedelta(hours=settings.poll_freshness_hours):
            counts["outside"] += 1
            continue
        key = token, ghost.norm(j.title)
        if (
            canonical in urls
            or key in seen
            or db.execute(
                "select 1 from jobs j join companies c on c.id=j.company_id where (lower(c.name)=lower(?) and lower(j.title)=lower(?))",
                (name, j.title),
            ).fetchone()
        ):
            counts["existing_or_duplicate"] += 1
            continue
        urls.add(canonical)
        seen.add(key)
        grouped[source, token, name].append((row, j))
    for (source, token, name), items in grouped.items():
        data = [dict(r, id=i, company_id=token) for i, (r, j) in enumerate(items)]
        reasons, duplicates = ghost.classify(data, now, policy, geo=False)
        candidates = [job for _, job in items]  # prepare() persists the reasons after ingestion.
        for i, (r, _j) in enumerate(items):
            if i in reasons or i in duplicates:
                counts["other"] += 1
            elif ghost.reject(r, policy=policy, now=now, country_code=code) == GEO:
                counts[GEO] += 1
        if candidates:
            with db:
                db.execute("INSERT OR IGNORE INTO companies(name,ats,board_token,active) VALUES(?,?,?,1)", (name, source, token))
            n, _ = save(db, SimpleNamespace(ats=source, board_token=token), candidates, now)
            counts["inserted"] += n
    counts["calls_saved"] = counts[GEO]
    return counts


async def sync(db, poller, log=print):
    from backend.ats.feeds import gather

    found = await gather(poller, log)
    log(str(ingest(db, found)))
    now = datetime.now(UTC)
    with db:
        stale = db.execute(
            """SELECT j.url FROM jobs j JOIN companies c ON c.id=j.company_id
            LEFT JOIN vacancy_checks v ON v.job_id=j.id
            WHERE c.ats IN ('getonbrd','himalayas','wwr','hn','remotive') AND c.active
            AND j.status NOT IN ('submitted','skipped') AND
            (v.state IS NULL OR (v.state='active' AND v.checked_at<?))""",
            ((now - timedelta(hours=24)).isoformat(),),
        ).fetchall()
        for row in stale:
            observe(db, row[0], "partial", now)
