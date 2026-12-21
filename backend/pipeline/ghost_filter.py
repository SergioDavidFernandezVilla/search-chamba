import html
import json
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import yaml

from backend.ats import canonical_url, normalize_category
from backend.settings import ROOT, settings

from .geo_prefilter import GEO, incompatible, location_barrier, target

BLOCKLIST = getattr(settings, "blocklist_path", ROOT / "config/blocklist.yaml")
GHOST = {"talent_pool", "ai_training_gig", "ghost_job_suspected", "repost_loop", "custom_blocked"}


BLOCK_TAGS = re.compile(r"(?i)<(?:br|/p|/div|/li|/tr|/h[1-6]|li|p|div|h[1-6]|section|article|ul|ol)\b[^>]*>")


def clean(text):
    return " ".join(re.sub("<[^>]+>", " ", html.unescape(text or "")).split())


def blocks(text):
    """Preserve HTML paragraph, heading and list boundaries as separate lines."""
    raw = html.unescape(text or "").replace("\r\n", "\n").replace("\r", "\n")
    raw = BLOCK_TAGS.sub("\n", raw)
    raw = re.sub("<[^>]+>", " ", raw)
    return [" ".join(line.split()) for line in raw.splitlines() if line.strip()]


def norm(text):
    return re.sub(r"[\W_]+", " ", clean(text).casefold()).strip()


def blocklist_source(path):
    if not path.exists() and path.resolve() == (ROOT / "config/blocklist.yaml").resolve():
        return ROOT / "config/blocklist.example.yaml"
    return path


def rules():
    return yaml.safe_load(blocklist_source(BLOCKLIST).read_text(encoding="utf8"))


def blocked(job, policy=None):
    policy = policy if policy is not None else rules()
    name = norm(job.get("company_name") or job.get("company") or job.get("name"))
    token = norm(job.get("board_token"))
    host = (job.get("domain") or urlsplit(job.get("url", "")).hostname or "").lower().strip(".")
    for reason, group in policy.items():
        if (
            any(name == norm(x) for x in group["company_name"])
            or any(token == norm(x) for x in group["board_token"])
            or any(host == x or host.endswith("." + x) for x in group["domain"])
        ):
            return reason
        cond = group.get("conditional")
        if cond and (
            name == norm(cond["company_name"])
            or token == norm(cond["board_token"])
            or any(token == norm(alias) for alias in cond.get("board_aliases", []))
            or host == cond["domain"]
            or host.endswith("." + cond["domain"])
        ):
            if any(norm(x) in norm(job.get("title")) for x in cond["roles"]):
                return reason


