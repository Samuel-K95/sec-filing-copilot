from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.agent.memory import empty_memory, parse_memory
from app.chat.schemas import MessagePublic, ThreadPublic
from app.config import Settings
from app.db.models import ChatMessageRow, ChatThreadRow


@dataclass
class ThreadRecord:
    id: str
    user_id: str
    title: str
    ticker: str
    created_at: datetime
    updated_at: datetime
    research_memory: dict[str, Any] = field(default_factory=empty_memory)

    def public(self) -> ThreadPublic:
        return ThreadPublic(
            id=self.id,
            title=self.title,
            ticker=self.ticker,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


@dataclass
class MessageRecord:
    id: str
    thread_id: str
    role: str
    content: str
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def public(self) -> MessagePublic:
        return MessagePublic(
            id=self.id,
            thread_id=self.thread_id,
            role=self.role,  # type: ignore[arg-type]
            content=self.content,
            payload=self.payload,
            created_at=self.created_at,
        )


class ChatStore(Protocol):
    async def list_threads(self, user_id: str, query: str | None = None) -> list[ThreadRecord]: ...
    async def create_thread(self, user_id: str, title: str, ticker: str) -> ThreadRecord: ...
    async def get_thread(self, user_id: str, thread_id: str) -> ThreadRecord | None: ...
    async def update_thread(
        self,
        user_id: str,
        thread_id: str,
        title: str | None = None,
        ticker: str | None = None,
        research_memory: dict[str, Any] | None = None,
    ) -> ThreadRecord | None: ...
    async def delete_thread(self, user_id: str, thread_id: str) -> bool: ...
    async def list_messages(self, thread_id: str) -> list[MessageRecord]: ...
    async def add_message(
        self, thread_id: str, role: str, content: str, payload: dict[str, Any] | None = None
    ) -> MessageRecord: ...
    async def delete_last_assistant(self, thread_id: str) -> MessageRecord | None: ...


class MemoryChatStore:
    def __init__(self) -> None:
        self.threads: dict[str, ThreadRecord] = {}
        self.messages: dict[str, list[MessageRecord]] = {}

    async def list_threads(self, user_id: str, query: str | None = None) -> list[ThreadRecord]:
        rows = [thread for thread in self.threads.values() if thread.user_id == user_id]
        if query:
            needle = query.lower()
            rows = [thread for thread in rows if needle in thread.title.lower()]
        return sorted(rows, key=lambda item: item.updated_at, reverse=True)

    async def create_thread(self, user_id: str, title: str, ticker: str) -> ThreadRecord:
        now = datetime.now(UTC)
        thread = ThreadRecord(
            id=str(uuid4()),
            user_id=user_id,
            title=title,
            ticker=ticker.upper(),
            created_at=now,
            updated_at=now,
        )
        self.threads[thread.id] = thread
        self.messages[thread.id] = []
        return thread

    async def get_thread(self, user_id: str, thread_id: str) -> ThreadRecord | None:
        thread = self.threads.get(thread_id)
        if thread is None or thread.user_id != user_id:
            return None
        return thread

    async def update_thread(
        self,
        user_id: str,
        thread_id: str,
        title: str | None = None,
        ticker: str | None = None,
        research_memory: dict[str, Any] | None = None,
    ) -> ThreadRecord | None:
        thread = await self.get_thread(user_id, thread_id)
        if thread is None:
            return None
        if title:
            thread.title = title
        if ticker:
            next_ticker = ticker.upper()
            if next_ticker != thread.ticker:
                thread.research_memory = empty_memory()
            thread.ticker = next_ticker
        if research_memory is not None:
            thread.research_memory = parse_memory(research_memory)
        thread.updated_at = datetime.now(UTC)
        return thread

    async def delete_thread(self, user_id: str, thread_id: str) -> bool:
        thread = await self.get_thread(user_id, thread_id)
        if thread is None:
            return False
        self.threads.pop(thread_id, None)
        self.messages.pop(thread_id, None)
        return True

    async def list_messages(self, thread_id: str) -> list[MessageRecord]:
        return list(self.messages.get(thread_id, []))

    async def add_message(
        self, thread_id: str, role: str, content: str, payload: dict[str, Any] | None = None
    ) -> MessageRecord:
        message = MessageRecord(
            id=str(uuid4()),
            thread_id=thread_id,
            role=role,
            content=content,
            payload=payload or {},
        )
        self.messages.setdefault(thread_id, []).append(message)
        thread = self.threads.get(thread_id)
        if thread is not None:
            thread.updated_at = datetime.now(UTC)
        return message

    async def delete_last_assistant(self, thread_id: str) -> MessageRecord | None:
        rows = self.messages.get(thread_id, [])
        for index in range(len(rows) - 1, -1, -1):
            if rows[index].role == "assistant":
                return rows.pop(index)
        return None


class PostgresChatStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def list_threads(self, user_id: str, query: str | None = None) -> list[ThreadRecord]:
        async with self.session_factory() as session:
            stmt = select(ChatThreadRow).where(ChatThreadRow.user_id == user_id)
            rows = (await session.scalars(stmt)).all()
        threads = [_thread_from_row(row) for row in rows]
        if query:
            needle = query.lower()
            threads = [thread for thread in threads if needle in thread.title.lower()]
        return sorted(threads, key=lambda item: item.updated_at, reverse=True)

    async def create_thread(self, user_id: str, title: str, ticker: str) -> ThreadRecord:
        row = ChatThreadRow(
            id=str(uuid4()),
            user_id=user_id,
            title=title,
            ticker=ticker.upper(),
            research_memory_json="{}",
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        async with self.session_factory() as session:
            async with session.begin():
                session.add(row)
        return _thread_from_row(row)

    async def get_thread(self, user_id: str, thread_id: str) -> ThreadRecord | None:
        async with self.session_factory() as session:
            row = await session.get(ChatThreadRow, thread_id)
            if row is None or row.user_id != user_id:
                return None
            return _thread_from_row(row)

    async def update_thread(
        self,
        user_id: str,
        thread_id: str,
        title: str | None = None,
        ticker: str | None = None,
        research_memory: dict[str, Any] | None = None,
    ) -> ThreadRecord | None:
        async with self.session_factory() as session:
            async with session.begin():
                row = await session.get(ChatThreadRow, thread_id)
                if row is None or row.user_id != user_id:
                    return None
                if title:
                    row.title = title
                if ticker:
                    next_ticker = ticker.upper()
                    if next_ticker != row.ticker:
                        row.research_memory_json = "{}"
                    row.ticker = next_ticker
                if research_memory is not None:
                    row.research_memory_json = json.dumps(parse_memory(research_memory))
                row.updated_at = datetime.now(UTC)
                await session.flush()
                return _thread_from_row(row)

    async def delete_thread(self, user_id: str, thread_id: str) -> bool:
        async with self.session_factory() as session:
            async with session.begin():
                row = await session.get(ChatThreadRow, thread_id)
                if row is None or row.user_id != user_id:
                    return False
                messages = (
                    await session.scalars(
                        select(ChatMessageRow).where(ChatMessageRow.thread_id == thread_id)
                    )
                ).all()
                for message in messages:
                    await session.delete(message)
                await session.delete(row)
                return True

    async def list_messages(self, thread_id: str) -> list[MessageRecord]:
        async with self.session_factory() as session:
            rows = (
                await session.scalars(
                    select(ChatMessageRow)
                    .where(ChatMessageRow.thread_id == thread_id)
                    .order_by(ChatMessageRow.created_at)
                )
            ).all()
        return [_message_from_row(row) for row in rows]

    async def add_message(
        self, thread_id: str, role: str, content: str, payload: dict[str, Any] | None = None
    ) -> MessageRecord:
        row = ChatMessageRow(
            id=str(uuid4()),
            thread_id=thread_id,
            role=role,
            content=content,
            payload_json=json.dumps(payload or {}),
            created_at=datetime.now(UTC),
        )
        async with self.session_factory() as session:
            async with session.begin():
                session.add(row)
                thread = await session.get(ChatThreadRow, thread_id)
                if thread is not None:
                    thread.updated_at = datetime.now(UTC)
        return _message_from_row(row)

    async def delete_last_assistant(self, thread_id: str) -> MessageRecord | None:
        async with self.session_factory() as session:
            async with session.begin():
                rows = (
                    await session.scalars(
                        select(ChatMessageRow)
                        .where(ChatMessageRow.thread_id == thread_id)
                        .order_by(ChatMessageRow.created_at.desc())
                    )
                ).all()
                for row in rows:
                    if row.role == "assistant":
                        record = _message_from_row(row)
                        await session.delete(row)
                        return record
        return None


def create_chat_store(settings: Settings, engine: AsyncEngine | None) -> ChatStore:
    if settings.index_backend == "memory" or engine is None:
        return MemoryChatStore()
    return PostgresChatStore(engine)


def _thread_from_row(row: ChatThreadRow) -> ThreadRecord:
    return ThreadRecord(
        id=row.id,
        user_id=row.user_id,
        title=row.title,
        ticker=row.ticker,
        created_at=row.created_at or datetime.now(UTC),
        updated_at=row.updated_at or datetime.now(UTC),
        research_memory=parse_memory(getattr(row, "research_memory_json", None) or "{}"),
    )


def _message_from_row(row: ChatMessageRow) -> MessageRecord:
    try:
        payload = json.loads(row.payload_json or "{}")
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    return MessageRecord(
        id=row.id,
        thread_id=row.thread_id,
        role=row.role,
        content=row.content,
        payload=payload,
        created_at=row.created_at or datetime.now(UTC),
    )
