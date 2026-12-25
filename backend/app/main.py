import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app.agent.graph import FilingAgent
from app.api.routes import router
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
from app.runtime import configure_event_loop

configure_event_loop()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    user_agent = settings.require_sec_user_agent()
    cache = DiskCache(settings.cache_dir)
    limiter = TokenBucketRateLimiter(settings.sec_max_requests_per_second)
    timeout = httpx.Timeout(settings.sec_request_timeout_seconds)
    headers = {
        "User-Agent": user_agent,
        "Accept-Encoding": "gzip, deflate",
        "Accept": "application/json, text/html, application/xhtml+xml;q=0.9, */*;q=0.8",
    }
    http = httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True)
    llm_http = httpx.AsyncClient(timeout=httpx.Timeout(settings.llm_timeout_seconds))
    store = await create_index_store(settings)
    client = EdgarClient(settings, cache, http, limiter)
    embeddings = EmbeddingClient(settings, llm_http)
    chat = ChatClient(settings, llm_http)
    retriever = HybridRetriever(settings, store, embeddings)
    app.state.settings = settings
    app.state.cache = cache
    app.state.http = http
    app.state.llm_http = llm_http
    app.state.store = store
    app.state.edgar_client = client
    app.state.ingest_service = IngestService(settings, client, cache)
    app.state.index_service = IndexService(settings, client, cache, store, embeddings)
    app.state.retriever = retriever
    app.state.agent = FilingAgent(settings, client, cache, retriever, chat)
    logger.info("application started")
    try:
        yield
    finally:
        await http.aclose()
        await llm_http.aclose()
        await store.close()
        logger.info("application stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Live US Filing & Risk Intelligence Copilot",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(router)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
        try:
            response = await call_next(request)
        except ValueError as exc:
            status = 503 if "OPENAI_API_KEY" in str(exc) else 500
            return JSONResponse(status_code=status, content={"detail": str(exc)})
        response.headers["x-request-id"] = request_id
        return response

    return app


app = create_app()
