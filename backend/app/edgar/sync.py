from typing import Literal

from pydantic import BaseModel, Field

from app.cache.semantic import SemanticCache
from app.config import Settings
from app.db.store import IndexStore
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.edgar.models import IngestResult
from app.indexing.indexer import IndexService
from app.indexing.models import IndexResult


class SyncResult(BaseModel):
    status: Literal["ok", "partial", "error"]
    tickers: list[str] = Field(default_factory=list)
    ingest: IngestResult
    index: IndexResult


class SyncService:
    def __init__(
        self,
        settings: Settings,
        client: EdgarClient,
        ingest: IngestService,
        index: IndexService,
        store: IndexStore,
        semantic_cache: SemanticCache | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.ingest = ingest
        self.index = index
        self.store = store
        self.semantic_cache = semantic_cache

    async def resolve_targets(self, tickers: list[str] | None = None) -> list[str]:
        if tickers:
            return [ticker.strip().upper() for ticker in tickers if ticker.strip()]
        indexed = await self.store.list_tickers()
        ordered: list[str] = []
        for ticker in [*self.settings.seed_ticker_list, *indexed]:
            value = ticker.strip().upper()
            if value and value not in ordered:
                ordered.append(value)
        return ordered

    async def sync_tickers(self, tickers: list[str] | None = None) -> SyncResult:
        targets = await self.resolve_targets(tickers)
        for ticker in targets:
            await self.client.refresh_company(ticker)
        ingest = await self.ingest.ingest_tickers(targets)
        index = await self.index.index_tickers(targets)
        if self.semantic_cache is not None:
            for ticker in targets:
                await self.semantic_cache.invalidate(ticker)
            await self.semantic_cache.invalidate("ALL")
        if ingest.status == "error" or index.status == "error":
            status: Literal["ok", "partial", "error"] = "error"
        elif ingest.status == "partial" or index.status == "partial":
            status = "partial"
        else:
            status = "ok"
        return SyncResult(status=status, tickers=targets, ingest=ingest, index=index)
