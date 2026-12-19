"""User-confirmed public artifacts. No URL resolution, profile access or model calls."""

import hashlib
import json
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from backend.pipeline.positioning import contains


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Link(Strict):
    kind: Literal["repo", "demo", "architecture", "benchmark", "case", "contribution", "tests"]
    url: str = Field(max_length=500)

    @field_validator("url")
    @classmethod
    def public_url(cls, value):
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (
            parts.scheme != "https"
            or parts.netloc.lower() != host
            or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host)
            or host.endswith((".local", ".internal", ".localhost", ".lan", ".home", ".onion"))
            or re.search(r"[\s\\?#@\x00-\x1f]", value)
            or re.search(r"(?i)(?:gh[pousr]_|github_pat_|sk-|bearer)[\w-]{12,}", value)
        ):
            raise ValueError("Usa HTTPS público sin parámetros ni credenciales.")
        return value


Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=65)]
Bullet = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Project(Strict):
    title: str = Field(min_length=2, max_length=100)
    contribution: str = Field(min_length=10, max_length=450)
    tracks: list[Literal["ai_systems", "backend_fullstack", "graphics_gpu"]] = Field(max_length=3)
    skills: list[Term] = Field(min_length=1, max_length=24)
    bullets: list[Bullet] = Field(max_length=40)
    links: list[Link] = Field(min_length=1, max_length=7)
    public: Literal[True]

    @field_validator("title", "contribution")
    @classmethod
    def prose(cls, text):
        if re.search(r"@|://|www\.|TODO_COMPLETAR|[\r\n]", text, re.I):
            raise ValueError("Incluye solo texto público sin enlaces.")
        return text


class Mutation(Strict):
    revision: str
    action: Literal["save", "remove", "select"]
    project: Project | None = None
    id: int | None = None
    ids: list[int] = Field(default_factory=list, max_length=3)


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def rank(project, job, analysis, visible):
    """A tag match suggests relevance. Only explicit IDs can connect a CV achievement."""
    hits = []
    score = 0
    proof = sorted(visible.intersection(project["bullets"]))
    for req in analysis.get("requirements") or []:
        if req["kind"] == "contract":
            continue
        ids = sorted(set(proof).intersection(req.get("evidence_ids", [])))
        tags = [s for s in project["skills"] if contains(req["name"], s)]
        if not ids and not tags:
            continue
        hits.append(dict(name=req["name"], critical=req["kind"] == "mandatory", ids=ids, tags=tags, status=req["status"]))
        score += (6 if req["kind"] == "mandatory" else 3) + (8 if ids else 0)
    text = job["title"] + " " + re.sub("<[^>]*>", " ", job["description"])
    matches = [s for s in project["skills"] if contains(text, s)]
    focus = analysis.get("track") in project["tracks"]
    score += min(4, len(matches)) + 3 * bool(proof) + 2 * focus
    return dict(**project, hits=hits, proof=proof, matches=matches, focus=focus, score=score)


def shortlist(projects):
    """Greedy coverage of distinct requirements, then CV proof and job terms."""
    choices, covered = [], set()
    signals = {}
    for p in projects:
        weights = {("skill", s.casefold()): 1 for s in p["matches"]}
        weights.update({("proof", i): 3 for i in p["proof"]})
        for h in p["hits"]:
            weights["requirement", h["name"].casefold()] = (6 if h["critical"] else 3) + (8 if h["ids"] else 0)
        signals[p["id"]] = weights
    while signals and len(choices) < 3:

        def gain(i):
            return sum(weight for signal, weight in signals[i].items() if signal not in covered)

        best = max(signals, key=gain)
        if not gain(best):
            break
        choices.append(best)
        covered.update(signals.pop(best))
    return choices


