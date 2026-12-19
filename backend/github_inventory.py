"""Selected GitHub repositories. Store derived signals only, outside the job database."""

import asyncio
import base64
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import HTTPException

from backend.settings import settings

API = "https://api.github.com"
LOGIN = "https://github.com/login/"
lock = asyncio.Lock()
session: dict[str, Any] = {}
pending: dict[str, Any] = {}
paused = False
MANIFESTS = {"requirements.txt", "pyproject.toml", "package.json", "go.mod", "cargo.toml", "cmakelists.txt"}
TOOLS = (
    "fastapi",
    "flask",
    "django",
    "pydantic",
    "langgraph",
    "langchain",
    "litellm",
    "pytorch",
    "torch",
    "pgvector",
    "faiss",
    "redis",
    "postgresql",
    "psycopg",
    "pgx",
    "mongodb",
    "pymongo",
    "sqlite",
    "react",
    "next",
    "typescript",
    "vue",
    "astro",
    "tailwindcss",
    "playwright",
    "pytest",
    "vitest",
    "vulkan",
    "opentelemetry",
    "terraform",
    "sqlalchemy",
    "express",
    "grpc",
    "kafka",
    "river",
    "chi",
)
IGNORED = {"vendor", "node_modules", "dist", "build", ".venv", "target", "third_party"}
VERSION = 1


def now():
    return datetime.now(UTC).isoformat()


def store():
    path = settings.database_path.with_suffix(".github.sqlite")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA secure_delete=ON")
    db.execute("""CREATE TABLE IF NOT EXISTS inventory(
        owner INTEGER, id INTEGER, name TEXT NOT NULL, private INTEGER, policy TEXT,
        checked TEXT, error TEXT, snapshot TEXT, PRIMARY KEY(owner,id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS changes(
        owner INTEGER,id INTEGER,at TEXT,sha TEXT,delta TEXT,
        FOREIGN KEY(owner,id) REFERENCES inventory(owner,id) ON DELETE CASCADE)""")
    return db


def token():
    if paused or (session.get("token") and session.get("expires", 0) <= time.time()):
        return None
    return session.get("token") or settings.chamba_github_token.get_secret_value().strip()


def account():
    if not token() or not session.get("owner"):
        raise HTTPException(409, "Conecta GitHub para consultar tu inventario.")
    return session["owner"]


async def get(client, path, **params):
    secret = token()
    if not secret:
        raise HTTPException(409, "Falta autorización de GitHub.")
    res = await client.get(
        API + path,
        params=params,
        follow_redirects=False,
        headers={"Accept": "application/vnd.github+json", "Authorization": "Bearer " + secret},
    )
    if res.status_code == 401:
        session.clear()
        raise HTTPException(401, "Autorización vencida. Vuelve a conectar GitHub.")
    if res.status_code in (403, 429):
        raise HTTPException(403, "Revisa permisos de lectura o el límite de GitHub.")
    if res.status_code == 404:
        raise HTTPException(404, "Repositorio o referencia sin acceso.")
    if res.status_code == 409:
        raise HTTPException(409, "El repositorio no tiene una rama utilizable.")
    if res.status_code != 200:
        raise HTTPException(502, "GitHub no respondió correctamente.")
    return res.json()


async def identify(client):
    user = await get(client, "/user")
    session.update(owner=int(user["id"]), login=user["login"], expires=session.get("expires", float("inf")))
    return session["owner"]


async def oauth(client, path, **data):
    res = await client.post(
        LOGIN + path,
        data=dict(client_id=settings.github_app_client_id, **data),
        headers={"Accept": "application/json"},
        follow_redirects=False,
    )
    if res.status_code != 200:
        raise HTTPException(502, "Revisa el ID de GitHub App y el flujo de dispositivo.")
    return res.json()


async def begin(client):
    if not settings.github_app_client_id:
        raise HTTPException(409, "Falta GITHUB_APP_CLIENT_ID.")
    info = await oauth(client, "device/code")
    if not info.get("device_code"):
        raise HTTPException(409, "Activa el flujo de dispositivo en tu GitHub App.")
    interval = max(5, int(info.get("interval", 5)))
    pending.clear()
    pending.update(code=info["device_code"], expires=time.time() + int(info["expires_in"]), interval=interval, next=time.time() + interval)
    return dict(code=info["user_code"], interval=interval)


async def poll(client):
    if time.time() >= pending.get("expires", 0):
        pending.clear()
        raise HTTPException(409, "El código caducó. Inicia la conexión de nuevo.")
    if time.time() < pending["next"]:
        return dict(interval=pending["interval"])
    pending["next"] = time.time() + pending["interval"]
    data = await oauth(client, "oauth/access_token", device_code=pending["code"], grant_type="urn:ietf:params:oauth:grant-type:device_code")
    if data.get("error") in ("authorization_pending", "slow_down"):
        if data["error"] == "slow_down":
            pending["interval"] += 5
            pending["next"] = time.time() + pending["interval"]
        return dict(interval=pending["interval"])
    pending.clear()
    if not data.get("access_token"):
        raise HTTPException(409, "GitHub no concedió acceso.")
    session.clear()
    global paused
    paused = False
    session.update(token=data["access_token"], expires=time.time() + int(data.get("expires_in", 28800)))
    await identify(client)
    return status()


