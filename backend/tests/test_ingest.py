import httpx
import pytest
import respx
from app.edgar.client import COMPANY_FACTS_URL, FILING_URL, SUBMISSIONS_URL, TICKER_MAP_URL
from app.edgar.ingest import IngestService
from tests.conftest import COMPANY_FACTS, SUBMISSIONS, TICKER_MAP


def _mock_aapl() -> None:
    respx.get(TICKER_MAP_URL).mock(return_value=httpx.Response(200, json=TICKER_MAP))
    respx.get(SUBMISSIONS_URL.format(cik="0000320193")).mock(
        return_value=httpx.Response(200, json=SUBMISSIONS)
    )
    respx.get(COMPANY_FACTS_URL.format(cik="0000320193")).mock(
        return_value=httpx.Response(200, json=COMPANY_FACTS)
    )
    respx.get(
        FILING_URL.format(
            cik_int=320193, accession_nodash="000032019324000123", document="aapl-10k.htm"
        )
    ).mock(return_value=httpx.Response(200, text="<html>10-K Item 1A</html>"))
    respx.get(
        FILING_URL.format(
            cik_int=320193, accession_nodash="000032019324000081", document="aapl-10q.htm"
        )
    ).mock(return_value=httpx.Response(200, text="<html>10-Q Item 1A</html>"))
    respx.get(
        FILING_URL.format(
            cik_int=320193, accession_nodash="000032019323000077", document="aapl-10q-2023.htm"
        )
    ).mock(return_value=httpx.Response(200, text="<html>prior 10-Q</html>"))


@pytest.mark.asyncio
@respx.mock
async def test_ingest_ticker_downloads_filings(ingest_service: IngestService) -> None:
    _mock_aapl()
    company = await ingest_service.ingest_ticker("AAPL")
    assert company.identity.ticker == "AAPL"
    assert len(company.filings) == 3
    assert len(company.documents) == 3
    assert company.submissions.cache_hit is False
    again = await ingest_service.ingest_ticker("AAPL")
    assert again.submissions.cache_hit is True
    assert all(document.cache_hit for document in again.documents)


@pytest.mark.asyncio
@respx.mock
async def test_ingest_partial_failure(ingest_service: IngestService) -> None:
    _mock_aapl()
    result = await ingest_service.ingest_tickers(["AAPL", "ZZZZ"])
    assert result.status == "partial"
    assert len(result.companies) == 1
    assert result.errors
