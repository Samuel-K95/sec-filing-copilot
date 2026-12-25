from datetime import date

from app.db.store import MemoryIndexStore, StoredChunk, StoredFiling, fuse_chunks
from app.retrieval.bm25 import bm25_rank
from app.retrieval.rrf import reciprocal_rank_fusion
from tests.fakes import HashEmbedder


def test_rrf_prefers_chunk_ranked_well_in_both_lists() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "c", "a"]], k=60)
    assert fused[0][0] == "b"


def test_bm25_ranks_exact_term_higher() -> None:
    ranked = bm25_rank(
        "supply chain",
        [("a", "supply chain disruption risk"), ("b", "cash and cash equivalents")],
    )
    assert ranked[0][0] == "a"


async def test_memory_search_filters_ticker_and_returns_metadata() -> None:
    store = MemoryIndexStore()
    embedder = HashEmbedder()
    await _add_chunk(
        store, embedder, "AAPL", "0001", "supply chain disruption could harm iphone sales"
    )
    await _add_chunk(
        store, embedder, "NVDA", "0002", "supply chain constraints for advanced packaging"
    )
    query_vec = (await embedder.embed(["supply chain risk"]))[0]
    hits = await store.search("supply chain risk", query_vec, "AAPL", top_k=5)
    assert hits
    assert all(hit.ticker == "AAPL" for hit in hits)
    assert hits[0].accession_no == "0001"
    assert hits[0].section == "item_1a"


async def test_fuse_chunks_includes_rrf_score() -> None:
    embedder = HashEmbedder()
    vector = (await embedder.embed(["risk"]))[0]
    chunk = StoredChunk(
        chunk_id="1",
        ticker="AAPL",
        cik="0000320193",
        form_type="10-K",
        filing_date=date(2024, 11, 1),
        accession_no="0001",
        section="item_1a",
        chunk_index=0,
        text="risk factors include supply chain",
        char_start=0,
        char_end=32,
        token_count=5,
        embedding=vector,
    )
    hits = fuse_chunks([chunk], "risk", vector, top_k=1, rrf_k=60)
    assert hits[0].rrf_score > 0


async def _add_chunk(
    store: MemoryIndexStore, embedder: HashEmbedder, ticker: str, accession: str, text: str
) -> None:
    vector = (await embedder.embed([text]))[0]
    await store.replace_filing(
        StoredFiling(
            accession_no=accession,
            ticker=ticker,
            cik="0000000001",
            form_type="10-K",
            filing_date=date(2024, 11, 1),
            primary_document="doc.htm",
            content_sha256="abc",
            parser_version="1",
            normalized_text=text,
        ),
        [
            StoredChunk(
                chunk_id=accession,
                ticker=ticker,
                cik="0000000001",
                form_type="10-K",
                filing_date=date(2024, 11, 1),
                accession_no=accession,
                section="item_1a",
                chunk_index=0,
                text=text,
                char_start=0,
                char_end=len(text),
                token_count=len(text.split()),
                embedding=vector,
            )
        ],
    )