def view(db, job_id, *, live=False):
    cursor = db.execute(
        """SELECT j.title,j.description,j.content_hash,j.status,j.llm_rationale_json,
        s.ids,s.binding FROM jobs j LEFT JOIN project_selections s ON j.id=s.job_id WHERE j.id=?""",
        (job_id,),
    )
    row = cursor.fetchone()
    if not row:
        raise HTTPException(404, "Vacante no encontrada.")
    job = dict(zip([c[0] for c in cursor.description], row))
    if job["status"] == "submitted" and not live:
        from backend.history import snapshot

        saved = snapshot(db, job_id) or {}
        projects = saved.get("public_projects", [])
        return dict(archived=True, projects=projects, ids=[p["id"] for p in projects], stale=False, revision="", bullets=[])
    analysis = json.loads(job["llm_rationale_json"] or "{}")
    report = analysis.get("cv_report") or {}
    visible = set((report.get("narrative") or {}).get("sources", {})) if not report.get("errors") else set()
    catalog = {i: dict(json.loads(payload), id=i) for i, payload in db.execute("SELECT id,payload FROM public_projects ORDER BY id")}
    ids = json.loads(job["ids"] or "[]")
    projects = [rank(p, job, analysis, visible) for p in catalog.values()]
    projects.sort(key=lambda p: (-p["score"], p["id"]))
    return dict(
        archived=False,
        projects=projects,
        ids=ids,
        suggested=shortlist(projects),
        bullets=sorted(visible),
        stale=bool(ids and job["binding"] != binding(job, catalog, ids)),
        revision=fingerprint([job, catalog]),
    )


def binding(job, catalog, ids):
    return fingerprint([job["content_hash"], job["llm_rationale_json"], [catalog.get(i) for i in ids]])


def selection(db, job_id):
    if not db.execute("SELECT 1 FROM project_selections WHERE job_id=?", (job_id,)).fetchone():
        return [], False
    data = view(db, job_id, live=True)
    by_id = {p["id"]: p for p in data["projects"]}
    return [by_id[i] for i in data["ids"] if i in by_id], data["stale"]


def change(db, job_id, op):
    db.execute("BEGIN IMMEDIATE")
    data = view(db, job_id)
    if data["archived"] or data["revision"] != op.revision:
        raise HTTPException(409, "La vacante o el catálogo cambió. Recarga la evidencia.")
    catalog = {p["id"]: p for p in data["projects"]}
    if op.id is not None and op.id not in catalog:
        raise HTTPException(404, "Proyecto inexistente.")
    if op.action == "select":
        if len(set(op.ids)) != len(op.ids) or not set(op.ids) <= catalog.keys():
            raise HTTPException(422, "Selección inválida.")
        if not op.ids:
            db.execute("DELETE FROM project_selections WHERE job_id=?", (job_id,))
        else:
            row = db.execute("SELECT content_hash,llm_rationale_json FROM jobs WHERE id=?", (job_id,)).fetchone()
            job = dict(zip(("content_hash", "llm_rationale_json"), row))
            raw = {i: {k: p[k] for k in [*Project.model_fields, "id"]} for i, p in catalog.items()}
            db.execute("INSERT OR REPLACE INTO project_selections VALUES(?,?,?)", (job_id, json.dumps(op.ids), binding(job, raw, op.ids)))
    elif op.action == "remove" and op.id is not None:
        db.execute("DELETE FROM public_projects WHERE id=?", (op.id,))
    elif op.action == "save" and op.project:
        p = op.project
        urls = {link.url.rstrip("/") for link in p.links}
        if len(urls) != len(p.links) or any(
            link["url"].rstrip("/") in urls for i, item in catalog.items() if i != op.id for link in item["links"]
        ):
            raise HTTPException(422, "Este enlace ya figura en el catálogo.")
        if len({s.casefold() for s in p.skills}) != len(p.skills):
            raise HTTPException(422, "Elimina las habilidades repetidas.")
        if op.id is None:
            db.execute("INSERT INTO public_projects(payload) VALUES(?)", (p.model_dump_json(),))
        else:
            db.execute("UPDATE public_projects SET payload=? WHERE id=?", (p.model_dump_json(), op.id))
    else:
        raise HTTPException(422, "Operación incompleta.")
    return view(db, job_id)
