import httpx
import pytest
import respx
from app.db.store import MemoryIndexStore
from app.edgar.client import COMPANY_FACTS_URL, FILING_URL, SUBMISSIONS_URL, TICKER_MAP_URL
from app.edgar.ingest import IngestService
from app.edgar.sync import SyncService
from app.indexing.indexer import IndexService
from tests.conftest import COMPANY_FACTS, SUBMISSIONS, TICKER_MAP
from tests.fakes import HashEmbedder
from tests.test_sections import TEN_K_HTML, TEN_Q_HTML


def _mock_aapl(submissions: dict | None = None) -> None:
    respx.get(TICKER_MAP_URL).mock(return_value=httpx.Response(200, json=TICKER_MAP))
    respx.get(SUBMISSIONS_URL.format(cik="0000320193")).mock(
        return_value=httpx.Response(200, json=submissions or SUBMISSIONS)
    )
    respx.get(COMPANY_FACTS_URL.format(cik="0000320193")).mock(
        return_value=httpx.Response(200, json=COMPANY_FACTS)
    )
    respx.get(
        FILING_URL.format(
            cik_int=320193, accession_nodash="000032019324000123", document="aapl-10k.htm"
        )
    ).mock(return_value=httpx.Response(200, text=TEN_K_HTML))
    respx.get(
        FILING_URL.format(
            cik_int=320193, accession_nodash="000032019324000081", document="aapl-10q.htm"
        )
    ).mock(return_value=httpx.Response(200, text=TEN_Q_HTML))
    respx.get(
        FILING_URL.format(
            cik_int=320193, accession_nodash="000032019323000077", document="aapl-10q-2023.htm"
        )
    ).mock(return_value=httpx.Response(200, text=TEN_Q_HTML))


@pytest.mark.asyncio
@respx.mock
async def test_sync_refreshes_cached_submissions(
    settings, edgar_client, ingest_service: IngestService
) -> None:
    _mock_aapl()
    store = MemoryIndexStore()
    index = IndexService(settings, edgar_client, ingest_service.cache, store, HashEmbedder())
    service = SyncService(settings, edgar_client, ingest_service, index, store)
    first = await service.sync_tickers(["AAPL"])
    assert first.status == "ok"
    assert first.tickers == ["AAPL"]

    updated = {
        **SUBMISSIONS,
        "filings": {
            "recent": {
                **SUBMISSIONS["filings"]["recent"],
                "accessionNumber": [
                    "0000320193-25-000001",
                    *SUBMISSIONS["filings"]["recent"]["accessionNumber"],
                ],
                "filingDate": ["2025-11-01", *SUBMISSIONS["filings"]["recent"]["filingDate"]],
                "form": ["10-K", *SUBMISSIONS["filings"]["recent"]["form"]],
                "primaryDocument": [
                    "aapl-10k-2025.htm",
                    *SUBMISSIONS["filings"]["recent"]["primaryDocument"],
                ],
                "primaryDocDescription": [
                    "10-K",
                    *SUBMISSIONS["filings"]["recent"]["primaryDocDescription"],
                ],
            }
        },
    }
    respx.get(SUBMISSIONS_URL.format(cik="0000320193")).mock(
        return_value=httpx.Response(200, json=updated)
    )
    respx.get(
        FILING_URL.format(
            cik_int=320193, accession_nodash="000032019325000001", document="aapl-10k-2025.htm"
        )
    ).mock(return_value=httpx.Response(200, text=TEN_K_HTML))

    stale = await ingest_service.ingest_ticker("AAPL")
    assert all(filing.accession_no != "0000320193-25-000001" for filing in stale.filings)

    refreshed = await service.sync_tickers(["AAPL"])
    assert refreshed.status == "ok"
    accessions = {filing.accession_no for filing in refreshed.ingest.companies[0].filings}
    assert "0000320193-25-000001" in accessions
