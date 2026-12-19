"""Deterministic synthetic inputs. No external data sources or credentials."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .pipeline.assessment import Requirement, assessment, audit

TRACKS = ("backend_fullstack", "ai_systems", "graphics_gpu")
ROLES = [
    ("Pino Labs", "Backend Engineer", 0, 94, "PostgreSQL", "Docker"),
    ("Arco Studio", "AI Platform Engineer", 1, 89, "Python", "Embeddings"),
    ("Cobalto", "Rendering Engineer", 2, 85, "Vulkan", "C++"),
    ("Nimbo Works", "Full Stack Developer", 0, 82, "React", "SQL"),
    ("Lumen Grove", "ML Infrastructure Engineer", 1, 86, "Kubernetes", "AWS"),
    ("Tinta Cloud", "Platform Engineer", 0, 81, "Kubernetes", "AWS"),
    ("Delta Norte", "API Developer", 0, 72, "Python", "Redis"),
]


def seed(now=None):
    now = now or datetime.now(UTC)
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript(Path(__file__).with_name("schema.sql").read_text())
    for i, (company, title, track, score, core, extra) in enumerate(ROLES):
        portal = ("greenhouse", "lever", "ashby")[track]
        db.execute("INSERT INTO companies VALUES(?,?,?,?,1,NULL)", (i + 1, company, portal, str(i)))
        description = f"Remote across Latin America. Required: {core}. Preferred: {extra}."
        requirements = []
        for skill, kind in [(core, "mandatory"), (extra, "preferred")]:
            status = "met" if i not in (4, 5) else "unknown" if i == 4 else "missing"
            requirements.append(
                Requirement(
                    name=skill,
                    kind=kind,
                    status=status,
                    quote=skill,
                    evidence_ids=["demo-01"] if status == "met" else [],
                    explanation="Evidencia de ejemplo disponible." if status == "met" else "Revisar experiencia demostrable.",
                )
            )
        checked = audit(requirements, [description], {"demo-01"})
        data = dict(
            track=TRACKS[track],
            requirements=checked,
            missing_critical_requirements=[],
            cv_report={"errors": [], "matrix": [dict(name=r["name"], ids=r["evidence_ids"]) for r in checked]},
        )
        data.update(assessment(data))

        def add(key, age, status):
            stamp = (now - age).isoformat()
            db.execute(
                """INSERT INTO jobs(id,company_id,external_id,title,location,url,description,
                content_hash,published_at,first_seen_at,match_score,remote_eligible,llm_rationale_json,status)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,'confirmed',?,?)""",
                (key, i + 1, str(key), title, "Remote · LATAM", "", description, str(key), stamp, stamp, score, json.dumps(data), status),
            )

        add(i + 1, timedelta(hours=3 + i * 6), "ready_for_review" if i < 4 else "scored")
        if i >= 3:
            continue
        for n in range(12):
            key = 100 + i * 20 + n
            age = timedelta(days=21 + n * 3 + i)
            add(key, age, "submitted")
            db.execute("INSERT INTO applications(job_id,submitted_at) VALUES(?,?)", (key, (now - age).isoformat()))
            stages = ["screen", "technical"] if n < (7, 4, 1)[i] else ["rejected"]
            if n in (1, 2) and i == 0:
                stages.append("offer")
            for k, stage in enumerate(stages):
                task = n == 0 and stage == "technical"
                db.execute(
                    """INSERT INTO application_events(job_id,recorded_at,stage,next_action,due)
                   VALUES(?,?,?,?,?)""",
                    (
                        key,
                        (now - age + timedelta(days=k + 3)).isoformat(),
                        stage,
                        "Practicar diseño de sistemas" if task else "",
                        (now + timedelta(days=i - 1)).date().isoformat() if task else None,
                    ),
                )
    db.commit()
    return db