def metadata(repo):
    name = repo["full_name"]
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", name) or name.split("/")[1] in (".", ".."):
        raise ValueError()
    private = repo.get("private") is not False or repo.get("visibility", "public") != "public"
    return dict(id=int(repo["id"]), name=name, private=private)


async def discover(client, page):
    account()
    data = await get(client, "/user/repos", page=page, per_page=50, sort="updated", affiliation="owner,collaborator,organization_member")
    return dict(items=[metadata(r) for r in data], more=len(data) == 50)


def status():
    configured = bool(settings.chamba_github_token.get_secret_value().strip())
    result = dict(app=bool(settings.github_app_client_id), configured=configured, login=None, items=[])
    if not token() or not session.get("owner"):
        return result
    owner = account()
    result["login"] = session["login"]
    result["owner"] = owner
    from yaml import YAMLError

    from backend.profile_editor import parse

    try:
        links = {p.url.rstrip("/").casefold() for p in parse(settings.master_profile_path.read_bytes()).projects}
    except (ValueError, OSError, YAMLError):
        links = set()
    with closing(store()) as db:
        for row in db.execute("SELECT * FROM inventory WHERE owner=? ORDER BY name", (owner,)):
            history = [
                dict(at=h[0], sha=h[1], delta=json.loads(h[2]))
                for h in db.execute(
                    "SELECT at,sha,delta FROM changes WHERE owner=? AND id=? ORDER BY rowid DESC LIMIT 12", (owner, row["id"])
                )
            ]
            result["items"].append(
                dict(
                    id=row["id"],
                    name=row["name"],
                    private=bool(row["private"]),
                    in_profile=("https://github.com/" + row["name"]).casefold() in links,
                    policy=row["policy"],
                    checked=row["checked"],
                    error=row["error"],
                    snapshot=json.loads(row["snapshot"] or "null"),
                    history=history,
                )
            )
    return result


async def select(client, key, policy):
    owner = account()
    with closing(store()) as db, db:
        if policy == "excluded":
            db.execute("DELETE FROM inventory WHERE owner=? AND id=?", (owner, key))
            return
        repo = metadata(await get(client, f"/repositories/{key}"))
        if repo["private"] and policy == "public":
            db.execute("UPDATE inventory SET private=1,policy='local' WHERE owner=? AND id=?", (owner, key))
            db.commit()
        if repo["id"] != key or (repo["private"] and policy == "public"):
            raise HTTPException(409, "Un repositorio privado solo se puede analizar localmente.")
        db.execute(
            """INSERT INTO inventory(owner,id,name,private,policy) VALUES(?,?,?,?,?)
            ON CONFLICT(owner,id) DO UPDATE SET name=excluded.name,private=excluded.private,policy=excluded.policy""",
            (owner, key, repo["name"], repo["private"], policy),
        )


def signals(paths, dependencies, languages):
    paths = [p.lower() for p in paths if not IGNORED.intersection(p.lower().split("/"))]
    tech = set(languages)
    for word in TOOLS:
        if re.search(r"(?<![\w])" + re.escape(word) + r"(?![\w])", dependencies, re.I):
            tech.add(word)
    patterns = {
        "Docker": r"(^|/)(dockerfile|(?:docker-)?compose\.ya?ml)$",
        "GitHub Actions": r"^\.github/workflows/.*\.ya?ml$",
        "Terraform": r"\.tf$",
        "Kubernetes": r"(^|/)(k8s|helm|kubernetes)/",
        "SQL": r"\.sql$",
    }
    for label, pattern in patterns.items():
        if any(re.search(pattern, p) for p in paths):
            tech.add(label)
    tests = sum(
        bool(re.search(r"(^|/)(test_[^/]+\.py|[^/]+(?:_test\.go|\.test\.[cm]?[jt]sx?|\.spec\.[jt]sx?|_test\.py))$", p)) for p in paths
    )
    bench = sum(bool(re.search(r"(^|/)(benchmarks?/|benchmarks?[._-]|[^/]+\.bench\.)", p)) for p in paths)
    architecture = {
        "API": r"(^|/)(api[./]|routers/|controllers/)",
        "Interfaz": r"(^|/)(frontend|web|components|pages)/",
        "Migraciones": r"(^|/)(migrations?/|schema\.sql)",
        "Infraestructura": r"(^|/)(infra/|deploy/|dockerfile|.*\.tf$)",
        "CI": r"^\.github/workflows/",
        "Tareas": r"(^|/)(workers?|queues?)[./]",
    }
    return dict(
        technologies=sorted(tech, key=str.lower),
        tests=tests,
        benchmarks=bench,
        architecture=[k for k, v in architecture.items() if any(re.search(v, p) for p in paths)],
    )


