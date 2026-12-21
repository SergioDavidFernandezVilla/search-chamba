"""Manual requirement decisions are local and tied to one analysis revision."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool

from .assessment import Requirement, assessment, fit_metrics, outdated, requirement_companions, technologies
from .semantics import verify


class Review(BaseModel):
    revision: str = Field(min_length=64, max_length=64)
    index: int = Field(ge=0)
    decision: Literal["met", "missing", "unknown"]
    evidence_id: str = Field(default="", max_length=150)
    reason: str = Field(min_length=1, max_length=500)
    force_override: StrictBool = False
    override_reason: str = Field(default="", max_length=500)


def revision(content_hash, raw):
    return hashlib.sha256((content_hash + "\n" + (raw or "")).encode()).hexdigest()


def resolve(db, job_id, change, verified, profile_revision=None):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT content_hash,llm_rationale_json,match_score FROM jobs WHERE id=? AND status='scored'", (job_id,)).fetchone()
    if not row or revision(row[0], row[1]) != change.revision:
        raise HTTPException(409, "La evaluación cambió. Actualiza la vacante.")
    data = json.loads(row[1] or "{}")
    if profile_revision is None or outdated(data, profile_revision):
        raise HTTPException(409, "Reevalúa la vacante con el perfil vigente antes de revisar requisitos.")
    reqs = data.get("requirements") or []
    if change.index >= len(reqs) or not change.reason.strip():
        raise HTTPException(422, "Revisa el requisito y escribe el motivo.")
    r = reqs[change.index]
    if r["kind"] not in ("mandatory", "contract") or not r.get("quote_verified"):
        raise HTTPException(422, "Se necesita un requisito crítico con cita verificada.")
    ids = []
    override = False
    if r["kind"] == "mandatory" and change.decision == "met":
        if change.evidence_id.strip() not in verified:
            raise HTTPException(
                422,
                detail={
                    "code": "invalid_evidence",
                    "message": "El logro no existe, no está verificado o pertenece a un proyecto confidencial.",
                },
            )
        ids = [change.evidence_id.strip()]
        req = Requirement.model_validate(
            {**{"explanation": "", "evidence_ids": []}, **{k: r[k] for k in Requirement.model_fields if k in r}}
        )
        rows = [
            Requirement.model_validate(
                {**{"explanation": "", "evidence_ids": []}, **{k: row[k] for k in Requirement.model_fields if k in row}}
            )
            for row in reqs
        ]
        companions = requirement_companions(rows)
        confirmed, relation = verify(req, ids, verified, technologies, companions.get((" ".join(req.quote.split()), req.kind), ()))
        r["evidence_relation"] = relation
        if not confirmed:
            if not change.force_override or not change.override_reason.strip():
                raise HTTPException(
                    422,
                    detail={
                        "code": "semantic_mismatch",
                        "message": "El logro no acredita el requisito según el verificador. Confirma el override y su motivo.",
                    },
                )
            override = True
    when = datetime.now(UTC).isoformat()
    db.execute(
        """INSERT INTO requirement_reviews(job_id,content_hash,requirement_index,name,
        previous_status,decision,evidence_id,reason,reviewed_at) VALUES(?,?,?,?,?,?,?,?,?)""",
        (
            job_id,
            row[0],
            change.index,
            r["name"],
            r["status"],
            change.decision,
            ids[0] if ids else None,
            change.reason.strip() + (" | Override manual: " + change.override_reason.strip() if override else ""),
            when,
        ),
    )
    r.update(status=change.decision, evidence_ids=ids, reviewed_at=when, manual_override=override)
    # Remove only the duplicate model label. Other requirements still gate independently.
    gaps = [g for g in data.get("missing_critical_requirements", []) if g.strip().casefold() != r["name"].strip().casefold()]
    data["missing_critical_requirements"] = gaps
    data.pop("cv_report", None)
    data.update(assessment(data))
    data.update(fit_metrics(row[2], data))
    data["requires_review"] = data["decision"] in ("review", "blocked")
    data["matched_requirements"] = [
        r["name"] for r in reqs if r["status"] in ("met", "equivalent") and not r.get("manual_override")
    ]
    data["summary"] = ", ".join(data["matched_requirements"]) or "Sin coincidencias verificadas"
    data["missing_keywords"] = data["blockers"]
    db.execute("UPDATE jobs SET llm_rationale_json=? WHERE id=?", (json.dumps(data), job_id))
    return {"decision": data["decision"]}
