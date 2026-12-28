from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.auth.schemas import UserPublic
from app.config import Settings
from app.db.models import OAuthAccountRow, SessionRow, UserRow


@dataclass
class UserRecord:
    id: str
    email: str
    password_hash: str | None
    display_name: str
    is_admin: bool
    created_at: datetime

    def public(self) -> UserPublic:
        return UserPublic(
            id=self.id,
            email=self.email,
            display_name=self.display_name,
            is_admin=self.is_admin,
            created_at=self.created_at,
        )


@dataclass
class SessionRecord:
    id: str
    user_id: str
    csrf_token: str
    expires_at: datetime


class AuthStore(Protocol):
    async def init_schema(self) -> None: ...
    async def count_users(self) -> int: ...
    async def get_user_by_email(self, email: str) -> UserRecord | None: ...
    async def get_user(self, user_id: str) -> UserRecord | None: ...
    async def create_user(
        self,
        email: str,
        display_name: str,
        password_hash: str | None,
        is_admin: bool,
    ) -> UserRecord: ...
    async def get_oauth_user(self, provider: str, provider_user_id: str) -> UserRecord | None: ...
    async def link_oauth(self, user_id: str, provider: str, provider_user_id: str) -> None: ...
    async def create_session(self, user_id: str, ttl_seconds: int) -> SessionRecord: ...
    async def get_session(self, token: str) -> SessionRecord | None: ...
    async def delete_session(self, token: str) -> None: ...


def hash_session_token(token: str, secret: str) -> str:
    return hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


class MemoryAuthStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.users: dict[str, UserRecord] = {}
        self.emails: dict[str, str] = {}
        self.oauth: dict[tuple[str, str], str] = {}
        self.sessions: dict[str, SessionRecord] = {}

    async def init_schema(self) -> None:
        return None

    async def count_users(self) -> int:
        return len(self.users)

    async def get_user_by_email(self, email: str) -> UserRecord | None:
        user_id = self.emails.get(email.lower())
        return self.users.get(user_id) if user_id else None

    async def get_user(self, user_id: str) -> UserRecord | None:
        return self.users.get(user_id)

    async def create_user(
        self,
        email: str,
        display_name: str,
        password_hash: str | None,
        is_admin: bool,
    ) -> UserRecord:
        user = UserRecord(
            id=str(uuid4()),
            email=email.lower(),
            password_hash=password_hash,
            display_name=display_name,
            is_admin=is_admin,
            created_at=datetime.now(UTC),
        )
        self.users[user.id] = user
        self.emails[user.email] = user.id
        return user

    async def get_oauth_user(self, provider: str, provider_user_id: str) -> UserRecord | None:
        user_id = self.oauth.get((provider, provider_user_id))
        return self.users.get(user_id) if user_id else None

    async def link_oauth(self, user_id: str, provider: str, provider_user_id: str) -> None:
        self.oauth[(provider, provider_user_id)] = user_id

    async def create_session(self, user_id: str, ttl_seconds: int) -> SessionRecord:
        token = new_token()
        session = SessionRecord(
            id=token,
            user_id=user_id,
            csrf_token=new_token(),
            expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
        )
        self.sessions[hash_session_token(token, self.settings.session_secret)] = session
        return session

    async def get_session(self, token: str) -> SessionRecord | None:
        session = self.sessions.get(hash_session_token(token, self.settings.session_secret))
        if session is None or session.expires_at <= datetime.now(UTC):
            return None
        return session

    async def delete_session(self, token: str) -> None:
        self.sessions.pop(hash_session_token(token, self.settings.session_secret), None)


class PostgresAuthStore:
    def __init__(self, settings: Settings, engine: AsyncEngine) -> None:
        self.settings = settings
        self.engine = engine
        self.session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def init_schema(self) -> None:
        return None

    async def count_users(self) -> int:
        async with self.session_factory() as session:
            value = await session.scalar(select(func.count()).select_from(UserRow))
            return int(value or 0)

    async def get_user_by_email(self, email: str) -> UserRecord | None:
        async with self.session_factory() as session:
            row = await session.scalar(select(UserRow).where(UserRow.email == email.lower()))
            return _user_from_row(row) if row else None

    async def get_user(self, user_id: str) -> UserRecord | None:
        async with self.session_factory() as session:
            row = await session.get(UserRow, user_id)
            return _user_from_row(row) if row else None

    async def create_user(
        self,
        email: str,
        display_name: str,
        password_hash: str | None,
        is_admin: bool,
    ) -> UserRecord:
        row = UserRow(
            id=str(uuid4()),
            email=email.lower(),
            password_hash=password_hash,
            display_name=display_name,
            is_admin=is_admin,
        )
        async with self.session_factory() as session:
            async with session.begin():
                session.add(row)
        return _user_from_row(row)

    async def get_oauth_user(self, provider: str, provider_user_id: str) -> UserRecord | None:
        async with self.session_factory() as session:
            link = await session.scalar(
                select(OAuthAccountRow).where(
                    OAuthAccountRow.provider == provider,
                    OAuthAccountRow.provider_user_id == provider_user_id,
                )
            )
            if link is None:
                return None
            row = await session.get(UserRow, link.user_id)
            return _user_from_row(row) if row else None

    async def link_oauth(self, user_id: str, provider: str, provider_user_id: str) -> None:
        async with self.session_factory() as session:
            async with session.begin():
                session.add(
                    OAuthAccountRow(
                        id=str(uuid4()),
                        user_id=user_id,
                        provider=provider,
                        provider_user_id=provider_user_id,
                    )
                )

    async def create_session(self, user_id: str, ttl_seconds: int) -> SessionRecord:
        token = new_token()
        csrf = new_token()
        expires = datetime.now(UTC) + timedelta(seconds=ttl_seconds)
        async with self.session_factory() as session:
            async with session.begin():
                session.add(
                    SessionRow(
                        id=hash_session_token(token, self.settings.session_secret),
                        user_id=user_id,
                        csrf_token=csrf,
                        expires_at=expires,
                    )
                )
        return SessionRecord(id=token, user_id=user_id, csrf_token=csrf, expires_at=expires)

    async def get_session(self, token: str) -> SessionRecord | None:
        hashed = hash_session_token(token, self.settings.session_secret)
        async with self.session_factory() as session:
            row = await session.get(SessionRow, hashed)
            if row is None:
                return None
            expires = row.expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=UTC)
            if expires <= datetime.now(UTC):
                return None
            return SessionRecord(
                id=token,
                user_id=row.user_id,
                csrf_token=row.csrf_token,
                expires_at=expires,
            )

    async def delete_session(self, token: str) -> None:
        hashed = hash_session_token(token, self.settings.session_secret)
        async with self.session_factory() as session:
            async with session.begin():
                row = await session.get(SessionRow, hashed)
                if row is not None:
                    await session.delete(row)


def create_auth_store(settings: Settings, engine: AsyncEngine | None) -> AuthStore:
    if settings.index_backend == "memory" or engine is None:
        return MemoryAuthStore(settings)
    return PostgresAuthStore(settings, engine)


def _user_from_row(row: UserRow) -> UserRecord:
    return UserRecord(
        id=row.id,
        email=row.email,
        password_hash=row.password_hash,
        display_name=row.display_name,
        is_admin=row.is_admin,
        created_at=row.created_at or datetime.now(UTC),
    )
