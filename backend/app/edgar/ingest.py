import logging
from pathlib import Path

from app.config import Settings
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient, EdgarError
from app.edgar.models import IngestedCompany, IngestResult

logger = logging.getLogger(__name__)


class IngestService:
    def __init__(self, settings: Settings, client: EdgarClient, cache: DiskCache) -> None:
        self.settings = settings
        self.client = client
        self.cache = cache

    async def ingest_tickers(self, tickers: list[str] | None = None) -> IngestResult:
        targets = [ticker.strip().upper() for ticker in (tickers or self.settings.seed_ticker_list)]
        companies: list[IngestedCompany] = []
        errors: list[str] = []
        for ticker in targets:
            try:
                companies.append(await self.ingest_ticker(ticker))
            except EdgarError as exc:
                message = f"{ticker}: {exc}"
                logger.exception("ingest failed", extra={"ticker": ticker})
                errors.append(message)
        if companies and errors:
            status = "partial"
        elif companies:
            status = "ok"
        else:
            status = "error"
        result = IngestResult(status=status, companies=companies, errors=errors)
        await self._write_manifest(result)
        return result

    async def ingest_ticker(self, ticker: str) -> IngestedCompany:
        identity = await self.client.resolve_company(ticker)
        submissions, submissions_artifact = await self.client.get_submissions(identity.cik)
        facts, facts_artifact = await self.client.get_company_facts(identity.cik)
        filings = self.client.select_filings(identity.ticker, identity.cik, submissions)
        documents = []
        for filing in filings:
            _, artifact = await self.client.get_filing_document(
                filing.cik, filing.accession_no, filing.primary_document
            )
            documents.append(artifact)
        logger.info(
            "ingested ticker",
            extra={"ticker": identity.ticker, "cik": identity.cik},
        )
        return IngestedCompany(
            identity=identity,
            submissions=submissions_artifact,
            company_facts=facts_artifact,
            filings=filings,
            documents=documents,
        )

    async def _write_manifest(self, result: IngestResult) -> None:
        path = Path(self.cache.root) / "sec" / "ingest_manifest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