async def inspect(client, repo, old):
    root = "/repos/" + repo["full_name"]
    branch = quote(repo["default_branch"], safe="")
    head = await get(client, root + "/commits/" + branch)
    sha = head["sha"]
    if not re.fullmatch("[a-f0-9]{40,64}", sha):
        raise ValueError()
    if old and old["sha"] == sha and old.get("version") == VERSION and old.get("branch") == repo["default_branch"]:
        return old
    tree_sha = head["commit"]["tree"]["sha"]
    if not re.fullmatch("[a-f0-9]{40,64}", tree_sha):
        raise ValueError()
    tree = await get(client, root + "/git/trees/" + tree_sha, recursive=1)
    if tree.get("truncated"):
        raise HTTPException(409, "Árbol incompleto. Se conserva el análisis anterior.")
    files = [f for f in tree["tree"] if f["type"] == "blob" and f.get("mode") != "120000"]
    manifests = [
        f
        for f in files
        if f["path"].split("/")[-1].lower() in MANIFESTS
        and not IGNORED.intersection(f["path"].lower().split("/"))
        and f.get("size", 999999) <= 100000
    ]
    deps = []
    for f in sorted(manifests, key=lambda f: f["path"].count("/"))[:8]:
        if not re.fullmatch("[a-f0-9]{40,64}", f["sha"]):
            raise ValueError()
        blob = await get(client, root + "/git/blobs/" + f["sha"])
        if blob.get("encoding") != "base64":
            raise ValueError()
        deps.append(base64.b64decode(blob["content"]).decode("utf8", "replace"))
    languages = await get(client, root + "/languages")
    commits = await get(client, root + "/commits", author=session["login"], sha=sha, per_page=100)
    own = sum((r.get("author") or {}).get("id") == account() for r in commits)
    return dict(
        sha=sha,
        version=VERSION,
        branch=repo["default_branch"],
        own=own,
        limited=len(commits) == 100,
        latest=head["commit"]["committer"]["date"],
        manifests=len(deps),
        **signals([f["path"] for f in files], "\n".join(deps), languages),
    )


async def refresh(client, key):
    owner = account()
    with closing(store()) as db:
        row = db.execute("SELECT * FROM inventory WHERE owner=? AND id=?", (owner, key)).fetchone()
        if not row:
            raise HTTPException(404, "Selecciona el repositorio primero.")
        old = json.loads(row["snapshot"] or "null")
        try:
            repo = await get(client, f"/repositories/{key}")
            info = metadata(repo)
            if info["id"] != key:
                raise ValueError()
            with db:
                db.execute(
                    """UPDATE inventory SET name=?,private=?,policy=CASE WHEN ? THEN 'local' ELSE policy END
                              WHERE owner=? AND id=?""",
                    (info["name"], info["private"], info["private"], owner, key),
                )
            snapshot = await inspect(client, repo, old)
            with db:
                if snapshot != old:
                    delta = [k for k in snapshot if k not in ("sha", "version", "latest") and (not old or snapshot[k] != old[k])]
                    db.execute("INSERT INTO changes VALUES(?,?,?,?,?)", (owner, key, now(), snapshot["sha"], json.dumps(delta)))
                db.execute(
                    "UPDATE inventory SET snapshot=?,checked=?,error=NULL WHERE owner=? AND id=?", (json.dumps(snapshot), now(), owner, key)
                )
            return "updated" if old != snapshot else "cached"
        except (HTTPException, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            message = exc.detail if isinstance(exc, HTTPException) else "Sincronización incompleta."
            with db:
                db.execute("UPDATE inventory SET error=? WHERE owner=? AND id=?", (message, owner, key))
            if isinstance(exc, HTTPException) and exc.status_code in (401, 403):
                raise
            return "failed"


async def sync(client, key=None):
    owner = account()
    with closing(store()) as db:
        keys = [key] if key else [r[0] for r in db.execute("SELECT id FROM inventory WHERE owner=?", (owner,))]
    totals = dict(updated=0, cached=0, failed=0)
    for item in keys:
        totals[await refresh(client, item)] += 1
    return totals


async def synchronize():
    async with lock, httpx.AsyncClient(timeout=25) as client:
        if paused:
            return dict(updated=0, cached=0, failed=0)
        if not session.get("owner") or not token():
            await identify(client)
        return await sync(client)


async def operate(action, client):
    global paused
    kind = action.action
    if kind == "status":
        return status()
    if kind == "disconnect":
        paused = True
        session.clear()
        pending.clear()
        return status()
    if kind == "device":
        return await begin(client)
    if kind == "poll":
        return await poll(client)
    if kind == "connect":
        if not settings.chamba_github_token.get_secret_value().strip():
            raise HTTPException(409, "Configura CHAMBA_GITHUB_TOKEN y reinicia la API.")
        paused = False
        session.clear()
        pending.clear()
        await identify(client)
        return status()
    if account() != action.owner:
        raise HTTPException(409, "La cuenta cambió. Recarga el inventario.")
    if kind == "discover":
        return await discover(client, action.page)
    if kind == "select":
        if not action.key or not action.policy:
            raise HTTPException(422, "Elige un proyecto y una política.")
        await select(client, action.key, action.policy)
        return status()
    if kind == "sync":
        totals = await sync(client, action.key)
        return dict(status(), totals=totals)
    raise HTTPException(422, "Acción desconocida.")
