from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import DateTime, Integer, String, Text, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.agent.schemas import QueryResponse
from app.cache.backend import CacheBackend
from app.config import Settings
from app.db.models import Base
from app.llm.runtime import cache_scope

WHITESPACE_RE = re.compile(r"\s+")


@dataclass
class CacheEntry:
    ticker: str
    question: str
    embedding: list[float]
    response: QueryResponse
    created_at: datetime
    model: str = "operator"


class SemanticCache(Protocol):
    async def lookup_exact(self, ticker: str, question: str) -> QueryResponse | None: ...
    async def lookup(
        self, ticker: str, embedding: list[float]
    ) -> QueryResponse | None: ...
    async def store(
        self, ticker: str, question: str, embedding: list[float], response: QueryResponse
    ) -> None: ...
    async def invalidate(self, ticker: str) -> None: ...
    async def ping(self) -> bool: ...


class QueryCacheRow(Base):
    __tablename__ = "query_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False, default="operator")
    embedding_json: Mapped[str] = mapped_column(Text, nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


class MemorySemanticCache:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.entries: list[CacheEntry] = []

    async def lookup_exact(self, ticker: str, question: str) -> QueryResponse | None:
        cutoff = datetime.now(UTC) - timedelta(seconds=self.settings.semantic_cache_ttl_seconds)
        needle = normalize_question(question)
        scope = cache_scope()
        for entry in reversed(self.entries):
            if entry.ticker != ticker.upper() or entry.created_at < cutoff:
                continue
            if entry.model != scope:
                continue
            if not _cacheable(entry.response):
                continue
            if normalize_question(entry.question) == needle:
                return entry.response.model_copy(update={"cache_hit": True})
        return None

    async def lookup(self, ticker: str, embedding: list[float]) -> QueryResponse | None:
        cutoff = datetime.now(UTC) - timedelta(seconds=self.settings.semantic_cache_ttl_seconds)
        best: tuple[float, CacheEntry] | None = None
        scope = cache_scope()
        for entry in self.entries:
            if entry.ticker != ticker.upper() or entry.created_at < cutoff:
                continue
            if entry.model != scope:
                continue
            if not _cacheable(entry.response):
                continue
            score = cosine_similarity(embedding, entry.embedding)
            if score >= self.settings.semantic_cache_threshold and (
                best is None or score > best[0]
            ):
                best = (score, entry)
        if best is None:
            return None
        return best[1].response.model_copy(update={"cache_hit": True})

    async def store(
        self, ticker: str, question: str, embedding: list[float], response: QueryResponse
    ) -> None:
        if not _cacheable(response):
            return
        self.entries.append(
            CacheEntry(
                ticker=ticker.upper(),
                question=question,
                embedding=embedding,
                response=response.model_copy(update={"cache_hit": False}),
                created_at=datetime.now(UTC),
                model=cache_scope(),
            )
        )

    async def invalidate(self, ticker: str) -> None:
        needle = ticker.upper()
        self.entries = [entry for entry in self.entries if entry.ticker != needle]

    async def ping(self) -> bool:
        return True


class PostgresSemanticCache:
    def __init__(self, settings: Settings, engine: AsyncEngine) -> None:
        self.settings = settings
        self.engine = engine
        self.session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def init_schema(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                text("CREATE INDEX IF NOT EXISTS query_cache_ticker_idx ON query_cache (ticker)")
            )
            await conn.execute(
                text(
                    "ALTER TABLE query_cache ADD COLUMN IF NOT EXISTS "
                    "model VARCHAR(160) NOT NULL DEFAULT 'operator'"
                )
            )

    async def lookup_exact(self, ticker: str, question: str) -> QueryResponse | None:
        cutoff = datetime.now(UTC) - timedelta(seconds=self.settings.semantic_cache_ttl_seconds)
        needle = normalize_question(question)
        scope = cache_scope()
        async with self.session_factory() as session:
            rows = (
                await session.scalars(
                    select(QueryCacheRow)
                    .where(
                        QueryCacheRow.ticker == ticker.upper(),
                        QueryCacheRow.model == scope,
                        QueryCacheRow.created_at >= cutoff,
                    )
                    .order_by(QueryCacheRow.created_at.desc())
                )
            ).all()
        for row in rows:
            cached = QueryResponse.model_validate_json(row.response_json)
            if _cacheable(cached) and normalize_question(row.question) == needle:
                return cached.model_copy(update={"cache_hit": True})
        return None

    async def lookup(self, ticker: str, embedding: list[float]) -> QueryResponse | None:
        cutoff = datetime.now(UTC) - timedelta(seconds=self.settings.semantic_cache_ttl_seconds)
        async with self.session_factory() as session:
            rows = (
                await session.scalars(
                    select(QueryCacheRow).where(
                        QueryCacheRow.ticker == ticker.upper(),
                        QueryCacheRow.model == cache_scope(),
                        QueryCacheRow.created_at >= cutoff,
                    )
                )
            ).all()
        best: tuple[float, QueryCacheRow] | None = None
        for row in rows:
            cached = QueryResponse.model_validate_json(row.response_json)
            if not _cacheable(cached):
                continue
            stored = _parse_embedding(row.embedding_json)
            score = cosine_similarity(embedding, stored)
            if score >= self.settings.semantic_cache_threshold and (
                best is None or score > best[0]
            ):
                best = (score, row)
        if best is None:
            return None
        cached = QueryResponse.model_validate_json(best[1].response_json)
        return cached.model_copy(update={"cache_hit": True})

    async def store(
        self, ticker: str, question: str, embedding: list[float], response: QueryResponse
    ) -> None:
        if not _cacheable(response):
            return
        async with self.session_factory() as session:
            async with session.begin():
                session.add(
                    QueryCacheRow(
                        ticker=ticker.upper(),
                        question=question,
                        model=cache_scope(),
                        embedding_json=_dump_embedding(embedding),
                        response_json=response.model_dump_json(),
                        created_at=datetime.now(UTC),
                    )
                )

    async def invalidate(self, ticker: str) -> None:
        async with self.session_factory() as session:
            async with session.begin():
                await session.execute(
                    text("DELETE FROM query_cache WHERE ticker = :ticker"),
                    {"ticker": ticker.upper()},
                )

    async def ping(self) -> bool:
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False


class RedisSemanticCache:
    def __init__(self, settings: Settings, backend: CacheBackend) -> None:
        self.settings = settings
        self.backend = backend
        self.ttl = settings.semantic_cache_ttl_seconds
        self.max_entries = settings.semantic_cache_max_entries

    async def lookup_exact(self, ticker: str, question: str) -> QueryResponse | None:
        raw = await self.backend.get(_exact_key(ticker, question, cache_scope()))
        return _response_from_json(raw)

    async def lookup(self, ticker: str, embedding: list[float]) -> QueryResponse | None:
        rows = await self.backend.lrange(
            _semantic_key(ticker, cache_scope()), 0, self.max_entries - 1
        )
        best: tuple[float, QueryResponse] | None = None
        for raw in rows:
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            cached = _response_from_payload(payload.get("response"))
            if cached is None:
                continue
            stored = payload.get("embedding") or []
            if not isinstance(stored, list):
                continue
            score = cosine_similarity(embedding, [float(item) for item in stored])
            if score >= self.settings.semantic_cache_threshold and (
                best is None or score > best[0]
            ):
                best = (score, cached)
        if best is None:
            return None
        return best[1].model_copy(update={"cache_hit": True})

    async def store(
        self, ticker: str, question: str, embedding: list[float], response: QueryResponse
    ) -> None:
        if not _cacheable(response):
            return
        stored = response.model_copy(update={"cache_hit": False})
        payload = {
            "question": question,
            "embedding": embedding,
            "response": stored.model_dump(mode="json"),
        }
        encoded = json.dumps(payload)
        scope = cache_scope()
        exact_key = _exact_key(ticker, question, scope)
        await self.backend.set(exact_key, stored.model_dump_json(), self.ttl)
        semantic_key = _semantic_key(ticker, scope)
        await self.backend.lpush(semantic_key, encoded)
        await self.backend.ltrim(semantic_key, 0, self.max_entries - 1)
        await self.backend.expire(semantic_key, self.ttl)
        index_key = _exact_index_key(ticker, scope)
        await self.backend.lpush(index_key, exact_key)
        await self.backend.expire(index_key, self.ttl)

    async def invalidate(self, ticker: str) -> None:
        scope = cache_scope()
        index_key = _exact_index_key(ticker, scope)
        exact_keys = await self.backend.lrange(index_key, 0, -1)
        await self.backend.delete(*exact_keys, _semantic_key(ticker, scope), index_key)

    async def ping(self) -> bool:
        return await self.backend.ping()


def create_semantic_cache(
    settings: Settings,
    engine: AsyncEngine | None,
    backend: CacheBackend | None = None,
) -> SemanticCache:
    if backend is not None:
        return RedisSemanticCache(settings, backend)
    if settings.index_backend == "memory" or engine is None:
        return MemorySemanticCache(settings)
    return PostgresSemanticCache(settings, engine)


def _dump_embedding(embedding: list[float]) -> str:
    return ",".join(f"{value:.8f}" for value in embedding)


def _parse_embedding(payload: str) -> list[float]:
    if not payload:
        return []
    return [float(item) for item in payload.split(",")]


def _cacheable(response: QueryResponse) -> bool:
    if response.partial:
        return False
    return response.status == "answered" or (
        response.status == "abstain"
        and response.abstain_reason
        in {"out_of_scope", "unsupported_question", "numeric_fact_missing"}
    )


def normalize_question(question: str) -> str:
    return WHITESPACE_RE.sub(" ", question).strip().lower()


def _exact_key(ticker: str, question: str, model: str) -> str:
    digest = hashlib.sha256(normalize_question(question).encode()).hexdigest()
    return f"query:exact:{ticker.upper()}:{model}:{digest}"


def _semantic_key(ticker: str, model: str) -> str:
    return f"query:semantic:{ticker.upper()}:{model}"


def _exact_index_key(ticker: str, model: str) -> str:
    return f"query:exact-index:{ticker.upper()}:{model}"


def _response_from_json(raw: str | None) -> QueryResponse | None:
    if not raw:
        return None
    try:
        cached = QueryResponse.model_validate_json(raw)
    except Exception:
        return None
    if not _cacheable(cached):
        return None
    return cached.model_copy(update={"cache_hit": True})


def _response_from_payload(payload: Any) -> QueryResponse | None:
    if not isinstance(payload, dict):
        return None
    try:
        cached = QueryResponse.model_validate(payload)
    except Exception:
        return None
    if not _cacheable(cached):
        return None
    return cached
