from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from app.config import Settings, get_settings
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.edgar.rate_limiter import TokenBucketRateLimiter
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("SEC_USER_AGENT", "RiskIntelligenceCopilot/test (test@example.com)")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("SEC_MAX_REQUESTS_PER_SECOND", "8")
    monkeypatch.setenv("INDEX_BACKEND", "memory")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("EVAL_RESULTS_DIR", str(tmp_path / "evals"))
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret")
    monkeypatch.setenv("INDEX_BACKEND", "memory")
    monkeypatch.setenv("REDIS_URL", "memory")
    get_settings.cache_clear()
    loaded = Settings(
        sec_user_agent="RiskIntelligenceCopilot/test (test@example.com)",
        cache_dir=tmp_path / "cache",
        sec_max_requests_per_second=8,
        sec_max_retries=3,
        index_backend="memory",
        redis_url="memory",
        openai_api_key="test-key",
        embedding_dim=32,
        chunk_size_tokens=100,
        chunk_overlap_tokens=10,
        eval_results_dir=tmp_path / "evals",
        session_secret="test-session-secret",
        web_search_enabled=False,
    )
    yield loaded
    get_settings.cache_clear()


@pytest.fixture
def cache(settings: Settings) -> DiskCache:
    return DiskCache(settings.cache_dir)


@pytest.fixture
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


@pytest.fixture
def edgar_client(
    settings: Settings, cache: DiskCache, http_client: httpx.AsyncClient
) -> EdgarClient:
    limiter = TokenBucketRateLimiter(rate_per_second=1000)
    return EdgarClient(settings, cache, http_client, limiter)


@pytest.fixture
def ingest_service(
    settings: Settings, edgar_client: EdgarClient, cache: DiskCache
) -> IngestService:
    return IngestService(settings, edgar_client, cache)


@pytest.fixture
def api_client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("SEC_USER_AGENT", settings.sec_user_agent)
    monkeypatch.setenv("CACHE_DIR", str(settings.cache_dir))
    monkeypatch.setenv("INDEX_BACKEND", "memory")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("EVAL_RESULTS_DIR", str(settings.cache_dir.parent / "evals"))
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret")
    monkeypatch.setenv("REDIS_URL", "memory")
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()


TICKER_MAP = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"},
}

SUBMISSIONS = {
    "cik": "0000320193",
    "name": "Apple Inc.",
    "tickers": ["AAPL"],
    "filings": {
        "recent": {
            "accessionNumber": [
                "0000320193-24-000123",
                "0000320193-24-000081",
                "0000320193-23-000106",
                "0000320193-23-000077",
            ],
            "filingDate": ["2024-11-01", "2024-08-02", "2023-11-03", "2023-08-04"],
            "form": ["10-K", "10-Q", "8-K", "10-Q"],
            "primaryDocument": ["aapl-10k.htm", "aapl-10q.htm", "aapl-8k.htm", "aapl-10q-2023.htm"],
            "primaryDocDescription": ["10-K", "10-Q", "8-K", "10-Q"],
        }
    },
}

COMPANY_FACTS = {"cik": 320193, "entityName": "Apple Inc.", "facts": {"us-gaap": {}}}
