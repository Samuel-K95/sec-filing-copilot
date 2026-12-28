import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.agent.graph import FilingAgent
from app.agent.service import QueryService
from app.api.auth_routes import router as auth_router
from app.api.deps import get_optional_user
from app.api.llm_routes import router as llm_router
from app.api.routes import router
from app.api.thread_routes import router as thread_router
from app.auth.rate_limit import UserRateLimiter
from app.auth.store import create_auth_store
from app.cache.backend import create_cache_backend
from app.cache.semantic import create_semantic_cache
from app.chat.cached_store import CachedChatStore
from app.chat.service import ChatService
from app.chat.store import create_chat_store
from app.config import get_settings
from app.db.store import PostgresIndexStore, create_index_store
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.edgar.rate_limiter import TokenBucketRateLimiter
from app.edgar.sync import SyncService
from app.indexing.indexer import IndexService
from app.llm.client import ChatClient, EmbeddingClient
from app.llm.store import create_llm_settings_store
from app.logging import configure_logging
from app.retrieval.hybrid import HybridRetriever
from app.runtime import configure_event_loop
from app.telemetry.tracer import Tracer

WEB_DIR = Path(__file__).resolve().parent / "web"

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
    engine = store.engine if isinstance(store, PostgresIndexStore) else None
    cache_backend = await create_cache_backend(settings)
    semantic_cache = create_semantic_cache(settings, engine, cache_backend)
    tracer = Tracer(settings, llm_http)
    agent = FilingAgent(settings, client, cache, retriever, chat, tracer)
    query_service = QueryService(settings, agent, embeddings, semantic_cache, tracer)
    auth_store = create_auth_store(settings, engine)
    chat_store = CachedChatStore(create_chat_store(settings, engine), cache_backend, settings)
    llm_store = create_llm_settings_store(settings, engine)
    await auth_store.init_schema()
    app.state.settings = settings
    app.state.cache = cache
    app.state.http = http
    app.state.llm_http = llm_http
    app.state.store = store
    app.state.edgar_client = client
    app.state.ingest_service = IngestService(settings, client, cache)
    app.state.index_service = IndexService(settings, client, cache, store, embeddings)
    app.state.sync_service = SyncService(
        settings,
        client,
        app.state.ingest_service,
        app.state.index_service,
        store,
        semantic_cache,
    )
    app.state.retriever = retriever
    app.state.agent = agent
    app.state.cache_backend = cache_backend
    app.state.semantic_cache = semantic_cache
    app.state.tracer = tracer
    app.state.query_service = query_service
    app.state.chat_client = chat
    app.state.auth_store = auth_store
    app.state.chat_store = chat_store
    app.state.llm_store = llm_store
    app.state.chat_service = ChatService(chat_store, query_service, chat)
    app.state.user_rate_limiter = UserRateLimiter(settings.user_query_limit_per_minute)
    logger.info("application started")
    try:
        yield
    finally:
        await http.aclose()
        await llm_http.aclose()
        await cache_backend.close()
        await store.close()
        logger.info("application stopped")


def _page(name: str) -> FileResponse:
    return FileResponse(WEB_DIR / name)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Live US Filing & Risk Intelligence Copilot",
        version="0.1.0",
        lifespan=lifespan,
    )
    
    cors_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
    frontend_origin = get_settings().frontend_base_url.rstrip("/")
    if frontend_origin and frontend_origin not in cors_origins:
        cors_origins.append(frontend_origin)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(router)
    app.include_router(auth_router)
    app.include_router(thread_router)
    app.include_router(llm_router)
    if WEB_DIR.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")

        @app.get("/")
        async def landing() -> FileResponse:
            return _page("index.html")

        @app.get("/login")
        async def login_page() -> FileResponse:
            return _page("login.html")

        @app.get("/register")
        async def register_page() -> FileResponse:
            return _page("register.html")

        @app.get("/app")
        async def chat_page(request: Request) -> Response:
            user = await get_optional_user(request)
            if user is None:
                return RedirectResponse("/login", status_code=302)
            return _page("app.html")

        @app.get("/app/settings")
        async def settings_page(request: Request) -> Response:
            user = await get_optional_user(request)
            if user is None:
                return RedirectResponse("/login", status_code=302)
            return _page("settings.html")

        @app.get("/app/evals")
        async def evals_page(request: Request) -> Response:
            user = await get_optional_user(request)
            if user is None:
                return RedirectResponse("/login", status_code=302)
            if not user.is_admin:
                return RedirectResponse("/app", status_code=302)
            return _page("evals.html")

        @app.get("/app/admin")
        async def admin_page(request: Request) -> Response:
            user = await get_optional_user(request)
            if user is None:
                return RedirectResponse("/login", status_code=302)
            if not user.is_admin:
                return RedirectResponse("/app", status_code=302)
            return _page("admin.html")

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
        try:
            response = await call_next(request)
        except ValueError as exc:
            status = 503 if "GEMINI_API_KEYS" in str(exc) else 500
            return JSONResponse(status_code=status, content={"detail": str(exc)})
        response.headers["x-request-id"] = request_id
        return response

    return app


app = create_app()
