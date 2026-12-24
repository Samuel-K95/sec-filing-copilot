from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class CompanyIdentity(BaseModel):
    ticker: str
    cik: str
    name: str


class FilingRef(BaseModel):
    ticker: str
    cik: str
    form_type: str
    filing_date: date
    accession_no: str
    primary_document: str
    description: str | None = None


class CachedArtifact(BaseModel):
    key: str
    path: str
    sha256: str
    fetched_at: datetime
    cache_hit: bool
    bytes: int


class IngestedCompany(BaseModel):
    identity: CompanyIdentity
    submissions: CachedArtifact
    company_facts: CachedArtifact
    filings: list[FilingRef]
    documents: list[CachedArtifact]


class IngestResult(BaseModel):
    status: Literal["ok", "partial", "error"]
    companies: list[IngestedCompany] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
