from datetime import date

import pytest
from app.db.store import MemoryIndexStore
from app.edgar.models import FilingRef
from app.indexing.indexer import IndexService
from app.retrieval.hybrid import HybridRetriever
from tests.fakes import HashEmbedder
from tests.test_sections import TEN_K_HTML


@pytest.mark.asyncio
async def test_index_and_retrieve_and_idempotent_reindex(settings, edgar_client, cache) -> None:
    filing = FilingRef(
        ticker="AAPL",
        cik="0000320193",
        form_type="10-K",
        filing_date=date(2024, 11, 1),
        accession_no="0000320193-24-000123",
        primary_document="aapl-10k.htm",
    )
    cache.put(
        "sec/filings/0000320193/000032019324000123/aapl-10k.htm",
        TEN_K_HTML.encode(),
    )
    store = MemoryIndexStore()
    embedder = HashEmbedder()
    service = IndexService(settings, edgar_client, cache, store, embedder)
    first = await service.index_filing(filing)
    assert first.skipped is False
    assert first.chunk_count > 0
    second = await service.index_filing(filing)
    assert second.skipped is True

    retriever = HybridRetriever(settings, store, embedder)
    hits = await retriever.retrieve("supply chain disruption", "AAPL", sections=["item_1a"])
    assert hits
    assert all(hit.ticker == "AAPL" for hit in hits)
    assert all(hit.section == "item_1a" for hit in hits)
    assert hits[0].accession_no == filing.accession_no
