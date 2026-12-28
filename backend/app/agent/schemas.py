from datetime import date
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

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
    web_search: bool = True


class WebSource(BaseModel):
    title: str
    url: str
    snippet: str = ""
    source: Literal["web"] = "web"

    @field_validator("url")
    @classmethod
    def http_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("web source url must be http or https")
        return value


class QueryResponse(BaseModel):
    status: Literal["answered", "abstain", "chat"]
    ticker: str
    tickers: list[str] = Field(default_factory=list)
    answer: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    abstain_reason: AbstainReason | None = None
    citations: list[Citation] = Field(default_factory=list)
    web_sources: list[WebSource] = Field(default_factory=list)
    cache_hit: bool = False
    latency_ms: float | None = None
    ttft_ms: float | None = None
    trace_id: str | None = None
    partial: bool = False
    research_memory: dict[str, Any] = Field(default_factory=dict, exclude=True)

    def public_dump(self) -> dict[str, Any]:
        payload = self.model_dump(mode="json")
        payload.pop("research_memory", None)
        return payload


class RouteDecision(BaseModel):
    route: Literal["narrative", "numeric", "mixed", "unsupported"]
    reason: str = ""
    sections: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    compare_prior: bool = False
