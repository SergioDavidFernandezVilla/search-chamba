"""Manual requirement decisions are local and tied to one analysis revision."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool

from .assessment import Requirement, assessment, audit, fit_metrics, outdated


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


def resolve(db, job_id, change, verified, profile_revision=None, profile=None):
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
    status = change.decision
    if r["kind"] == "mandatory" and change.decision == "met":
        key = change.evidence_id.strip()
        if key and key not in verified:
            raise HTTPException(
                422,
                detail={
                    "code": "invalid_evidence",
                    "message": "El logro no existe, no está verificado o pertenece a un proyecto confidencial.",
                },
            )
        ids = [key] if key else []
        rows = [
            Requirement.model_validate(
                {**{"explanation": "", "evidence_ids": []}, **{k: row[k] for k in Requirement.model_fields if k in row}}
            )
            for row in reqs
        ]
        rows[change.index] = rows[change.index].model_copy(update={"status": "met", "evidence_ids": ids})
        # The saved citation was verified against this content hash. Reuse the
        # automatic audit, including structured education and employment fields.
        checked = audit(rows, [r["quote"]], verified, profile)[change.index]
        confirmed = checked["status"] in ("met", "equivalent")
        if not key and not (confirmed and checked.get("evidence_relation") in ("education", "employment")):
            raise HTTPException(
                422,
                detail={
                    "code": "invalid_evidence",
                    "message": "Selecciona un logro verificado o acredita Educación/Experiencia del perfil.",
                },
            )
        if confirmed:
            ids = checked["evidence_ids"]
            status = checked["status"]
            r.update({k: v for k, v in checked.items() if k not in ("status", "evidence_ids")})
        else:
            r["evidence_relation"] = checked.get("evidence_relation", "unsupported")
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
    r.update(status=status, evidence_ids=ids, reviewed_at=when, manual_override=override)
    # Remove only the duplicate model label. Other requirements still gate independently.
    gaps = [g for g in data.get("missing_critical_requirements", []) if g.strip().casefold() != r["name"].strip().casefold()]
    data["missing_critical_requirements"] = gaps
    data.pop("cv_report", None)
    data.update(assessment(data))
    data.update(fit_metrics(row[2], data))
    data["requires_review"] = data["decision"] in ("review", "blocked")
    data["matched_requirements"] = [r["name"] for r in reqs if r["status"] in ("met", "equivalent") and not r.get("manual_override")]
    data["summary"] = ", ".join(data["matched_requirements"]) or "Sin coincidencias verificadas"
    data["missing_keywords"] = data["blockers"]
    db.execute("UPDATE jobs SET llm_rationale_json=? WHERE id=?", (json.dumps(data), job_id))
    return {"decision": data["decision"]}
