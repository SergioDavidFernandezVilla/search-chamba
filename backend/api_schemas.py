from typing import Literal

from pydantic import BaseModel, Field


class Decision(BaseModel):
    status: Literal["submitted", "skipped"]
    notes: str = Field(max_length=5000)


class Recovery(BaseModel):
    content_hash: str
    reason: str


class Check(BaseModel):
    action: Literal["check", "closed", "expired"] = "check"


class Approval(BaseModel):
    revision: str
    confirmed: Literal[True]


class SentCV(BaseModel):
    format: Literal["pdf", "docx"]


class KeywordOverride(BaseModel):
    term: str = Field(min_length=1, max_length=100)
    kind: Literal["mandatory", "preferred", "ignored", "reset"]
