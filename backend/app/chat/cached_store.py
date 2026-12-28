from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from app.cache.backend import CacheBackend
from app.chat.store import ChatStore, MessageRecord, ThreadRecord
from app.config import Settings


class CachedChatStore:
    def __init__(self, inner: ChatStore, cache: CacheBackend, settings: Settings) -> None:
        self.inner = inner
        self.cache = cache
        self.ttl = settings.chat_cache_ttl_seconds

    async def list_threads(self, user_id: str, query: str | None = None) -> list[ThreadRecord]:
        cached = await self._get_json(_threads_key(user_id))
        if isinstance(cached, list):
            threads = [_thread_from_dict(item) for item in cached if isinstance(item, dict)]
        else:
            threads = await self.inner.list_threads(user_id)
            await self._set_json(_threads_key(user_id), [_thread_to_dict(item) for item in threads])
        if query:
            needle = query.lower()
            threads = [thread for thread in threads if needle in thread.title.lower()]
        return threads

    async def create_thread(self, user_id: str, title: str, ticker: str) -> ThreadRecord:
        thread = await self.inner.create_thread(user_id, title, ticker)
        await self._invalidate_user(user_id)
        await self._cache_thread(thread)
        await self._set_json(_messages_key(thread.id), [])
        return thread

    async def get_thread(self, user_id: str, thread_id: str) -> ThreadRecord | None:
        cached = await self._get_json(_thread_key(thread_id))
        if isinstance(cached, dict):
            thread = _thread_from_dict(cached)
            if thread.user_id != user_id:
                return None
            return thread
        thread = await self.inner.get_thread(user_id, thread_id)
        if thread is not None:
            await self._cache_thread(thread)
        return thread

    async def update_thread(
        self,
        user_id: str,
        thread_id: str,
        title: str | None = None,
        ticker: str | None = None,
        research_memory: dict[str, Any] | None = None,
    ) -> ThreadRecord | None:
        thread = await self.inner.update_thread(
            user_id,
            thread_id,
            title=title,
            ticker=ticker,
            research_memory=research_memory,
        )
        await self._invalidate_thread(user_id, thread_id)
        if thread is not None:
            await self._cache_thread(thread)
        return thread

    async def delete_thread(self, user_id: str, thread_id: str) -> bool:
        deleted = await self.inner.delete_thread(user_id, thread_id)
        await self._invalidate_thread(user_id, thread_id)
        return deleted

    async def list_messages(self, thread_id: str) -> list[MessageRecord]:
        cached = await self._get_json(_messages_key(thread_id))
        if isinstance(cached, list):
            return [_message_from_dict(item) for item in cached if isinstance(item, dict)]
        messages = await self.inner.list_messages(thread_id)
        await self._set_json(
            _messages_key(thread_id),
            [_message_to_dict(item) for item in messages],
        )
        return messages

    async def add_message(
        self, thread_id: str, role: str, content: str, payload: dict[str, Any] | None = None
    ) -> MessageRecord:
        message = await self.inner.add_message(thread_id, role, content, payload)
        await self._invalidate_thread_id(thread_id)
        return message

    async def delete_last_assistant(self, thread_id: str) -> MessageRecord | None:
        deleted = await self.inner.delete_last_assistant(thread_id)
        await self._invalidate_thread_id(thread_id)
        return deleted

    async def _cache_thread(self, thread: ThreadRecord) -> None:
        await self._set_json(_thread_key(thread.id), _thread_to_dict(thread))
        await self.cache.set(_thread_user_key(thread.id), thread.user_id, self.ttl)

    async def _invalidate_thread_id(self, thread_id: str) -> None:
        user_id = await self.cache.get(_thread_user_key(thread_id))
        if user_id:
            await self._invalidate_user(user_id)
        await self.cache.delete(
            _thread_key(thread_id),
            _messages_key(thread_id),
            _thread_user_key(thread_id),
        )

    async def _invalidate_user(self, user_id: str) -> None:
        await self.cache.delete(_threads_key(user_id))

    async def _invalidate_thread(self, user_id: str, thread_id: str) -> None:
        await self.cache.delete(
            _threads_key(user_id),
            _thread_key(thread_id),
            _messages_key(thread_id),
            _thread_user_key(thread_id),
        )

    async def _get_json(self, key: str) -> Any:
        raw = await self.cache.get(key)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    async def _set_json(self, key: str, payload: Any) -> None:
        await self.cache.set(key, json.dumps(payload), self.ttl)


def _threads_key(user_id: str) -> str:
    return f"chat:threads:{user_id}"


def _thread_key(thread_id: str) -> str:
    return f"chat:thread:{thread_id}"


def _messages_key(thread_id: str) -> str:
    return f"chat:messages:{thread_id}"


def _thread_user_key(thread_id: str) -> str:
    return f"chat:thread-user:{thread_id}"


def _thread_to_dict(thread: ThreadRecord) -> dict[str, Any]:
    return {
        "id": thread.id,
        "user_id": thread.user_id,
        "title": thread.title,
        "ticker": thread.ticker,
        "research_memory": thread.research_memory,
        "created_at": thread.created_at.isoformat(),
        "updated_at": thread.updated_at.isoformat(),
    }


def _thread_from_dict(payload: dict[str, Any]) -> ThreadRecord:
    return ThreadRecord(
        id=str(payload["id"]),
        user_id=str(payload["user_id"]),
        title=str(payload["title"]),
        ticker=str(payload["ticker"]),
        created_at=datetime.fromisoformat(str(payload["created_at"])),
        updated_at=datetime.fromisoformat(str(payload["updated_at"])),
        research_memory=payload.get("research_memory") or {},
    )


def _message_to_dict(message: MessageRecord) -> dict[str, Any]:
    return {
        "id": message.id,
        "thread_id": message.thread_id,
        "role": message.role,
        "content": message.content,
        "payload": message.payload,
        "created_at": message.created_at.isoformat(),
    }


def _message_from_dict(payload: dict[str, Any]) -> MessageRecord:
    raw_payload = payload.get("payload") or {}
    return MessageRecord(
        id=str(payload["id"]),
        thread_id=str(payload["thread_id"]),
        role=str(payload["role"]),
        content=str(payload["content"]),
        payload=raw_payload if isinstance(raw_payload, dict) else {},
        created_at=datetime.fromisoformat(str(payload["created_at"])),
    )
