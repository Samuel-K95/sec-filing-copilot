import argparse
import asyncio
import json

import httpx

from app.agent.graph import FilingAgent
from app.agent.service import QueryService
from app.cache.backend import create_cache_backend
from app.cache.semantic import create_semantic_cache
from app.config import get_settings
from app.db.store import PostgresIndexStore, create_index_store
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.edgar.rate_limiter import TokenBucketRateLimiter
from app.edgar.sync import SyncService
from app.evals.runner import run_eval
from app.guardrails import inspect_prompt
from app.indexing.indexer import IndexService
from app.llm.client import ChatClient, EmbeddingClient
from app.logging import configure_logging
from app.retrieval.hybrid import HybridRetriever
from app.runtime import configure_event_loop, run_async
from app.telemetry.tracer import Tracer


async def _runtime(with_store: bool = True):
    settings = get_settings()
    configure_logging(settings.log_level)
    user_agent = settings.require_sec_user_agent()
    cache = DiskCache(settings.cache_dir)
    limiter = TokenBucketRateLimiter(settings.sec_max_requests_per_second)
    headers = {
        "User-Agent": user_agent,
        "Accept-Encoding": "gzip, deflate",
        "Accept": "application/json, text/html, */*;q=0.8",
    }
    timeout = httpx.Timeout(settings.sec_request_timeout_seconds)
    http = httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True)
    llm_http = httpx.AsyncClient(timeout=httpx.Timeout(settings.llm_timeout_seconds))
    store = await create_index_store(settings) if with_store else None
    client = EdgarClient(settings, cache, http, limiter)
    embeddings = EmbeddingClient(settings, llm_http)
    chat = ChatClient(settings, llm_http)
    retriever = HybridRetriever(settings, store, embeddings) if store is not None else None
    engine = store.engine if isinstance(store, PostgresIndexStore) else None
    cache_backend = await create_cache_backend(settings)
    semantic_cache = (
        create_semantic_cache(settings, engine, cache_backend) if store is not None else None
    )
    tracer = Tracer(settings, llm_http)
    return (
        settings,
        cache,
        http,
        llm_http,
        store,
        client,
        embeddings,
        chat,
        retriever,
        semantic_cache,
        tracer,
        cache_backend,
    )


async def run_ingest(tickers: list[str] | None) -> int:
    runtime = await _runtime(with_store=False)
    settings, cache, http, llm_http, store, client, *_, cache_backend = runtime
    try:
        result = await IngestService(settings, client, cache).ingest_tickers(tickers)
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0 if result.status in {"ok", "partial"} else 1
    finally:
        await http.aclose()
        await llm_http.aclose()
        await cache_backend.close()
        if store is not None:
            await store.close()


async def run_sync(tickers: list[str] | None) -> int:
    runtime = await _runtime()
    (
        settings,
        cache,
        http,
        llm_http,
        store,
        client,
        embeddings,
        _chat,
        _retriever,
        semantic_cache,
        _tracer,
        cache_backend,
    ) = runtime
    try:
        ingest = IngestService(settings, client, cache)
        index = IndexService(settings, client, cache, store, embeddings)
        result = await SyncService(
            settings, client, ingest, index, store, semantic_cache
        ).sync_tickers(tickers)
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0 if result.status in {"ok", "partial"} else 1
    finally:
        await http.aclose()
        await llm_http.aclose()
        await cache_backend.close()
        await store.close()


async def run_index(tickers: list[str] | None) -> int:
    runtime = await _runtime()
    settings, cache, http, llm_http, store, client, embeddings, *_, cache_backend = runtime
    try:
        service = IndexService(settings, client, cache, store, embeddings)
        result = await service.index_tickers(tickers)
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0 if result.status in {"ok", "partial"} else 1
    finally:
        await http.aclose()
        await llm_http.aclose()
        await cache_backend.close()
        await store.close()


async def run_query(ticker: str, question: str) -> int:
    (
        settings,
        cache,
        http,
        llm_http,
        store,
        client,
        embeddings,
        chat,
        retriever,
        semantic_cache,
        tracer,
        cache_backend,
    ) = await _runtime()
    try:
        guarded = inspect_prompt(question, ticker)
        if guarded.action == "reject":
            result = {
                "status": "abstain",
                "ticker": guarded.cleaned_ticker or ticker,
                "abstain_reason": "unsupported_question",
            }
            print(json.dumps(result, indent=2))
            return 0
        agent = FilingAgent(settings, client, cache, retriever, chat, tracer)
        service = QueryService(settings, agent, embeddings, semantic_cache, tracer)
        result = await service.aquery(guarded.cleaned_ticker, guarded.cleaned_text)
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0
    finally:
        await http.aclose()
        await llm_http.aclose()
        await cache_backend.close()
        await store.close()


async def run_eval_command(live: bool) -> int:
    runtime = await _runtime()
    settings, cache, http, llm_http, store, client, _, chat, retriever, _, tracer, cache_backend = (
        runtime
    )
    try:
        agent = FilingAgent(settings, client, cache, retriever, chat, tracer)
        result = await run_eval(agent, settings, live=live)
        print(json.dumps(result, indent=2))
        return 0 if result.get("passed") else 1
    finally:
        await http.aclose()
        await llm_http.aclose()
        await cache_backend.close()
        await store.close()


def main() -> None:
    configure_event_loop()
    parser = argparse.ArgumentParser(prog="python -m app")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="Fetch and cache SEC filings for tickers")
    ingest.add_argument("--tickers", nargs="*", help="Tickers to ingest; defaults to SEED_TICKERS")
    index = sub.add_parser("index", help="Parse, chunk, embed, and index cached filings")
    index.add_argument("--tickers", nargs="*", help="Tickers to index; defaults to SEED_TICKERS")
    sync = sub.add_parser("sync", help="Refresh SEC sources, then ingest and index")
    sync.add_argument(
        "--tickers",
        nargs="*",
        help="Tickers to sync; defaults to seed tickers plus already indexed tickers",
    )
    query = sub.add_parser("query", help="Ask a grounded question for one ticker")
    query.add_argument("--ticker", required=True)
    query.add_argument("--question", required=True)
    eval_parser = sub.add_parser("eval", help="Run golden-set, abstention, and red-team gates")
    eval_parser.add_argument("--live", action="store_true", help="Score the 40-question set live")
    serve = sub.add_parser("serve", help="Run the FastAPI server")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    if args.command == "ingest":
        raise SystemExit(asyncio.run(run_ingest(args.tickers)))
    if args.command == "index":
        raise SystemExit(asyncio.run(run_index(args.tickers)))
    if args.command == "sync":
        raise SystemExit(asyncio.run(run_sync(args.tickers)))
    if args.command == "query":
        raise SystemExit(asyncio.run(run_query(args.ticker, args.question)))
    if args.command == "eval":
        raise SystemExit(asyncio.run(run_eval_command(args.live)))
    if args.command == "serve":
        run_serve(args.host, args.port)
        return
    parser.error("unknown command")


def run_serve(host: str | None, port: int | None) -> None:
    import uvicorn

    settings = get_settings()
    config = uvicorn.Config(
        "app.main:app",
        host=host or settings.api_host,
        port=port or settings.api_port,
        loop="asyncio",
    )
    server = uvicorn.Server(config)
    run_async(server.serve)


if __name__ == "__main__":
    main()
