from app.db.engine import normalize_database_url


def test_normalize_adds_psycopg_driver() -> None:
    url = normalize_database_url("postgresql://copilot:copilot@localhost:5433/copilot")
    assert url.startswith("postgresql+psycopg://")


def test_normalize_supabase_requires_ssl() -> None:
    url = normalize_database_url(
        "postgresql://postgres.abcd:secret@aws-0-eu-central-1.pooler.supabase.com:5432/postgres"
    )
    assert url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in url


def test_normalize_keeps_existing_sslmode() -> None:
    url = normalize_database_url(
        "postgresql+psycopg://postgres.abcd:secret@db.abcd.supabase.co:5432/postgres?sslmode=verify-full"
    )
    assert "sslmode=verify-full" in url
    assert url.count("sslmode=") == 1
