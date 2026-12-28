from datetime import UTC, datetime

from app.agent.schemas import QueryResponse
from app.cache.semantic import CacheEntry, MemorySemanticCache, cosine_similarity
from app.config import Settings


def test_cosine_similarity_identical_vectors() -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0


async def test_memory_cache_hits_near_duplicate(settings: Settings) -> None:
    cache = MemorySemanticCache(settings)
    response = QueryResponse(status="abstain", ticker="AAPL", abstain_reason="out_of_scope")
    await cache.store("AAPL", "Will AAPL close above 300 next Friday?", [1.0, 0.0], response)
    hit = await cache.lookup("AAPL", [0.999, 0.001])
    miss = await cache.lookup("NVDA", [1.0, 0.0])
    assert hit is not None
    assert hit.cache_hit is True
    assert miss is None
    await cache.invalidate("AAPL")
    assert await cache.lookup("AAPL", [1.0, 0.0]) is None


async def test_memory_cache_skips_insufficient_evidence(settings: Settings) -> None:
    cache = MemorySemanticCache(settings)
    response = QueryResponse(
        status="abstain",
        ticker="NVDA",
        abstain_reason="insufficient_evidence",
    )
    await cache.store(
        "NVDA",
        "What does NVIDIA latest 10-Q MD&A say about supply constraints?",
        [1.0, 0.0],
        response,
    )
    assert cache.entries == []
    cache.entries.append(
        CacheEntry(
            ticker="NVDA",
            question="What does NVIDIA latest 10-Q MD&A say about supply constraints?",
            embedding=[1.0, 0.0],
            response=response,
            created_at=datetime.now(UTC),
        )
    )
    assert await cache.lookup("NVDA", [1.0, 0.0]) is None
