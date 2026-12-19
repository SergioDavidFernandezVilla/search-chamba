from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Decision(_StrictBody):
    status: Literal["submitted", "skipped"]
    notes: str = Field(max_length=5000)


class Recovery(_StrictBody):
    content_hash: str = Field(max_length=128)
    reason: str = Field(max_length=200)


class Check(_StrictBody):
    action: Literal["check", "closed", "expired"] = "check"


class Approval(_StrictBody):
    revision: str = Field(max_length=128)
    confirmed: Literal[True]


class SentCV(_StrictBody):
    format: Literal["pdf", "docx"]


class KeywordOverride(_StrictBody):
    term: str = Field(min_length=1, max_length=100)
    kind: Literal["mandatory", "preferred", "ignored", "reset"]


class ActivityState(BaseModel):
    running: bool
    browser: int | None
    logs: list[str]
    error: str | None


class TaskRun(BaseModel):
    id: int
    kind: str
    job_id: int | None
    started_at: str
    finished_at: str | None
    status: str
    error: str | None
    logs: list[str]


class BlockedCompany(BaseModel):
    blocked: str


class FavoriteStatus(BaseModel):
    changed: bool
    saved: bool
