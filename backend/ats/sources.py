import re

from backend.pipeline.geo_prefilter import target
from backend.preferences import country

from . import Job


def merge_locations(jobs):
    groups = {}
    for j in jobs:
        first, locations = groups.setdefault(j.external_id, (j, set()))
        locations.add(j.location)
    return [j.model_copy(update={"location": "; ".join(sorted(locations))}) for j, locations in groups.values()]


async def direct(p, b):
    t = b.board_token
    if b.ats in ("recruitee", "pinpoint", "teamtailor"):
        from backend.pipeline.ghost_filter import rules

        from .regional import board_candidate, board_jobs

        policy = rules()
        return [j for j in merge_locations(await board_jobs(p, b)) if board_candidate(b, j, policy)]
    if b.ats == "workable":
        data = await p.get(f"https://apply.workable.com/api/v1/widget/accounts/{t}", details="true")
        return merge_locations(
            [
                Job(
                    external_id=j["shortcode"],
                    title=j["title"],
                    url=j["url"],
                    description=j.get("description") or "",
                    location=("Remote " if j.get("telecommuting") else "") + ", ".join(filter(None, [j.get("city"), j.get("country")])),
                    published_at=j["published_on"] + "T00:00:00Z",
                )
                for j in data["jobs"]
            ]
        )
    base = f"https://api.smartrecruiters.com/v1/companies/{t}/postings"
    jobs = []
    code = country().lower()
    offset = 0
    while True:
        data = await p.get(base, limit=100, offset=offset)
        for j in data["content"]:
            if not target(j["name"]):
                continue
            loc = j.get("location") or {}
            region = ", ".join(filter(None, [loc.get(k) for k in ("city", "region", "country")]))
            label = region + " " + j["name"]
            remote = loc.get("remote") or re.search(r"\bremote\b", label, re.I)
            if (loc.get("country") or "").lower() != code and not (
                remote and re.search(r"\b(americas|global|worldwide|anywhere|latam|latin america|m[eé]xico)\b", label, re.I)
            ):
                continue
            d = await p.get(base + "/" + str(int(j["id"])))
            jobs.append(
                Job(
                    external_id=str(j["id"]),
                    title=j["name"],
                    location=("Remote " if remote else "") + region,
                    url=d["postingUrl"],
                    published_at=j["releasedDate"],
                    description=" ".join(x.get("text") or "" for x in d["jobAd"]["sections"].values()),
                )
            )
        offset += len(data["content"])
        if not data["content"] or offset >= data["totalFound"]:
            return jobs
