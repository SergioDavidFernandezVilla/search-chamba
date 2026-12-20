"""Conservative local matching. No message text is persisted or sent to an LLM."""

import html
import re
import unicodedata
from datetime import UTC, datetime
from hashlib import sha256

from backend import gmail

RULES = [
    (
        "rejected",
        r"not (?:be |to )?(?:moving|move|proceed|selected)|unfortunately|regret to inform|other candidates|no (?:continuaremos|avanzaremos|has sido seleccionad[oa])|lamentamos",
    ),
    ("offer", r"offer letter|job offer|offer of employment|oferta (?:laboral|de empleo)|carta oferta"),
    ("assessment", r"coding challenge|take home|technical assessment|prueba tecnica|ejercicio tecnico|coding test"),
    ("technical", r"technical interview|entrevista tecnica|coding interview"),
    ("final", r"final interview|entrevista final"),
    ("screen", r"interview|entrevista|phone screen|schedule a call|agendar una llamada"),
    (
        "receipt",
        r"application (?:received|confirmation)|received your application|thank you for applying|thanks for applying|recibimos tu|gracias por (?:aplicar|postularte)",
    ),
    (
        "reply",
        r"next steps|your application|tu (?:postulacion|candidatura)|siguientes pasos|proximos pasos|recruiter|reclutador|talent acquisition|talent partner|job opportunity|oportunidad laboral",
    ),
]
CLOSED = {"hired", "withdrawn", "rejected"}


def normalize(text):
    value = unicodedata.normalize("NFKD", html.unescape(text).casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in value if not unicodedata.combining(c))))


def classify(text):
    value = normalize(text)
    return next((kind for kind, pattern in RULES if re.search(r"\b(?:" + pattern + r")\b", value)), None)


def match(message, apps, details=None):
    headers = {h["name"].lower(): h["value"] for h in message["payload"]["headers"]}
    subject = headers.get("subject", "")
    excerpt = message.get("snippet", "")
    kind = classify(subject) or classify(excerpt)
    if kind in (None, "reply", "receipt"):
        kind = classify(subject + " " + excerpt) or kind
    if not kind and re.search(r"recruiter|reclutador|talent acquisition|headhunter", headers.get("from", ""), re.I):
        kind = "reply"
    if not kind:
        return None
    stamp = datetime.fromtimestamp(int(message["internalDate"]) / 1000, UTC)
    text = " " + normalize(headers.get("from", "") + " " + subject + " " + excerpt) + " "
    candidates = []
    for app in apps:
        name = normalize(app["company"])
        if len(name) < 3 or f" {name} " not in text:
            continue
        sent = datetime.fromisoformat(app["submitted_at"])
        if stamp < (sent if sent.tzinfo else sent.replace(tzinfo=UTC)):
            continue
        candidates.append(app)
    if len(candidates) > 1:
        titled = [a for a in candidates if " " + normalize(a["title"]) + " " in text]
        if titled:
            candidates = titled
    if details is not None:
        details.update(kind=kind, received=stamp.isoformat(), candidates=[a["id"] for a in candidates], headers=headers)
    if len(candidates) > 1:
        from email.utils import getaddresses

        recipients = {
            addr.lower()
            for _, addr in getaddresses(
                [headers[k] for k in ("to", "cc", "delivered-to", "x-forwarded-to", "x-original-to") if headers.get(k)]
            )
        }
        candidates = [a for a in candidates if recipients.intersection(a.get("addresses", ()))]
    if len(candidates) != 1:
        return None
    app = candidates[0]
    latest = app["events"][0] if app["events"] else {}
    if latest.get("stage") in CLOSED or (latest and stamp <= datetime.fromisoformat(latest["recorded_at"])):
        if details is not None:
            details.clear()
        return None
    return (message["id"], message["threadId"], app["id"], stamp.isoformat(), kind, latest.get("id", 0))


def scan(db, client, apps, account="primary", bearer=None):
    prefix = "" if account == "primary" else account + ":"
    headers = {"Authorization": "Bearer " + (bearer or gmail.access(client, account=account))}
    params = {
        "q": "newer_than:30d -in:sent -in:drafts -category:promotions -category:social "
        "{application interview assessment recruiter hiring candidatura postulacion entrevista "
        "reclutamiento seleccion oferta offer challenge postularte reclutador opportunity talent}",
        "maxResults": 100,
    }
    added = checked = 0
    cohort = ",".join(str(a["id"]) + "|".join(a.get("addresses", ())) for a in apps)
    with db:
        db.execute("DELETE FROM mail_checked WHERE checked_at<datetime('now','-31 days')")
        db.execute("CREATE TABLE IF NOT EXISTS mail_cursors(account TEXT PRIMARY KEY, token TEXT NOT NULL)")
    cursor = db.execute("SELECT token FROM mail_cursors WHERE account=?", (account,)).fetchone()
    if cursor:
        params["pageToken"] = cursor[0]
    for _ in range(5):
        page = client.get(gmail.MESSAGES, headers=headers, params=params)
        if page.status_code == 400 and "pageToken" in params:
            with db:
                db.execute("DELETE FROM mail_cursors WHERE account=?", (account,))
            params.pop("pageToken")
            page = client.get(gmail.MESSAGES, headers=headers, params=params)
        result = page.raise_for_status().json()
        for ref in result.get("messages", []):
            mid = ref["id"]
            if (
                not re.fullmatch("[a-zA-Z0-9_-]+", mid)
                or db.execute(
                    "SELECT 1 FROM mail_suggestions WHERE message_id=? UNION SELECT 1 FROM mail_index WHERE message_id=?",
                    (prefix + mid, prefix + mid),
                ).fetchone()
            ):
                continue
            digest = sha256(("inbox2:" + prefix + mid + ":" + cohort).encode()).hexdigest()
            if db.execute("SELECT 1 FROM mail_checked WHERE digest=?", (digest,)).fetchone():
                continue
            if checked >= 50:
                return dict(added=added, checked=checked, limited=True)
            response = client.get(
                gmail.MESSAGES + "/" + mid,
                headers=headers,
                params={"format": "full", "fields": "id,threadId,internalDate,snippet,payload/headers"},
            )
            checked += 1
            if response.status_code == 404:
                with db:
                    db.execute("INSERT OR IGNORE INTO mail_checked(digest) VALUES(?)", (digest,))
                continue
            message = response.raise_for_status().json()
            if message["id"] != mid:
                continue
            details = {}
            row = match(message, apps, details)
            if details:
                from backend.inbox import index

                with db:
                    added += index(db, account, prefix + mid, message, details, row)
            else:
                with db:
                    db.execute("INSERT OR IGNORE INTO mail_checked(digest) VALUES(?)", (digest,))
        with db:
            if result.get("nextPageToken"):
                db.execute("INSERT OR REPLACE INTO mail_cursors VALUES(?,?)", (account, result["nextPageToken"]))
            else:
                db.execute("DELETE FROM mail_cursors WHERE account=?", (account,))
        if not result.get("nextPageToken"):
            return dict(added=added, checked=checked, limited=False)
        params["pageToken"] = result["nextPageToken"]
    return dict(added=added, checked=checked, limited=True)
