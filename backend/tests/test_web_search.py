from datetime import date

import httpx
import respx
from app.agent.grader import grade_response
from app.agent.graph import FilingAgent
from app.agent.schemas import Citation, Claim, QueryResponse
from app.db.store import MemoryIndexStore
from app.indexing.models import RetrievedChunk
from app.retrieval.hybrid import HybridRetriever
from app.search.web import DDG_URL, WebSearchClient, WebSource
from tests.fakes import HashEmbedder, ScriptedChat
from tests.test_agentic import _index_chunk, _resolve_map


class FakeSearch:
    def __init__(self, sources: list[WebSource] | None = None) -> None:
        self.sources = sources or [
            WebSource(
                title="Apple supplier note",
                url="https://example.com/apple-supply",
                snippet="A news recap of Apple supplier commentary.",
            )
        ]
        self.calls = 0

    async def search(self, query: str, tickers: list[str] | None = None) -> list[WebSource]:
        self.calls += 1
        return self.sources


def _answered_chat() -> ScriptedChat:
    return ScriptedChat(
        [
            {
                "route": "narrative",
                "reason": "risk",
                "sections": ["item_1a"],
                "concepts": [],
                "compare_prior": False,
            },
            {
                "status": "answered",
                "answer": "Supply chain disruption could harm operations.",
                "claims": [
                    {
                        "text": "Supply chain disruption could harm operations.",
                        "citations": [
                            {
                                "excerpt": "Supply chain disruption and component shortages",
                                "accession_no": "0000320193-24-000123",
                                "section": "item_1a",
                                "source": "filing",
                            }
                        ],
                    }
                ],
            },
        ]
    )


async def test_disabled_web_search_returns_no_sources(settings) -> None:
    client = WebSearchClient(settings)
    assert settings.web_search_enabled is False
    assert await client.search("What supply chain risks does Apple disclose?", ["AAPL"]) == []


@respx.mock
async def test_duckduckgo_search_parses_result_snippets(settings) -> None:
    enabled = settings.model_copy(update={"web_search_enabled": True, "tavily_api_key": ""})
    html = """
    <html><body>
      <div class="result">
        <a class="result__a" href="https://example.com/apple">Apple suppliers</a>
        <a class="result__snippet">Apple discusses supplier concentration.</a>
      </div>
      <div class="result">
        <a class="result__a" href="javascript:alert(1)">Bad</a>
      </div>
    </body></html>
    """
    respx.post(DDG_URL).mock(return_value=httpx.Response(200, text=html))
    async with httpx.AsyncClient() as http:
        client = WebSearchClient(enabled, http)
        results = await client.search("Apple supply chain", ["AAPL"])
    assert len(results) == 1
    assert results[0].url == "https://example.com/apple"
    assert "supplier" in results[0].snippet.lower()


async def test_filing_answer_includes_web_sources_as_context(
    settings, edgar_client, cache, monkeypatch
) -> None:
    store = MemoryIndexStore()
    embedder = HashEmbedder()
    await _index_chunk(
        store,
        embedder,
        ticker="AAPL",
        cik="0000320193",
        accession_no="0000320193-24-000123",
        text="Supply chain disruption and component shortages could harm operations.",
    )
    _resolve_map(monkeypatch, edgar_client)
    chat = _answered_chat()
    search = FakeSearch()
    agent = FilingAgent(
        settings,
        edgar_client,
        cache,
        HybridRetriever(settings, store, embedder),
        chat,
        search=search,
    )
    result = await agent.aquery("AAPL", "What supply chain risks does Apple disclose?")
    assert result.status == "answered"
    assert search.calls == 1
    assert result.web_sources[0].url == "https://example.com/apple-supply"
    generate_user = chat.calls[1][1]
    assert "web_context" in generate_user
    assert "https://example.com/apple-supply" in generate_user
    assert result.citations[0].source == "filing"


async def test_web_search_toggle_skips_search(
    settings, edgar_client, cache, monkeypatch
) -> None:
    store = MemoryIndexStore()
    embedder = HashEmbedder()
    await _index_chunk(
        store,
        embedder,
        ticker="AAPL",
        cik="0000320193",
        accession_no="0000320193-24-000123",
        text="Supply chain disruption and component shortages could harm operations.",
    )
    _resolve_map(monkeypatch, edgar_client)
    search = FakeSearch()
    agent = FilingAgent(
        settings,
        edgar_client,
        cache,
        HybridRetriever(settings, store, embedder),
        _answered_chat(),
        search=search,
    )
    result = await agent.aquery(
        "AAPL",
        "What supply chain risks does Apple disclose?",
        web_search=False,
    )
    assert result.status == "answered"
    assert search.calls == 0
    assert result.web_sources == []


async def test_web_snippet_cannot_pass_as_filing_citation() -> None:
    chunk = RetrievedChunk(
        chunk_id="1",
        ticker="AAPL",
        cik="0000320193",
        form_type="10-K",
        filing_date=date(2024, 11, 1),
        accession_no="0000320193-24-000123",
        section="item_1a",
        text="Supply chain disruption and component shortages could harm operations.",
        char_start=0,
        char_end=68,
        rrf_score=0.2,
    )
    response = QueryResponse(
        status="answered",
        ticker="AAPL",
        tickers=["AAPL"],
        answer="A news site said suppliers are concentrated.",
        claims=[
            Claim(
                text="A news site said suppliers are concentrated.",
                citations=[
                    Citation(
                        ticker="AAPL",
                        cik="0000320193",
                        form_type="web",
                        accession_no="0000320193-24-000123",
                        section="item_1a",
                        excerpt="A news recap of Apple supplier commentary.",
                        source="filing",
                    )
                ],
            )
        ],
        web_sources=[
            {
                "title": "Apple supplier note",
                "url": "https://example.com/apple-supply",
                "snippet": "A news recap of Apple supplier commentary.",
            }
        ],
    )
    graded = grade_response(response, [chunk], [], 0.01, allowed_tickers=["AAPL"])
    assert graded.status == "abstain"
    assert graded.abstain_reason == "citation_failed"


async def test_stream_reports_web_search_stage(
    settings, edgar_client, cache, monkeypatch
) -> None:
    store = MemoryIndexStore()
    embedder = HashEmbedder()
    await _index_chunk(
        store,
        embedder,
        ticker="AAPL",
        cik="0000320193",
        accession_no="0000320193-24-000123",
        text="Supply chain disruption and component shortages could harm operations.",
    )
    _resolve_map(monkeypatch, edgar_client)
    agent = FilingAgent(
        settings,
        edgar_client,
        cache,
        HybridRetriever(settings, store, embedder),
        _answered_chat(),
        search=FakeSearch(),
    )
    events = [
        item
        async for item in agent.astream("AAPL", "What supply chain risks does Apple disclose?")
    ]
    search_events = [item for item in events if item["stage"] == "searching_web"]
    assert search_events
    assert search_events[0]["detail"]["sources"] == 1
    final = next(item for item in events if item["stage"] == "final")
    assert final["response"]["web_sources"][0]["url"] == "https://example.com/apple-supply"


def test_javascript_web_source_url_is_rejected() -> None:
    try:
        QueryResponse(
            status="chat",
            ticker="AAPL",
            web_sources=[{"title": "bad", "url": "javascript:alert(1)"}],
        )
    except Exception:
        return
    raise AssertionError("javascript URLs must be rejected")