def dates(job):
    for key in ("created_at", "published_at"):
        value = job.get(key)
        if value:
            dt = datetime.fromisoformat(value) if isinstance(value, str) else value
            yield dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def reject(job, profile=None, *, policy=None, now=None, geo=True, country_code=None):
    reason = blocked(job, policy)
    if reason:
        return reason
    now = now or datetime.now(UTC)
    waived = job.get("_waived", ())
    title = job["title"]
    text = clean(" ".join(job.get(k) or "" for k in ("title", "location", "description")))
    body = clean(job.get("description"))
    pool_heading = re.fullmatch(
        r"(?:talent pool|join our talent network|general application|future opportunities|expression of interest)[.!]?",
        body,
        re.I,
    )
    if "talent_pool" not in waived and re.search(
        r"\b(talent pool|general application|future opportunities|don['’]t see your role|join our talent network|always hiring|pipeline role|expression of interest)\b",
        title if target(title) and not pool_heading else text,
        re.I,
    ):
        return "talent_pool"
    if "ai_training_gig" not in waived and re.search(r"\bAI Data\b", title, re.I) and re.search(r"judge the AI.s work", text, re.I):
        return "ai_training_gig"
    training_role = re.search(
        r"\b(ai trainer|llm trainer|coding specialist for ai training|prompt evaluator|freelance ai)\b", title, re.I
    ) or re.fullmatch(r"(?:ai trainer|llm trainer|prompt evaluator|freelance ai)[.!]?", body, re.I)
    if "ai_training_gig" not in waived and (
        training_role
        or (
            not target(title)
            and re.search(
                r"\b(ai trainer|llm trainer|coding specialist for ai training|rlhf|prompt evaluator|freelance ai|data annotation)\b",
                text,
                re.I,
            )
        )
    ):
        return "ai_training_gig"
    if "ghost_job_suspected" not in waived and any(dt < now - timedelta(days=30) for dt in dates(job)):
        return "ghost_job_suspected"
    if (
        "unrelated_role" not in waived
        and re.search(
            r"\b(account executive|account manager|recruiter|talent acquisition|human resources|hr|legal|sales|marketing|finance|financial analyst|accountant|counsel|business development|customer success|talent sourcer|payroll|copywriter|office manager|manual qa|qa manual|manual tester|manual testing)\b",
            title,
            re.I,
        )
        and not re.search(r"\b(software|backend|platform|full.stack|automation|api|data) (engineer|developer)", title, re.I)
    ):
        return "unrelated_role"
    if (
        "unrelated_role" not in waived
        and re.search(r"\b(designer|ux researcher|ux design|ui design|ios|android|native mobile)\b", title, re.I)
        and not re.search(r"\b(web|backend|full.stack|design engineer|platform)\b", title, re.I)
    ):
        return "unrelated_role"
    if "unrelated_role" not in waived and not target(title):
        return "unrelated_role"
    from backend.preferences import mexico

    if (
        geo
        and GEO not in waived
        and (country_code == "MX" if country_code else mexico(profile))
        and (
            incompatible(job.get("location"), clean(job.get("description")))
            or incompatible("", title)
            or location_barrier(job.get("location"), clean(job.get("description")))
            or location_barrier("", title)
        )
    ):
        return GEO


def rank(job, code="MX"):
    loc = norm(job.get("location"))
    if code != "MX":
        return 0 if code.casefold() in loc.split() else 1
    for i, pattern in enumerate((r"m[eé]xico|mx", r"latam|latin america|am[eé]rica latina", r"americas", r"global|worldwide|anywhere")):
        if re.search(r"\b(" + pattern + r")\b", loc):
            return i
    return 4 if loc == "remote" else 5


def classify(rows, now=None, policy=None, geo=True):
    now = now or datetime.now(UTC)
    policy = rules() if policy is None else policy
    from backend.preferences import country

    code = country()
    groups = defaultdict(list)
    reasons = {}
    duplicates = {}
    anonymous_reposts = defaultdict(list)
    for j in rows:
        key = j["id"]
        reason = reject(j, policy=policy, now=now, geo=geo, country_code=code)
        if reason:
            reasons[key] = reason
        if j.get("_paused"):
            continue
        # Preserve punctuation in technical terms (C++, C#).
        description = clean(j["description"]).casefold()
        external = str(j.get("external_id") or j.get("requisition_id") or "").strip()
        url = canonical_url(j["url"]) if j.get("url") else ""
        identity = ("id", external) if external else ("url", url) if url else None
        groups[j["company_id"], norm(j["title"]), description or key, identity].append(j)
    for group in groups.values():
        if len({norm(j["location"]) for j in group}) > 1:
            best = min(group, key=lambda j: (j["id"] in reasons, rank(j, code), j["id"]))
            for j in group:
                if j != best:
                    duplicates[j["id"]] = best["id"]
                    if reasons.get(j["id"]) == GEO:
                        reasons.pop(j["id"])
        # Legacy/imported rows without IDs or URLs retain the existing fallback,
        # but identified requisitions can never be classified by title alone.
        for j in group:
            if j.get("external_id") or j.get("requisition_id") or j.get("url"):
                continue
            dt = min(dates(j), default=None)
            if j["id"] not in duplicates and dt and now - timedelta(days=45) <= dt <= now:
                anonymous_reposts[j["company_id"], norm(j["title"]), clean(j["description"]).casefold()].append(j["id"])
    for ids in anonymous_reposts.values():
        if len(ids) > 2:
            for key in ids:
                reasons.setdefault(key, "repost_loop")
    return reasons, duplicates


