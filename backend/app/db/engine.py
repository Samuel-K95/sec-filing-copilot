from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config import Settings


def normalize_database_url(url: str) -> str:
    raw = url.strip()
    if raw.startswith("postgres://"):
        raw = "postgresql+psycopg://" + raw[len("postgres://") :]
    elif raw.startswith("postgresql://"):
        raw = "postgresql+psycopg://" + raw[len("postgresql://") :]

    parsed = urlparse(raw)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    host = (parsed.hostname or "").lower()
    if "supabase." in host and "sslmode" not in query:
        query["sslmode"] = "require"
        raw = urlunparse(parsed._replace(query=urlencode(query)))
    return raw


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(normalize_database_url(settings.database_url), pool_pre_ping=True)
