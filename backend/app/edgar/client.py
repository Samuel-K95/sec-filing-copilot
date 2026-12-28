import asyncio
import json
import logging
import random
from datetime import timedelta
from typing import Any

import httpx

from app.config import Settings
from app.edgar.cache import DiskCache
from app.edgar.models import CachedArtifact, CompanyIdentity, FilingRef
from app.edgar.rate_limiter import TokenBucketRateLimiter

logger = logging.getLogger(__name__)

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_nodash}/{document}"

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
TARGET_FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A"}


class EdgarError(RuntimeError):
    pass


class UnknownTickerError(EdgarError):
    pass


def normalize_cik(cik: str | int) -> str:
    return str(int(str(cik).strip())).zfill(10)


def accession_nodash(accession_no: str) -> str:
    return accession_no.replace("-", "")


class EdgarClient:
    def __init__(
        self,
        settings: Settings,
        cache: DiskCache,
        http: httpx.AsyncClient,
        limiter: TokenBucketRateLimiter,
    ) -> None:
        self.settings = settings
        self.cache = cache
        self.http = http
        self.limiter = limiter
        self._ticker_index: dict[str, CompanyIdentity] | None = None

    async def get_bytes(
        self,
        url: str,
        cache_key: str,
        ttl: timedelta,
    ) -> tuple[bytes, CachedArtifact]:
        cached = await asyncio.to_thread(self.cache.get, cache_key, ttl)
        if cached is not None:
            payload, artifact = cached
            logger.info("cache hit", extra={"url": url, "cache": "hit"})
            return payload, artifact

        payload, headers, status_code = await self._request(url)
        artifact = await asyncio.to_thread(
            self.cache.put,
            cache_key,
            payload,
            {
                "url": url,
                "status_code": status_code,
                "etag": headers.get("etag"),
                "content_type": headers.get("content-type"),
            },
        )
        logger.info("cache miss", extra={"url": url, "cache": "miss", "status_code": status_code})
        return payload, artifact

    async def get_json(
        self, url: str, cache_key: str, ttl: timedelta
    ) -> tuple[dict[str, Any], CachedArtifact]:
        payload, artifact = await self.get_bytes(url, cache_key, ttl)
        try:
            data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EdgarError(f"Invalid JSON from {url}") from exc
        if not isinstance(data, dict):
            raise EdgarError(f"Expected JSON object from {url}")
        return data, artifact

    async def resolve_company(self, ticker: str) -> CompanyIdentity:
        index = await self._load_ticker_index()
        identity = index.get(ticker.strip().upper())
        if identity is None:
            raise UnknownTickerError(f"Unknown ticker: {ticker}")
        return identity

    async def refresh_company(self, ticker: str) -> CompanyIdentity:
        self.cache.invalidate("sec/company_tickers.json")
        self._ticker_index = None
        identity = await self.resolve_company(ticker)
        cik = identity.cik
        self.cache.invalidate(f"sec/submissions/CIK{cik}.json")
        self.cache.invalidate(f"sec/companyfacts/CIK{cik}.json")
        self.cache.invalidate_prefix(f"sec/filings/{cik}")
        return identity

    async def get_submissions(self, cik: str) -> tuple[dict[str, Any], CachedArtifact]:
        cik = normalize_cik(cik)
        url = SUBMISSIONS_URL.format(cik=cik)
        return await self.get_json(
            url,
            f"sec/submissions/CIK{cik}.json",
            timedelta(seconds=self.settings.submissions_ttl_seconds),
        )

    async def get_company_facts(self, cik: str) -> tuple[dict[str, Any], CachedArtifact]:
        cik = normalize_cik(cik)
        url = COMPANY_FACTS_URL.format(cik=cik)
        return await self.get_json(
            url,
            f"sec/companyfacts/CIK{cik}.json",
            timedelta(seconds=self.settings.company_facts_ttl_seconds),
        )

    async def get_filing_document(
        self, cik: str, accession_no: str, primary_document: str
    ) -> tuple[bytes, CachedArtifact]:
        cik = normalize_cik(cik)
        url = FILING_URL.format(
            cik_int=int(cik),
            accession_nodash=accession_nodash(accession_no),
            document=primary_document,
        )
        key = f"sec/filings/{cik}/{accession_nodash(accession_no)}/{primary_document}"
        return await self.get_bytes(
            url,
            key,
            timedelta(seconds=self.settings.filing_document_ttl_seconds),
        )

    def select_filings(self, ticker: str, cik: str, submissions: dict[str, Any]) -> list[FilingRef]:
        recent = submissions.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        documents = recent.get("primaryDocument", [])
        descriptions = recent.get("primaryDocDescription", [])
        rows: list[FilingRef] = []
        for index, form in enumerate(forms):
            if form not in TARGET_FORMS:
                continue
            document = documents[index] if index < len(documents) else ""
            if not document:
                continue
            rows.append(
                FilingRef(
                    ticker=ticker,
                    cik=normalize_cik(cik),
                    form_type=form,
                    filing_date=dates[index],
                    accession_no=accessions[index],
                    primary_document=document,
                    description=descriptions[index] if index < len(descriptions) else None,
                )
            )
        tens_k = [row for row in rows if row.form_type.startswith("10-K")]
        tens_q = [row for row in rows if row.form_type.startswith("10-Q")]
        tens_k = tens_k[: self.settings.max_10k_filings]
        tens_q = tens_q[: self.settings.max_10q_filings]
        selected = tens_k + tens_q
        selected.sort(key=lambda item: item.filing_date, reverse=True)
        return selected

    async def _load_ticker_index(self) -> dict[str, CompanyIdentity]:
        if self._ticker_index is not None:
            return self._ticker_index
        data, _ = await self.get_json(
            TICKER_MAP_URL,
            "sec/company_tickers.json",
            timedelta(seconds=self.settings.ticker_map_ttl_seconds),
        )
        index: dict[str, CompanyIdentity] = {}
        for entry in data.values():
            if not isinstance(entry, dict):
                continue
            ticker = str(entry.get("ticker", "")).upper()
            cik = entry.get("cik_str")
            name = str(entry.get("title", "")).strip()
            if ticker and cik is not None:
                index[ticker] = CompanyIdentity(ticker=ticker, cik=normalize_cik(cik), name=name)
        self._ticker_index = index
        return index

    async def _request(self, url: str) -> tuple[bytes, httpx.Headers, int]:
        last_error: Exception | None = None
        for attempt in range(1, self.settings.sec_max_retries + 1):
            await self.limiter.acquire()
            try:
                response = await self.http.get(url)
            except httpx.HTTPError as exc:
                last_error = exc
                await self._backoff(attempt, None)
                continue

            if response.status_code == 403:
                raise EdgarError(
                    "SEC returned 403. Confirm SEC_USER_AGENT includes a real contact email."
                )
            if response.status_code in RETRYABLE_STATUS:
                last_error = EdgarError(f"SEC {response.status_code} for {url}")
                retry_after = response.headers.get("Retry-After")
                await self._backoff(attempt, retry_after)
                continue
            if response.status_code >= 400:
                raise EdgarError(f"SEC {response.status_code} for {url}")
            return response.content, response.headers, response.status_code

        raise EdgarError(f"SEC request failed after retries: {url}") from last_error

    async def _backoff(self, attempt: int, retry_after: str | None) -> None:
        if retry_after:
            try:
                delay = float(retry_after)
            except ValueError:
                delay = min(2 ** attempt, 16)
        else:
            delay = min(2 ** attempt, 16) + random.uniform(0, 0.25)
        logger.warning("retrying SEC request after %.2fs", delay)
        await asyncio.sleep(delay)
