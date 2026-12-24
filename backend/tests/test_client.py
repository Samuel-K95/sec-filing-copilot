import httpx
import pytest
import respx
from app.edgar.client import (
    COMPANY_FACTS_URL,
    SUBMISSIONS_URL,
    TICKER_MAP_URL,
    EdgarClient,
    EdgarError,
    UnknownTickerError,
    accession_nodash,
    normalize_cik,
)
from tests.conftest import COMPANY_FACTS, SUBMISSIONS, TICKER_MAP


def test_normalize_cik_and_accession() -> None:
    assert normalize_cik(320193) == "0000320193"
    assert normalize_cik("0000320193") == "0000320193"
    assert accession_nodash("0000320193-24-000123") == "000032019324000123"


@pytest.mark.asyncio
@respx.mock
async def test_resolve_company_and_cache(edgar_client: EdgarClient) -> None:
    route = respx.get(TICKER_MAP_URL).mock(return_value=httpx.Response(200, json=TICKER_MAP))
    company = await edgar_client.resolve_company("aapl")
    assert company.cik == "0000320193"
    assert company.name == "Apple Inc."
    again = await edgar_client.resolve_company("AAPL")
    assert again.ticker == "AAPL"
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_unknown_ticker(edgar_client: EdgarClient) -> None:
    respx.get(TICKER_MAP_URL).mock(return_value=httpx.Response(200, json=TICKER_MAP))
    with pytest.raises(UnknownTickerError):
        await edgar_client.resolve_company("ZZZZ")


@pytest.mark.asyncio
@respx.mock
async def test_submissions_and_facts(edgar_client: EdgarClient) -> None:
    respx.get(SUBMISSIONS_URL.format(cik="0000320193")).mock(
        return_value=httpx.Response(200, json=SUBMISSIONS)
    )
    respx.get(COMPANY_FACTS_URL.format(cik="0000320193")).mock(
        return_value=httpx.Response(200, json=COMPANY_FACTS)
    )
    submissions, artifact = await edgar_client.get_submissions("320193")
    facts, _ = await edgar_client.get_company_facts("320193")
    assert submissions["name"] == "Apple Inc."
    assert facts["entityName"] == "Apple Inc."
    cached, cached_artifact = await edgar_client.get_submissions("320193")
    assert cached_artifact.cache_hit is True
    assert cached["cik"] == "0000320193"
    assert artifact.cache_hit is False


@pytest.mark.asyncio
@respx.mock
async def test_retries_then_succeeds(
    edgar_client: EdgarClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.edgar.client.asyncio.sleep", _no_sleep)
    route = respx.get(TICKER_MAP_URL).mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(200, json=TICKER_MAP),
        ]
    )
    company = await edgar_client.resolve_company("AAPL")
    assert company.ticker == "AAPL"
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_forbidden_user_agent(edgar_client: EdgarClient) -> None:
    respx.get(TICKER_MAP_URL).mock(return_value=httpx.Response(403))
    with pytest.raises(EdgarError, match="403"):
        await edgar_client.resolve_company("AAPL")


def test_select_filings_keeps_10k_10q_only(edgar_client: EdgarClient) -> None:
    filings = edgar_client.select_filings("AAPL", "320193", SUBMISSIONS)
    forms = [filing.form_type for filing in filings]
    assert forms == ["10-K", "10-Q", "10-Q"]
    assert all(filing.accession_no for filing in filings)


@pytest.mark.asyncio
@respx.mock
async def test_invalid_json_raises(edgar_client: EdgarClient) -> None:
    respx.get(TICKER_MAP_URL).mock(return_value=httpx.Response(200, content=b"not-json"))
    with pytest.raises(EdgarError, match="Invalid JSON"):
        await edgar_client.resolve_company("AAPL")
