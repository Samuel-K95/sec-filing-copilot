from datetime import date

import httpx
from app.agent.graph import FilingAgent
from app.agent.schemas import Citation, Claim, QueryResponse
from app.agent.service import QueryService
from app.cache.backend import MemoryCacheBackend
from app.cache.semantic import RedisSemanticCache
from app.chat.cached_store import CachedChatStore
from app.chat.store import MemoryChatStore
from app.config import Settings
from app.db.store import MemoryIndexStore
from app.retrieval.hybrid import HybridRetriever
from app.telemetry.tracer import Tracer
from tests.fakes import HashEmbedder, ScriptedChat


class CountingEmbedder(HashEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return await super().embed(texts)


async def test_redis_semantic_cache_exact_and_near_duplicate(settings: Settings) -> None:
    cache = RedisSemanticCache(settings, MemoryCacheBackend())
    response = _answered()
    await cache.store("AAPL", "What supply chain risks does Apple disclose?", [1.0, 0.0], response)
    exact = await cache.lookup_exact("AAPL", "  What supply chain risks does Apple disclose? ")
    near = await cache.lookup("AAPL", [0.999, 0.001])
    miss = await cache.lookup_exact("NVDA", "What supply chain risks does Apple disclose?")
    assert exact is not None
    assert exact.cache_hit is True
    assert near is not None
    assert miss is None


async def test_query_service_exact_cache_skips_embedding(
    settings: Settings, edgar_client, cache
) -> None:
    store = MemoryIndexStore()
    embedder = CountingEmbedder()
    agent = FilingAgent(
        settings, edgar_client, cache, HybridRetriever(settings, store, embedder), ScriptedChat([])
    )
    tracer = Tracer(settings, httpx.AsyncClient())
    service = QueryService(
        settings,
        agent,
        embedder,
        RedisSemanticCache(settings, MemoryCacheBackend()),
        tracer,
    )
    first = await service.aquery("AAPL", "Will AAPL close above 300 next Friday?")
    calls_after_first = embedder.calls
    second = await service.aquery("AAPL", "Will AAPL close above 300 next Friday?")
    assert first.status == "abstain"
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert embedder.calls == calls_after_first
    await tracer.http.aclose()


async def test_cached_chat_store_reuses_history(settings: Settings) -> None:
    inner = MemoryChatStore()
    store = CachedChatStore(inner, MemoryCacheBackend(), settings)
    thread = await store.create_thread("user-1", "NVIDIA supply", "NVDA")
    await store.add_message(thread.id, "user", "What does MD&A say about supply constraints?")
    await store.add_message(thread.id, "assistant", "NVIDIA continues to face supply constraints.")
    primed = await store.list_messages(thread.id)
    inner.messages[thread.id] = []
    cached = await store.list_messages(thread.id)
    assert [item.content for item in primed] == [item.content for item in cached]
    threads = await store.list_threads("user-1")
    assert [item.content for item in cached] == [
        "What does MD&A say about supply constraints?",
        "NVIDIA continues to face supply constraints.",
    ]
    assert threads[0].id == thread.id
    inner.messages[thread.id] = list(cached)
    await store.add_message(thread.id, "user", "And capacity commitments?")
    refreshed = await store.list_messages(thread.id)
    assert refreshed[-1].content == "And capacity commitments?"
    assert len(refreshed) == 3


def _answered() -> QueryResponse:
    excerpt = "Supply chain disruption could harm operations."
    return QueryResponse(
        status="answered",
        ticker="AAPL",
        answer=excerpt,
        claims=[
            Claim(
                text=excerpt,
                citations=[
                    Citation(
                        ticker="AAPL",
                        cik="0000320193",
                        form_type="10-K",
                        filing_date=date(2024, 11, 1),
                        excerpt=excerpt,
                    )
                ],
            )
        ],
    )
