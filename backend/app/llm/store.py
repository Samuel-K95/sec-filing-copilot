from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.config import Settings
from app.db.models import UserLlmSettingsRow
from app.llm.catalog import DEFAULT_OPENROUTER_MODEL
from app.llm.crypto import decrypt_secret, encrypt_secret, key_last4


@dataclass
class LlmSettingsRecord:
    user_id: str
    provider: str
    encrypted_api_key: str
    key_last4: str
    chat_model: str
    updated_at: datetime

    def api_key(self, secret: str) -> str:
        return decrypt_secret(secret, self.encrypted_api_key)


class LlmSettingsStore(Protocol):
    async def get(self, user_id: str) -> LlmSettingsRecord | None: ...
    async def upsert(
        self, user_id: str, api_key: str, chat_model: str, secret: str
    ) -> LlmSettingsRecord: ...
    async def update_model(self, user_id: str, chat_model: str) -> LlmSettingsRecord | None: ...
    async def delete(self, user_id: str) -> bool: ...


class MemoryLlmSettingsStore:
    def __init__(self) -> None:
        self.rows: dict[str, LlmSettingsRecord] = {}

    async def get(self, user_id: str) -> LlmSettingsRecord | None:
        return self.rows.get(user_id)

    async def upsert(
        self, user_id: str, api_key: str, chat_model: str, secret: str
    ) -> LlmSettingsRecord:
        record = LlmSettingsRecord(
            user_id=user_id,
            provider="openrouter",
            encrypted_api_key=encrypt_secret(secret, api_key.strip()),
            key_last4=key_last4(api_key),
            chat_model=chat_model or DEFAULT_OPENROUTER_MODEL,
            updated_at=datetime.now(UTC),
        )
        self.rows[user_id] = record
        return record

    async def update_model(self, user_id: str, chat_model: str) -> LlmSettingsRecord | None:
        current = self.rows.get(user_id)
        if current is None:
            return None
        updated = LlmSettingsRecord(
            user_id=current.user_id,
            provider=current.provider,
            encrypted_api_key=current.encrypted_api_key,
            key_last4=current.key_last4,
            chat_model=chat_model,
            updated_at=datetime.now(UTC),
        )
        self.rows[user_id] = updated
        return updated

    async def delete(self, user_id: str) -> bool:
        return self.rows.pop(user_id, None) is not None


class PostgresLlmSettingsStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self.session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def get(self, user_id: str) -> LlmSettingsRecord | None:
        async with self.session_factory() as session:
            row = await session.get(UserLlmSettingsRow, user_id)
            return _from_row(row) if row else None

    async def upsert(
        self, user_id: str, api_key: str, chat_model: str, secret: str
    ) -> LlmSettingsRecord:
        now = datetime.now(UTC)
        async with self.session_factory() as session:
            async with session.begin():
                row = await session.get(UserLlmSettingsRow, user_id)
                if row is None:
                    row = UserLlmSettingsRow(user_id=user_id)
                    session.add(row)
                row.provider = "openrouter"
                row.encrypted_api_key = encrypt_secret(secret, api_key.strip())
                row.key_last4 = key_last4(api_key)
                row.chat_model = chat_model or DEFAULT_OPENROUTER_MODEL
                row.updated_at = now
        stored = await self.get(user_id)
        if stored is None:
            raise RuntimeError("llm settings were not saved")
        return stored

    async def update_model(self, user_id: str, chat_model: str) -> LlmSettingsRecord | None:
        async with self.session_factory() as session:
            async with session.begin():
                row = await session.get(UserLlmSettingsRow, user_id)
                if row is None:
                    return None
                row.chat_model = chat_model
                row.updated_at = datetime.now(UTC)
        return await self.get(user_id)

    async def delete(self, user_id: str) -> bool:
        async with self.session_factory() as session:
            async with session.begin():
                row = await session.get(UserLlmSettingsRow, user_id)
                if row is None:
                    return False
                await session.delete(row)
                return True


def create_llm_settings_store(
    settings: Settings, engine: AsyncEngine | None
) -> LlmSettingsStore:
    if settings.index_backend == "memory" or engine is None:
        return MemoryLlmSettingsStore()
    return PostgresLlmSettingsStore(engine)


def encryption_secret(settings: Settings) -> str:
    custom = settings.key_encryption_secret.strip()
    return custom or settings.session_secret


def _from_row(row: UserLlmSettingsRow) -> LlmSettingsRecord:
    return LlmSettingsRecord(
        user_id=row.user_id,
        provider=row.provider,
        encrypted_api_key=row.encrypted_api_key,
        key_last4=row.key_last4,
        chat_model=row.chat_model,
        updated_at=row.updated_at or datetime.now(UTC),
    )
