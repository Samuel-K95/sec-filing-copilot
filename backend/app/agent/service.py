import time
from collections.abc import AsyncIterator
from typing import Any

from app.agent.graph import FilingAgent
from app.agent.memory import memory_fingerprint, parse_memory
from app.agent.plan import detect_tickers
from app.agent.schemas import QueryResponse
from app.cache.semantic import SemanticCache
from app.config import Settings
from app.guardrails import inspect_prompt
from app.llm.client import SupportsEmbed
from app.telemetry.tracer import Tracer, TraceRecord
from app.telemetry.usage import track_usage


class QueryService:
    def __init__(
        self,
        settings: Settings,
        agent: FilingAgent,
        embeddings: SupportsEmbed,
        cache: SemanticCache,
        tracer: Tracer,
    ) -> None:
        self.settings = settings
        self.agent = agent
        self.embeddings = embeddings
        self.cache = cache
        self.tracer = tracer

    async def aquery(
        self,
        ticker: str,
        question: str,
        memory: dict[str, Any] | None = None,
        web_search: bool = True,
    ) -> QueryResponse:
        started = time.perf_counter()
        guarded = inspect_prompt(question, ticker)
        ticker = guarded.cleaned_ticker or ticker.upper()
        question = guarded.cleaned_text or question
        trace = self.tracer.start(ticker, question)
        self.agent.tracer = self.tracer
        self.agent.active_trace = trace
        with track_usage() as usage:
            try:
                if guarded.action == "reject":
                    rejected = QueryResponse(
                        status="abstain",
                        ticker=ticker,
                        abstain_reason="unsupported_question",
                    )
                    return await self._complete(
                        trace,
                        rejected,
                        started=started,
                        ttft_ms=(time.perf_counter() - started) * 1000,
                        usage=usage,
                        cache_hit=False,
                    )
                cached = await self._lookup_cache(
                    ticker, question, trace, memory, web_search=web_search
                )
                if cached is not None:
                    return await self._complete(
                        trace,
                        cached,
                        started=started,
                        ttft_ms=(time.perf_counter() - started) * 1000,
                        usage=usage,
                        cache_hit=True,
                    )
                response = await self.agent.aquery(
                    ticker, question, memory=memory, web_search=web_search
                )
                await self._store_cache(
                    ticker, question, response, trace, memory, web_search=web_search
                )
                return await self._complete(
                    trace,
                    response,
                    started=started,
                    ttft_ms=(time.perf_counter() - started) * 1000,
                    usage=usage,
                    cache_hit=False,
                )
            except Exception:
                await self._fail(trace, started, usage)
                raise
            finally:
                self.agent.active_trace = None

    async def astream(
        self,
        ticker: str,
        question: str,
        memory: dict[str, Any] | None = None,
        web_search: bool = True,
    ) -> AsyncIterator[dict[str, Any]]:
        started = time.perf_counter()
        ttft_ms: float | None = None
        guarded = inspect_prompt(question, ticker)
        ticker = guarded.cleaned_ticker or ticker.upper()
        question = guarded.cleaned_text or question
        trace = self.tracer.start(ticker, question)
        self.agent.tracer = self.tracer
        self.agent.active_trace = trace
        with track_usage() as usage:
            try:
                if guarded.action == "reject":
                    rejected = QueryResponse(
                        status="abstain",
                        ticker=ticker,
                        abstain_reason="unsupported_question",
                    )
                    final = await self._complete(
                        trace,
                        rejected,
                        started=started,
                        ttft_ms=(time.perf_counter() - started) * 1000,
                        usage=usage,
                        cache_hit=False,
                    )
                    yield {"event": "status", "data": {"stage": "guardrail", "blocked": True}}
                    yield {"event": "answer", "data": final.public_dump()}
                    return
                cached = await self._lookup_cache(
                    ticker, question, trace, memory, web_search=web_search
                )
                if cached is not None:
                    ttft_ms = (time.perf_counter() - started) * 1000
                    yield {"event": "status", "data": {"stage": "cache", "cache_hit": True}}
                    final = await self._complete(
                        trace,
                        cached,
                        started=started,
                        ttft_ms=ttft_ms,
                        usage=usage,
                        cache_hit=True,
                    )
                    yield {"event": "answer", "data": final.public_dump()}
                    return

                response: QueryResponse | None = None
                async for item in self.agent.astream(
                    ticker, question, memory=memory, web_search=web_search
                ):
                    if ttft_ms is None:
                        ttft_ms = (time.perf_counter() - started) * 1000
                    if item.get("stage") == "final":
                        response = QueryResponse.model_validate(item["response"])
                        continue
                    yield {"event": "status", "data": item}
                if response is None:
                    raise RuntimeError("stream ended without a final answer")
                await self._store_cache(
                    ticker, question, response, trace, memory, web_search=web_search
                )
                final = await self._complete(
                    trace,
                    response,
                    started=started,
                    ttft_ms=ttft_ms or (time.perf_counter() - started) * 1000,
                    usage=usage,
                    cache_hit=False,
                )
                payload = final.public_dump()
                payload["research_memory"] = final.research_memory
                yield {"event": "answer", "data": payload}
            except Exception:
                await self._fail(trace, started, usage)
                raise
            finally:
                self.agent.active_trace = None

    async def _lookup_cache(
        self,
        ticker: str,
        question: str,
        trace: TraceRecord,
        memory: dict[str, Any] | None = None,
        web_search: bool = True,
    ) -> QueryResponse | None:
        if not self.settings.semantic_cache_enabled:
            return None
        span = self.tracer.span(trace, "semantic_cache")
        cache_question = _cache_question(ticker, question, memory, web_search=web_search)
        try:
            cached = await self.cache.lookup_exact(ticker, cache_question)
            if cached is None:
                vector = (await self.embeddings.embed([cache_question]))[0]
                cached = await self.cache.lookup(ticker, vector)
            self.tracer.end_span(span, hit=cached is not None)
            trace.cache_hit = cached is not None
            return cached
        except Exception:
            self.tracer.end_span(span, hit=False, error=True)
            return None

    async def _store_cache(
        self,
        ticker: str,
        question: str,
        response: QueryResponse,
        trace: TraceRecord,
        memory: dict[str, Any] | None = None,
        web_search: bool = True,
    ) -> None:
        if not self.settings.semantic_cache_enabled:
            return
        if response.partial:
            return
        span = self.tracer.span(trace, "semantic_cache_store")
        cache_question = _cache_question(ticker, question, memory, web_search=web_search)
        try:
            vector = (await self.embeddings.embed([cache_question]))[0]
            await self.cache.store(ticker, cache_question, vector, response)
            self.tracer.end_span(span, stored=True)
        except Exception:
            self.tracer.end_span(span, stored=False, error=True)

    async def _complete(
        self,
        trace: TraceRecord,
        response: QueryResponse,
        *,
        started: float,
        ttft_ms: float,
        usage,
        cache_hit: bool,
    ) -> QueryResponse:
        latency_ms = (time.perf_counter() - started) * 1000
        self.tracer.finish(
            trace,
            status=response.status,
            cache_hit=cache_hit,
            ttft_ms=ttft_ms,
            latency_ms=latency_ms,
            usage=usage,
        )
        await self.tracer.publish(trace)
        return response.model_copy(
            update={
                "cache_hit": cache_hit,
                "latency_ms": round(latency_ms, 2),
                "ttft_ms": round(ttft_ms, 2),
                "trace_id": trace.trace_id,
            }
        )

    async def _fail(self, trace: TraceRecord, started: float, usage) -> None:
        latency_ms = (time.perf_counter() - started) * 1000
        self.tracer.finish(
            trace,
            status="error",
            cache_hit=trace.cache_hit,
            ttft_ms=latency_ms,
            latency_ms=latency_ms,
            usage=usage,
        )
        await self.tracer.publish(trace)


def _cache_question(
    ticker: str,
    question: str,
    memory: dict[str, Any] | None = None,
    web_search: bool = True,
) -> str:
    tickers = "+".join(detect_tickers(question, ticker))
    fingerprint = memory_fingerprint(parse_memory(memory or {}))
    search_flag = "1" if web_search else "0"
    return f"{question} || tickers={tickers} || memory={fingerprint} || web={search_flag}"
