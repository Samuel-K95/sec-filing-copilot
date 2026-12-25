import hashlib
import logging
from datetime import UTC, datetime

from app.config import Settings
from app.db.store import IndexStore, StoredChunk, StoredFiling
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient, accession_nodash
from app.edgar.models import FilingRef
from app.indexing.chunking import chunk_sections
from app.indexing.html import normalize_filing_html
from app.indexing.models import IndexedFiling, IndexResult
from app.indexing.sections import parse_sections
from app.llm.client import SupportsEmbed

logger = logging.getLogger(__name__)


class IndexService:
    def __init__(
        self,
        settings: Settings,
        client: EdgarClient,
        cache: DiskCache,
        store: IndexStore,
        embeddings: SupportsEmbed,
    ) -> None:
        self.settings = settings
        self.client = client
        self.cache = cache
        self.store = store
        self.embeddings = embeddings

    async def index_tickers(self, tickers: list[str] | None = None) -> IndexResult:
        targets = [ticker.strip().upper() for ticker in (tickers or self.settings.seed_ticker_list)]
        filings: list[IndexedFiling] = []
        errors: list[str] = []
        for ticker in targets:
            try:
                filings.extend(await self.index_ticker(ticker))
            except Exception as exc:
                logger.exception("index failed", extra={"ticker": ticker})
                errors.append(f"{ticker}: {exc}")
        if filings and errors:
            status = "partial"
        elif filings:
            status = "ok"
        else:
            status = "error"
        return IndexResult(
            status=status,
            filings=filings,
            errors=errors,
            indexed_at=datetime.now(UTC),
        )

    async def index_ticker(self, ticker: str) -> list[IndexedFiling]:
        identity = await self.client.resolve_company(ticker)
        submissions, _ = await self.client.get_submissions(identity.cik)
        selected = self.client.select_filings(identity.ticker, identity.cik, submissions)
        results: list[IndexedFiling] = []
        for filing in selected:
            results.append(await self.index_filing(filing))
        return results

    async def index_filing(self, filing: FilingRef) -> IndexedFiling:
        payload = await self._load_document(filing)
        digest = hashlib.sha256(payload).hexdigest()
        fingerprint = await self.store.get_filing_fingerprint(filing.accession_no)
        if fingerprint == (digest, self.settings.parser_version):
            return IndexedFiling(
                accession_no=filing.accession_no,
                ticker=filing.ticker,
                cik=filing.cik,
                form_type=filing.form_type,
                filing_date=filing.filing_date,
                primary_document=filing.primary_document,
                content_sha256=digest,
                parser_version=self.settings.parser_version,
                chunk_count=0,
                skipped=True,
            )

        normalized = normalize_filing_html(payload)
        sections, warnings = parse_sections(normalized, filing.form_type)
        chunks = chunk_sections(
            sections,
            ticker=filing.ticker,
            cik=filing.cik,
            form_type=filing.form_type,
            filing_date=filing.filing_date,
            accession_no=filing.accession_no,
            chunk_size=self.settings.chunk_size_tokens,
            overlap=self.settings.chunk_overlap_tokens,
        )
        if not chunks:
            raise RuntimeError(f"no chunks produced for {filing.accession_no}")
        vectors = await self._embed_chunks([chunk.text for chunk in chunks])
        stored_chunks = [
            StoredChunk(
                chunk_id=f"{filing.accession_no}:{chunk.section}:{chunk.chunk_index}",
                ticker=chunk.ticker,
                cik=chunk.cik,
                form_type=chunk.form_type,
                filing_date=chunk.filing_date,
                accession_no=chunk.accession_no,
                section=chunk.section,
                chunk_index=chunk.chunk_index,
                text=chunk.text,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                token_count=chunk.token_count,
                embedding=vector,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await self.store.replace_filing(
            StoredFiling(
                accession_no=filing.accession_no,
                ticker=filing.ticker,
                cik=filing.cik,
                form_type=filing.form_type,
                filing_date=filing.filing_date,
                primary_document=filing.primary_document,
                content_sha256=digest,
                parser_version=self.settings.parser_version,
                normalized_text=normalized,
            ),
            stored_chunks,
        )
        if warnings:
            logger.warning("parser warnings for %s: %s", filing.accession_no, "; ".join(warnings))
        return IndexedFiling(
            accession_no=filing.accession_no,
            ticker=filing.ticker,
            cik=filing.cik,
            form_type=filing.form_type,
            filing_date=filing.filing_date,
            primary_document=filing.primary_document,
            content_sha256=digest,
            parser_version=self.settings.parser_version,
            chunk_count=len(stored_chunks),
            warnings=warnings,
        )

    async def _load_document(self, filing: FilingRef) -> bytes:
        key = (
            f"sec/filings/{filing.cik}/{accession_nodash(filing.accession_no)}/"
            f"{filing.primary_document}"
        )
        cached = self.cache.read(key)
        if cached is not None:
            return cached
        payload, _ = await self.client.get_filing_document(
            filing.cik, filing.accession_no, filing.primary_document
        )
        return payload

    async def _embed_chunks(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            vectors.extend(await self.embeddings.embed(texts[start : start + batch_size]))
        return vectors
