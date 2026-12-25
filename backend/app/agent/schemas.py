from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

AbstainReason = Literal[
    "insufficient_evidence",
    "unsupported_question",
    "numeric_fact_missing",
    "citation_failed",
    "out_of_scope",
]


class Citation(BaseModel):
    ticker: str
    cik: str
    form_type: str
    filing_date: date | None = None
    accession_no: str | None = None
    section: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    excerpt: str
    source: Literal["filing", "xbrl"] = "filing"
    concept: str | None = None
    unit: str | None = None
    period_end: date | None = None
    value: float | None = None


class Claim(BaseModel):
    text: str
    citations: list[Citation] = Field(min_length=1)


class QueryRequest(BaseModel):
    ticker: str
    question: str = Field(min_length=3, max_length=2000)


class QueryResponse(BaseModel):
    status: Literal["answered", "abstain"]
    ticker: str
    answer: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    abstain_reason: AbstainReason | None = None
    citations: list[Citation] = Field(default_factory=list)


class RouteDecision(BaseModel):
    route: Literal["narrative", "numeric", "mixed", "unsupported"]
    reason: str = ""
    sections: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    compare_prior: bool = False
