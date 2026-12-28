from __future__ import annotations

import logging
import time
from typing import Protocol

from redis.asyncio import Redis

from app.config import Settings

logger = logging.getLogger(__name__)


class CacheBackend(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...
    async def delete(self, *keys: str) -> None: ...
    async def lpush(self, key: str, value: str) -> None: ...
    async def lrange(self, key: str, start: int, end: int) -> list[str]: ...
    async def ltrim(self, key: str, start: int, end: int) -> None: ...
    async def expire(self, key: str, ttl_seconds: int) -> None: ...
    async def ping(self) -> bool: ...
    async def close(self) -> None: ...


class MemoryCacheBackend:
    def __init__(self) -> None:
        self._values: dict[str, tuple[str, float | None]] = {}
        self._lists: dict[str, tuple[list[str], float | None]] = {}

    async def get(self, key: str) -> str | None:
        item = self._values.get(key)
        if item is None:
            return None
        value, expires_at = item
        if expires_at is not None and expires_at <= time.time():
            self._values.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        expires_at = time.time() + ttl_seconds if ttl_seconds > 0 else None
        self._values[key] = (value, expires_at)

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self._values.pop(key, None)
            self._lists.pop(key, None)

    async def lpush(self, key: str, value: str) -> None:
        values, expires_at = self._lists.get(key, ([], None))
        if expires_at is not None and expires_at <= time.time():
            values = []
            expires_at = None
        self._lists[key] = ([value, *values], expires_at)

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        values, expires_at = self._lists.get(key, ([], None))
        if expires_at is not None and expires_at <= time.time():
            self._lists.pop(key, None)
            return []
        if end == -1:
            return values[start:]
        return values[start : end + 1]

    async def ltrim(self, key: str, start: int, end: int) -> None:
        values, expires_at = self._lists.get(key, ([], None))
        if end == -1:
            trimmed = values[start:]
        else:
            trimmed = values[start : end + 1]
        self._lists[key] = (trimmed, expires_at)

    async def expire(self, key: str, ttl_seconds: int) -> None:
        expires_at = time.time() + ttl_seconds if ttl_seconds > 0 else None
        if key in self._values:
            value, _ = self._values[key]
            self._values[key] = (value, expires_at)
        if key in self._lists:
            values, _ = self._lists[key]
            self._lists[key] = (values, expires_at)

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        self._values.clear()
        self._lists.clear()


class RedisCacheBackend:
    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(url, decode_responses=True)

    async def get(self, key: str) -> str | None:
        value = await self._redis.get(key)
        return str(value) if value is not None else None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        if ttl_seconds > 0:
            await self._redis.set(key, value, ex=ttl_seconds)
            return
        await self._redis.set(key, value)

    async def delete(self, *keys: str) -> None:
        if keys:
            await self._redis.delete(*keys)

    async def lpush(self, key: str, value: str) -> None:
        await self._redis.lpush(key, value)

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        values = await self._redis.lrange(key, start, end)
        return [str(item) for item in values]

    async def ltrim(self, key: str, start: int, end: int) -> None:
        await self._redis.ltrim(key, start, end)

    async def expire(self, key: str, ttl_seconds: int) -> None:
        if ttl_seconds > 0:
            await self._redis.expire(key, ttl_seconds)

    async def ping(self) -> bool:
        try:
            return bool(await self._redis.ping())
        except Exception:
            return False

    async def close(self) -> None:
        await self._redis.aclose()


async def create_cache_backend(settings: Settings) -> CacheBackend:
    url = settings.redis_url.strip()
    if not url or url.lower() in {"memory", "memory://"}:
        return MemoryCacheBackend()
    backend = RedisCacheBackend(url)
    if await backend.ping():
        logger.info("redis cache connected")
        return backend
    await backend.close()
    logger.warning("redis unavailable at %s; using in-memory cache", url)
    return MemoryCacheBackend()
