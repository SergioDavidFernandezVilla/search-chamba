from backend.preferences import country
import asyncio
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from datetime import UTC,datetime,timedelta
from backend.settings import settings
from . import Job

FEEDS=("getonbrd","himalayas","wwr")

async def read(p,name):
    cutoff=datetime.now(UTC)-timedelta(hours=settings.poll_freshness_hours)
    if name=="wwr":
        for route in ("categories/remote-programming-jobs","categories/remote-devops-sysadmin-jobs","remote-jobs"):
            xml=await p.get(f"https://weworkremotely.com/{route}.rss",rss=True)
            for item in ElementTree.fromstring(xml).findall(".//item"):
                company,sep,title=item.findtext("title","").partition(":")
                if sep:
                    yield company.strip(),Job(title=title.strip(),external_id=item.findtext("guid"),
                        location=item.findtext("region") or "Remote",url=item.findtext("link"),
                        description=item.findtext("description") or "",
                        published_at=parsedate_to_datetime(item.findtext("pubDate")))
        return
    for page in range(1,51):
        if name=="getonbrd":
            d=await p.get("https://www.getonbrd.com/api/v0/categories/programming/jobs",
                          page=page,per_page=20,expand='["company"]')
            for row in d["data"]:
                a=row["attributes"]
                yield a["company"]["data"]["attributes"]["name"],Job(
                    external_id=row["id"],title=a["title"],url=row["links"]["public_url"],
                    description=" ".join(a.get(k) or "" for k in ("projects","functions","description","desirable","benefits")),
                    location=" ".join(filter(None,[a.get("remote_modality"),a.get("remote_zone"),*(a.get("countries") or [])])),
                    published_at=a["published_at"])
            if page>=d["meta"]["total_pages"]:break
        elif name=="himalayas":
            d=await p.get("https://himalayas.app/jobs/api/search",q="engineer",country=country(),page=page)
            for a in d["jobs"]:
                yield a["companyName"],Job(title=a["title"],external_id=a["guid"],
                    url=a["applicationLink"],description=a["description"],
                    location=", ".join(a["locationRestrictions"]) or "Remote",published_at=a["pubDate"])
            if not d["jobs"] or d["offset"]+len(d["jobs"])>=d["totalCount"] or all(
                datetime.fromtimestamp(int(a["pubDate"]),UTC)<cutoff for a in d["jobs"]):break
        else:
            raise ValueError(name)

async def gather(p,log=print):
    async def collect(name):
        found={}
        try:
            async for company,j in read(p,name):
                found[j.external_id]=(name,company,j)
        except Exception as e:
            log(f"{name} partial {type(e).__name__} {str(e)[:120]}")
        log(f"{name} {len(found)}")
        return found.values()
    return [r for group in await asyncio.gather(*(collect(n) for n in FEEDS)) for r in group]
