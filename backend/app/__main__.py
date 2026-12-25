import argparse
import asyncio
import json

import httpx

from app.agent.graph import FilingAgent
from app.config import get_settings
from app.db.store import create_index_store
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.edgar.rate_limiter import TokenBucketRateLimiter
from app.indexing.indexer import IndexService
from app.llm.client import ChatClient, EmbeddingClient
from app.logging import configure_logging
from app.retrieval.hybrid import HybridRetriever
from app.runtime import configure_event_loop, run_async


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
    return settings, cache, http, llm_http, store, client, embeddings, chat, retriever


async def run_ingest(tickers: list[str] | None) -> int:
    settings, cache, http, llm_http, store, client, *_ = await _runtime(with_store=False)
    try:
        result = await IngestService(settings, client, cache).ingest_tickers(tickers)
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0 if result.status in {"ok", "partial"} else 1
    finally:
        await http.aclose()
        await llm_http.aclose()
        if store is not None:
            await store.close()


async def run_index(tickers: list[str] | None) -> int:
    settings, cache, http, llm_http, store, client, embeddings, *_ = await _runtime()
    try:
        service = IndexService(settings, client, cache, store, embeddings)
        result = await service.index_tickers(tickers)
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0 if result.status in {"ok", "partial"} else 1
    finally:
        await http.aclose()
        await llm_http.aclose()
        await store.close()


async def run_query(ticker: str, question: str) -> int:
    settings, cache, http, llm_http, store, client, _, chat, retriever = await _runtime()
    try:
        agent = FilingAgent(settings, client, cache, retriever, chat)
        result = await agent.aquery(ticker, question)
        print(json.dumps(result.model_dump(mode="json"), indent=2))
        return 0
    finally:
        await http.aclose()
        await llm_http.aclose()
        await store.close()


def main() -> None:
    configure_event_loop()
    parser = argparse.ArgumentParser(prog="python -m app")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="Fetch and cache SEC filings for tickers")
    ingest.add_argument("--tickers", nargs="*", help="Tickers to ingest; defaults to SEED_TICKERS")
    index = sub.add_parser("index", help="Parse, chunk, embed, and index cached filings")
    index.add_argument("--tickers", nargs="*", help="Tickers to index; defaults to SEED_TICKERS")
    query = sub.add_parser("query", help="Ask a grounded question for one ticker")
    query.add_argument("--ticker", required=True)
    query.add_argument("--question", required=True)
    serve = sub.add_parser("serve", help="Run the FastAPI server")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    if args.command == "ingest":
        raise SystemExit(asyncio.run(run_ingest(args.tickers)))
    if args.command == "index":
        raise SystemExit(asyncio.run(run_index(args.tickers)))
    if args.command == "query":
        raise SystemExit(asyncio.run(run_query(args.ticker, args.question)))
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