def consultancy_rank(job, code="MX"):
    secondary = re.search(r"\b(support|soporte|SAP|business developer|QA)\b", job["title"], re.I)
    return (bool(secondary), rank(job, code))


def decisions(rows, *, geo=True):
    reasons, duplicates = classify(rows, geo=geo)
    consultants = {
        b["name"].casefold()
        for b in yaml.safe_load(settings.companies_config_path.read_text(encoding="utf8"))
        if normalize_category(b.get("category")) == "consultancy"
    }
    from backend.preferences import country

    code = country()
    slots = defaultdict(int)
    for j in sorted(sorted(rows, key=lambda r: r["published_at"] or "", reverse=True), key=lambda j: consultancy_rank(j, code)):
        name = j["company"].casefold()
        if (
            not j.get("_paused")
            and name in consultants
            and j["id"] not in reasons
            and j["id"] not in duplicates
            and j["status"] not in ("submitted", "skipped")
        ):
            slots[name] += 1
            if slots[name] > 3:
                reasons[j["id"]] = "consultancy_limit"
    return reasons, duplicates


def prepare(db, reset=False, *, metrics=None):
    cursor = db.execute("""SELECT j.*,c.name company,c.board_token,c.active,
                         coalesce(v.state<>'active',0) AS _paused FROM jobs j
                         LEFT JOIN vacancy_checks v ON v.job_id=j.id
                         JOIN companies c ON j.company_id=c.id""")
    rows = [dict(zip([col[0] for col in cursor.description], r)) for r in cursor]
    exemptions = defaultdict(set)
    for key, digest, reason in db.execute("SELECT job_id,content_hash,reason FROM filter_exceptions"):
        exemptions[key, digest].add(reason)
    for j in rows:
        j["_waived"] = exemptions[j["id"], j["content_hash"]]
    reasons, duplicates = decisions(rows)
    for j in rows:
        if reasons.get(j["id"]) in ("consultancy_limit", "repost_loop") and reasons[j["id"]] in j["_waived"]:
            reasons.pop(j["id"])
    if metrics is not None:
        baseline, _ = decisions(rows, geo=False)
        pending = {j["id"] for j in rows if j["status"] == "new" and j["active"] and j["id"] not in duplicates}
        pending.difference_update(j["duplicate_of"] for j in rows if j["status"] == "submitted")
        metrics["geo_rejected"] = sum(reasons.get(i) == GEO for i in pending)
        metrics["calls_saved"] = sum(i not in baseline for i in pending) - sum(i not in reasons for i in pending)
    with db:
        for j in rows:
            key = j["id"]
            parent = duplicates.get(key)
            if j["status"] in ("submitted", "skipped"):
                continue
            if parent != j["duplicate_of"]:
                db.execute("UPDATE jobs SET duplicate_of=? WHERE id=?", (parent, key))
            reason = reasons.get(key) or ("duplicate_location" if parent else None)
            if reason or reset or j["duplicate_of"] or j["status"] == "rejected_filter":
                details = {"summary": reason, "reason": reason}
                if reason == GEO:
                    if j["status"] in ("scored", "ready_for_review"):
                        from backend.maintenance import archive

                        archive(db, key, "geo_filter")
                    barrier = location_barrier(j.get("location"), clean(j.get("description")))
                    if barrier:
                        details["geo_evidence"] = barrier[:180]
                db.execute(
                    """UPDATE jobs SET status=?,match_score=NULL,remote_eligible=NULL,
                    llm_rationale_json=? WHERE id=? AND status NOT IN ('submitted','skipped')""",
                    ("rejected_filter" if reason else "new", json.dumps(details) if reason else None, key),
                )
    return rows, reasons, duplicates
