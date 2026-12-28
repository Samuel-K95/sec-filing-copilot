from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass

from app.config import Settings
from app.llm.catalog import DEFAULT_OPENROUTER_MODEL


@dataclass(frozen=True)
class ChatRuntime:
    provider: str
    base_url: str
    api_keys: tuple[str, ...]
    model: str
    extra_headers: tuple[tuple[str, str], ...] = ()

    @property
    def cache_scope(self) -> str:
        return f"{self.provider}:{self.model}"


_CHAT_RUNTIME: ContextVar[ChatRuntime | None] = ContextVar("chat_runtime", default=None)
_RETRY_LIMIT: ContextVar[int | None] = ContextVar("llm_retry_limit", default=None)
CONVERSATION_RETRIES = 2


def current_chat_runtime() -> ChatRuntime | None:
    return _CHAT_RUNTIME.get()


def set_chat_runtime(runtime: ChatRuntime) -> Token[ChatRuntime | None]:
    return _CHAT_RUNTIME.set(runtime)


def reset_chat_runtime(token: Token[ChatRuntime | None]) -> None:
    _CHAT_RUNTIME.reset(token)


def operator_chat_runtime(settings: Settings) -> ChatRuntime:
    keys = tuple(k.strip() for k in settings.gemini_api_keys.split(",") if k.strip())
    return ChatRuntime(
        provider="gemini",
        base_url=settings.gemini_base_url,
        api_keys=keys,
        model=settings.chat_model,
    )


def openrouter_chat_runtime(settings: Settings, api_key: str, model: str) -> ChatRuntime:
    headers = (
        ("HTTP-Referer", settings.public_base_url),
        ("X-Title", "SEC Filing Copilot"),
    )
    return ChatRuntime(
        provider="openrouter",
        base_url=settings.openrouter_base_url,
        api_keys=(api_key,),
        model=model or DEFAULT_OPENROUTER_MODEL,
        extra_headers=headers,
    )


def resolve_chat_runtime(settings: Settings) -> ChatRuntime:
    runtime = current_chat_runtime()
    if runtime is not None:
        return runtime
    return operator_chat_runtime(settings)


def current_retry_limit(default: int) -> int:
    limit = _RETRY_LIMIT.get()
    return default if limit is None else limit


@contextmanager
def conversation_retries(limit: int = CONVERSATION_RETRIES) -> Iterator[None]:
    token = _RETRY_LIMIT.set(limit)
    try:
        yield
    finally:
        _RETRY_LIMIT.reset(token)


def cache_scope() -> str:
    runtime = current_chat_runtime()
    if runtime is not None:
        return runtime.cache_scope
    return "operator"
