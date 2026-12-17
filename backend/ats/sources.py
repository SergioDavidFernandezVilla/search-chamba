from backend.preferences import country
from backend.pipeline.geo_prefilter import target
from . import Job

def merge_locations(jobs):
    groups={}
    for j in jobs:
        first,locations=groups.setdefault(j.external_id,(j,set()))
        locations.add(j.location)
    return [j.model_copy(update={"location":"; ".join(sorted(locations))}) for j,locations in groups.values()]

async def direct(p,b):
    t=b.board_token
    if b.ats=="workable":
        data=await p.get(f"https://apply.workable.com/api/v1/widget/accounts/{t}",details="true")
        return merge_locations([Job(external_id=j["shortcode"],title=j["title"],url=j["url"],
            description=j.get("description") or "",
            location=("Remote " if j.get("telecommuting") else "")+
            ", ".join(filter(None,[j.get("city"),j.get("country")])),
            published_at=j["published_on"]+"T00:00:00Z") for j in data["jobs"]])
    base=f"https://api.smartrecruiters.com/v1/companies/{t}/postings"
    jobs=[]
    offset=0
    while True:
        data=await p.get(base,country=country().lower(),limit=100,offset=offset)
        for j in data["content"]:
            if not target(j["name"]):
                continue
            d=await p.get(base+"/"+str(int(j["id"])))
            loc=j["location"]
            jobs.append(Job(external_id=str(j["id"]),title=j["name"],
                location=("Remote " if loc.get("remote") else "")+(loc.get("city") or "")+", "+loc["country"],
                url=d["postingUrl"],published_at=j["releasedDate"],
                description=" ".join(x.get("text") or "" for x in d["jobAd"]["sections"].values())))
        offset+=len(data["content"])
        if not data["content"] or offset>=data["totalFound"]:
            return jobs

