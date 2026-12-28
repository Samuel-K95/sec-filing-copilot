from __future__ import annotations

import logging
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger(__name__)

TAVILY_URL = "https://api.tavily.com/search"
DDG_URL = "https://html.duckduckgo.com/html/"
MAX_RESULTS = 5
MAX_SNIPPET = 400


class WebSource(BaseModel):
    title: str
    url: str
    snippet: str = ""
    source: str = "web"


class WebSearchClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.http = http
        self._owns_http = http is None

    async def search(self, query: str, tickers: list[str] | None = None) -> list[WebSource]:
        if not self.settings.web_search_enabled:
            return []
        cleaned = " ".join((query or "").split())
        if not cleaned:
            return []
        companies = " ".join(tickers or [])
        search_query = f"{cleaned} {companies} SEC filing".strip()
        try:
            if self.settings.tavily_api_key.strip():
                results = await self._tavily(search_query)
            else:
                results = await self._duckduckgo(search_query)
        except Exception:
            logger.warning("web search failed", exc_info=True)
            return []
        return results[:MAX_RESULTS]

    async def _client(self) -> httpx.AsyncClient:
        if self.http is None:
            self.http = httpx.AsyncClient(timeout=8.0, follow_redirects=True)
        return self.http

    async def _tavily(self, query: str) -> list[WebSource]:
        client = await self._client()
        response = await client.post(
            TAVILY_URL,
            json={
                "api_key": self.settings.tavily_api_key.strip(),
                "query": query,
                "max_results": MAX_RESULTS,
                "search_depth": "basic",
                "include_answer": False,
            },
        )
        response.raise_for_status()
        payload = response.json()
        sources: list[WebSource] = []
        for item in payload.get("results") or []:
            source = _source_from_parts(
                title=item.get("title"),
                url=item.get("url"),
                snippet=item.get("content") or item.get("snippet"),
            )
            if source is not None:
                sources.append(source)
        return sources

    async def _duckduckgo(self, query: str) -> list[WebSource]:
        client = await self._client()
        response = await client.post(
            DDG_URL,
            data={"q": query},
            headers={"User-Agent": "RiskIntelligenceCopilot/0.1 (filing-research)"},
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "lxml")
        sources: list[WebSource] = []
        for result in soup.select(".result"):
            link = result.select_one("a.result__a")
            snippet = result.select_one(".result__snippet")
            if link is None:
                continue
            source = _source_from_parts(
                title=link.get_text(" ", strip=True),
                url=_unwrap_ddg_url(str(link.get("href") or "")),
                snippet=snippet.get_text(" ", strip=True) if snippet else "",
            )
            if source is not None:
                sources.append(source)
            if len(sources) >= MAX_RESULTS:
                break
        return sources

    async def aclose(self) -> None:
        if self._owns_http and self.http is not None:
            await self.http.aclose()
            self.http = None


def _source_from_parts(title: Any, url: Any, snippet: Any) -> WebSource | None:
    href = str(url or "").strip()
    if not _allowed_url(href):
        return None
    text = " ".join(str(snippet or "").split())[:MAX_SNIPPET]
    label = " ".join(str(title or href).split())[:180] or href
    return WebSource(title=label, url=href, snippet=text)


def _allowed_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _unwrap_ddg_url(url: str) -> str:
    parsed = urlparse(url)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        target = parse_qs(parsed.query).get("uddg", [""])[0]
        return unquote(target) or url
    return url


def sources_payload(sources: list[WebSource] | list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for item in sources:
        if isinstance(item, WebSource):
            payload.append(item.model_dump())
        elif isinstance(item, dict) and item.get("url"):
            payload.append(
                {
                    "title": str(item.get("title") or item["url"]),
                    "url": str(item["url"]),
                    "snippet": str(item.get("snippet") or ""),
                    "source": "web",
                }
            )
    return payload
