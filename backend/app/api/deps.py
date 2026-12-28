from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.agent.graph import FilingAgent
from app.agent.service import QueryService
from app.auth.rate_limit import UserRateLimiter
from app.auth.store import AuthStore, SessionRecord, UserRecord
from app.chat.store import ChatStore
from app.db.store import IndexStore
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient
from app.edgar.ingest import IngestService
from app.edgar.sync import SyncService
from app.indexing.indexer import IndexService
from app.llm.crypto import decrypt_secret
from app.llm.runtime import (
    ChatRuntime,
    openrouter_chat_runtime,
    operator_chat_runtime,
    reset_chat_runtime,
    set_chat_runtime,
)
from app.llm.store import LlmSettingsStore, encryption_secret
from app.retrieval.hybrid import HybridRetriever
from app.telemetry.tracer import Tracer

SESSION_COOKIE = "copilot_session"
CSRF_COOKIE = "copilot_csrf"


def get_cache(request: Request) -> DiskCache:
    return request.app.state.cache


def get_client(request: Request) -> EdgarClient:
    return request.app.state.edgar_client


def get_ingest_service(request: Request) -> IngestService:
    return request.app.state.ingest_service


def get_store(request: Request) -> IndexStore:
    return request.app.state.store


def get_index_service(request: Request) -> IndexService:
    return request.app.state.index_service


def get_sync_service(request: Request) -> SyncService:
    return request.app.state.sync_service


def get_retriever(request: Request) -> HybridRetriever:
    return request.app.state.retriever


def get_agent(request: Request) -> FilingAgent:
    return request.app.state.agent


def get_query_service(request: Request) -> QueryService:
    return request.app.state.query_service


def get_tracer(request: Request) -> Tracer:
    return request.app.state.tracer


def get_auth_store(request: Request) -> AuthStore:
    return request.app.state.auth_store


def get_chat_store(request: Request) -> ChatStore:
    return request.app.state.chat_store


def get_llm_store(request: Request) -> LlmSettingsStore:
    return request.app.state.llm_store


def get_rate_limiter(request: Request) -> UserRateLimiter:
    return request.app.state.user_rate_limiter


async def get_optional_user(request: Request) -> UserRecord | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    store: AuthStore = request.app.state.auth_store
    session = await store.get_session(token)
    if session is None:
        return None
    request.state.session = session
    return await store.get_user(session.user_id)


async def get_current_user(request: Request) -> UserRecord:
    user = await get_optional_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="authentication required")
    return user


async def require_admin(request: Request) -> UserRecord:
    user = await get_current_user(request)
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="admin access required")
    return user


async def bind_user_chat(
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
) -> AsyncIterator[None]:
    settings = request.app.state.settings
    store: LlmSettingsStore = request.app.state.llm_store
    record = await store.get(user.id)
    runtime: ChatRuntime
    if record is None:
        runtime = operator_chat_runtime(settings)
    else:
        try:
            api_key = decrypt_secret(encryption_secret(settings), record.encrypted_api_key)
            runtime = openrouter_chat_runtime(settings, api_key, record.chat_model)
        except ValueError:
            runtime = operator_chat_runtime(settings)
    token = set_chat_runtime(runtime)
    try:
        yield
    finally:
        reset_chat_runtime(token)


def require_csrf(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get("x-csrf-token")
    session: SessionRecord | None = getattr(request.state, "session", None)
    expected = session.csrf_token if session is not None else cookie
    if not cookie or not header or header != cookie or (expected and header != expected):
        raise HTTPException(status_code=403, detail="invalid csrf token")
