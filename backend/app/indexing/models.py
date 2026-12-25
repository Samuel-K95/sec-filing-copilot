from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

PARSER_VERSION = "2"


class ParsedSection(BaseModel):
    section: str
    text: str
    start: int
    end: int


class TextChunk(BaseModel):
    ticker: str
    cik: str
    form_type: str
    filing_date: date
    accession_no: str
    section: str
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    token_count: int


class IndexedFiling(BaseModel):
    accession_no: str
    ticker: str
    cik: str
    form_type: str
    filing_date: date
    primary_document: str
    content_sha256: str
    parser_version: str
    chunk_count: int
    skipped: bool = False
    warnings: list[str] = Field(default_factory=list)


class IndexResult(BaseModel):
    status: Literal["ok", "partial", "error"]
    filings: list[IndexedFiling] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    indexed_at: datetime | None = None


class RetrievedChunk(BaseModel):
    chunk_id: str
    ticker: str
    cik: str
    form_type: str
    filing_date: date
    accession_no: str
    section: str
    text: str
    char_start: int
    char_end: int
    dense_rank: int | None = None
    bm25_rank: int | None = None
    rrf_score: float
    dense_score: float | None = None
    bm25_score: float | None = None
