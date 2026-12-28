from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agent.xbrl import resolve_concepts

MAX_COMPARISON_TICKERS = 4
MAX_RETRIEVAL_ATTEMPTS = 2
MAX_GENERATE_RETRIES = 1
RESEARCH_CONCURRENCY = 4
ALL_SCOPE = "ALL"

COMPANY_ALIASES = {
    "APPLE": "AAPL",
    "NVIDIA": "NVDA",
    "MICROSOFT": "MSFT",
    "JPMORGAN": "JPM",
    "JP MORGAN": "JPM",
    "JPMORGAN CHASE": "JPM",
}
KNOWN_TICKERS = ("AAPL", "NVDA", "MSFT", "JPM")
TICKER_RE = re.compile(r"\b(" + "|".join(KNOWN_TICKERS) + r")\b", re.I)
COMPARE_RE = re.compile(
    r"\b(compare|comparison|versus|vs\.?|against|between|relative to)\b",
    re.I,
)
NARRATIVE_HINT_RE = re.compile(
    r"\b(risk|md&a|mda|item\s*1a|item\s*7|item\s*2|supply|liquidity|disclose)\b",
    re.I,
)
YOY_RE = re.compile(
    r"\b(year[- ]over[- ]year|yoy|versus the prior|compared with last|changed)\b",
    re.I,
)


class ResearchJob(BaseModel):
    id: str
    kind: Literal["narrative", "numeric"]
    query: str
    sections: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    compare_prior: bool = False


def is_all_scope(ticker: str | None) -> bool:
    return str(ticker or "").strip().upper() == ALL_SCOPE


def session_tickers(primary: str, universe: list[str] | None = None) -> list[str]:
    if is_all_scope(primary):
        tickers = [item.upper() for item in (universe or list(KNOWN_TICKERS)) if item]
        return tickers[:MAX_COMPARISON_TICKERS] or list(KNOWN_TICKERS)
    return [primary.upper()]


def detect_tickers(
    question: str, primary: str, universe: list[str] | None = None
) -> list[str]:
    del question
    return session_tickers(primary, universe)


def decompose_jobs(
    question: str,
    *,
    route: str,
    sections: list[str],
    concepts: list[str],
    compare_prior: bool,
) -> list[dict[str, Any]]:
    resolved = resolve_concepts(question, concepts) or resolve_concepts(question)
    prior = compare_prior or bool(YOY_RE.search(question))
    mixed = route == "mixed" or (bool(resolved) and bool(NARRATIVE_HINT_RE.search(question)))
    jobs: list[ResearchJob] = []
    if route == "numeric" and not mixed:
        jobs.append(
            ResearchJob(
                id="numeric-1",
                kind="numeric",
                query=question,
                concepts=resolved or ["revenue"],
                compare_prior=prior,
            )
        )
    elif mixed:
        jobs.append(
            ResearchJob(
                id="narrative-1",
                kind="narrative",
                query=question,
                sections=sections,
                compare_prior=prior,
            )
        )
        jobs.append(
            ResearchJob(
                id="numeric-1",
                kind="numeric",
                query=question,
                concepts=resolved or ["revenue"],
                compare_prior=prior,
            )
        )
    else:
        jobs.append(
            ResearchJob(
                id="narrative-1",
                kind="narrative",
                query=question,
                sections=sections,
                compare_prior=prior,
            )
        )
    return [job.model_dump() for job in jobs]


def job_signature(jobs: list[dict[str, Any]], tickers: list[str]) -> str:
    parts = [
        (
            f"{job.get('kind')}:"
            f"{','.join(job.get('sections') or [])}:"
            f"{','.join(job.get('concepts') or [])}"
        )
        for job in jobs
    ]
    return "|".join(sorted(tickers)) + "#" + ";".join(parts)


def rewrite_retrieval_query(query: str, sections: list[str]) -> str:
    labels = {
        "item_1a": "Item 1A risk factors",
        "item_1": "Item 1 business",
        "item_2": "Item 2 MD&A",
        "item_7": "Item 7 MD&A",
        "item_8": "Item 8 financial statements",
    }
    extra = " ".join(labels.get(section, section) for section in sections)
    return f"{query} {extra}".strip()
