from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.cache.semantic import QueryCacheRow
from app.config import Settings
from app.db.engine import create_engine
from app.db.models import Base, ChunkRow, FilingRow
from app.indexing.models import RetrievedChunk
from app.retrieval.bm25 import bm25_rank
from app.retrieval.rrf import reciprocal_rank_fusion


@dataclass
class StoredFiling:
    accession_no: str
    ticker: str
    cik: str
    form_type: str
    filing_date: date
    primary_document: str
    content_sha256: str
    parser_version: str
    normalized_text: str


@dataclass
class StoredChunk:
    chunk_id: str
    ticker: str
    cik: str
    form_type: str
    filing_date: date
    accession_no: str
    section: str
    chunk_index: int
    text: str
    char_start: int
    char_end: int
    token_count: int
    embedding: list[float] = field(default_factory=list)


class IndexStore(Protocol):
    async def ping(self) -> bool: ...
    async def close(self) -> None: ...
    async def get_filing_fingerprint(self, accession_no: str) -> tuple[str, str] | None: ...
    async def replace_filing(
        self, filing: StoredFiling, chunks: list[StoredChunk]
    ) -> None: ...
    async def count_chunks(self, ticker: str) -> int: ...
    async def list_tickers(self) -> list[str]: ...
    async def list_chunks(
        self,
        ticker: str,
        sections: list[str] | None = None,
        form_types: list[str] | None = None,
        accession_nos: list[str] | None = None,
    ) -> list[StoredChunk]: ...
    async def search(
        self,
        query: str,
        query_embedding: list[float],
        ticker: str,
        top_k: int,
        sections: list[str] | None = None,
        form_types: list[str] | None = None,
        accession_nos: list[str] | None = None,
        rrf_k: int = 60,
    ) -> list[RetrievedChunk]: ...


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def _matches(
    chunk: StoredChunk,
    ticker: str,
    sections: list[str] | None,
    form_types: list[str] | None,
    accession_nos: list[str] | None,
) -> bool:
    if chunk.ticker != ticker.upper():
        return False
    if sections and chunk.section not in sections:
        return False
    if form_types and chunk.form_type not in form_types:
        return False
    if accession_nos and chunk.accession_no not in accession_nos:
        return False
    return True


def fuse_chunks(
    chunks: list[StoredChunk],
    query: str,
    query_embedding: list[float],
    top_k: int,
    rrf_k: int,
    dense_ids: list[str] | None = None,
) -> list[RetrievedChunk]:
    if not chunks:
        return []
    cosine_scored = sorted(
        ((chunk, cosine_similarity(query_embedding, chunk.embedding)) for chunk in chunks),
        key=lambda item: item[1],
        reverse=True,
    )
    if dense_ids:
        by_id = {chunk.chunk_id: chunk for chunk in chunks}
        scores = {chunk.chunk_id: score for chunk, score in cosine_scored}
        seen: set[str] = set()
        dense_scored: list[tuple[StoredChunk, float]] = []
        for chunk_id in dense_ids:
            chunk = by_id.get(chunk_id)
            if chunk is None or chunk_id in seen:
                continue
            dense_scored.append((chunk, scores.get(chunk_id, 0.0)))
            seen.add(chunk_id)
        for chunk, score in cosine_scored:
            if chunk.chunk_id not in seen:
                dense_scored.append((chunk, score))
    else:
        dense_scored = cosine_scored
    bm25_scored = bm25_rank(query, [(chunk.chunk_id, chunk.text) for chunk in chunks])
    dense_ranks = {chunk.chunk_id: rank for rank, (chunk, _) in enumerate(dense_scored, start=1)}
    bm25_ranks = {chunk_id: rank for rank, (chunk_id, _) in enumerate(bm25_scored, start=1)}
    dense_scores = {chunk.chunk_id: score for chunk, score in dense_scored}
    bm25_scores = dict(bm25_scored)
    fused = reciprocal_rank_fusion(
        [[chunk.chunk_id for chunk, _ in dense_scored], [chunk_id for chunk_id, _ in bm25_scored]],
        k=rrf_k,
    )
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    results: list[RetrievedChunk] = []
    for chunk_id, score in fused[:top_k]:
        chunk = by_id[chunk_id]
        results.append(
            RetrievedChunk(
                chunk_id=chunk.chunk_id,
                ticker=chunk.ticker,
                cik=chunk.cik,
                form_type=chunk.form_type,
                filing_date=chunk.filing_date,
                accession_no=chunk.accession_no,
                section=chunk.section,
                text=chunk.text,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
                dense_rank=dense_ranks.get(chunk_id),
                bm25_rank=bm25_ranks.get(chunk_id),
                rrf_score=score,
                dense_score=dense_scores.get(chunk_id),
                bm25_score=bm25_scores.get(chunk_id),
            )
        )
    return results


class MemoryIndexStore:
    def __init__(self) -> None:
        self.filings: dict[str, StoredFiling] = {}
        self.chunks: dict[str, list[StoredChunk]] = defaultdict(list)

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        return None

    async def get_filing_fingerprint(self, accession_no: str) -> tuple[str, str] | None:
        filing = self.filings.get(accession_no)
        if filing is None:
            return None
        return filing.content_sha256, filing.parser_version

    async def replace_filing(self, filing: StoredFiling, chunks: list[StoredChunk]) -> None:
        self.filings[filing.accession_no] = filing
        self.chunks[filing.accession_no] = chunks

    async def count_chunks(self, ticker: str) -> int:
        ticker = ticker.upper()
        return sum(1 for rows in self.chunks.values() for chunk in rows if chunk.ticker == ticker)

    async def list_tickers(self) -> list[str]:
        tickers = {chunk.ticker for rows in self.chunks.values() for chunk in rows}
        return sorted(tickers)

    async def list_chunks(
        self,
        ticker: str,
        sections: list[str] | None = None,
        form_types: list[str] | None = None,
        accession_nos: list[str] | None = None,
    ) -> list[StoredChunk]:
        rows: list[StoredChunk] = []
        for chunks in self.chunks.values():
            for chunk in chunks:
                if _matches(chunk, ticker, sections, form_types, accession_nos):
                    rows.append(chunk)
        return rows

    async def search(
        self,
        query: str,
        query_embedding: list[float],
        ticker: str,
        top_k: int,
        sections: list[str] | None = None,
        form_types: list[str] | None = None,
        accession_nos: list[str] | None = None,
        rrf_k: int = 60,
    ) -> list[RetrievedChunk]:
        chunks = await self.list_chunks(ticker, sections, form_types, accession_nos)
        return fuse_chunks(chunks, query, query_embedding, top_k, rrf_k)


class PostgresIndexStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engine: AsyncEngine = create_engine(settings)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def init_schema(self) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw "
                    "ON chunks USING hnsw (embedding vector_cosine_ops)"
                )
            )
            await conn.execute(
                text("CREATE INDEX IF NOT EXISTS chunks_tsv_gin ON chunks USING gin (tsv)")
            )
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS query_cache_ticker_idx "
                    f"ON {QueryCacheRow.__tablename__} (ticker)"
                )
            )
            await conn.execute(
                text(
                    "ALTER TABLE query_cache ADD COLUMN IF NOT EXISTS "
                    "model VARCHAR(160) NOT NULL DEFAULT 'operator'"
                )
            )
            await conn.execute(
                text(
                    "ALTER TABLE chat_threads ADD COLUMN IF NOT EXISTS "
                    "research_memory_json TEXT NOT NULL DEFAULT '{}'"
                )
            )

    async def ping(self) -> bool:
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def close(self) -> None:
        await self.engine.dispose()

    async def get_filing_fingerprint(self, accession_no: str) -> tuple[str, str] | None:
        async with self.session_factory() as session:
            row = await session.scalar(
                select(FilingRow).where(FilingRow.accession_no == accession_no)
            )
            if row is None:
                return None
            return row.content_sha256, row.parser_version

    async def replace_filing(self, filing: StoredFiling, chunks: list[StoredChunk]) -> None:
        async with self.session_factory() as session:
            async with session.begin():
                existing = await session.scalar(
                    select(FilingRow).where(FilingRow.accession_no == filing.accession_no)
                )
                if existing is not None:
                    await session.delete(existing)
                    await session.flush()
                row = FilingRow(
                    accession_no=filing.accession_no,
                    ticker=filing.ticker,
                    cik=filing.cik,
                    form_type=filing.form_type,
                    filing_date=filing.filing_date,
                    primary_document=filing.primary_document,
                    content_sha256=filing.content_sha256,
                    parser_version=filing.parser_version,
                    normalized_text=filing.normalized_text,
                )
                session.add(row)
                await session.flush()
                for chunk in chunks:
                    session.add(
                        ChunkRow(
                            filing_id=row.id,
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
                            embedding=chunk.embedding,
                        )
                    )
                await session.flush()
                await session.execute(
                    text(
                        "UPDATE chunks SET tsv = to_tsvector('english', text) "
                        "WHERE accession_no = :accession_no"
                    ),
                    {"accession_no": filing.accession_no},
                )

    async def count_chunks(self, ticker: str) -> int:
        async with self.session_factory() as session:
            value = await session.scalar(
                select(func.count()).select_from(ChunkRow).where(ChunkRow.ticker == ticker.upper())
            )
            return int(value or 0)

    async def list_tickers(self) -> list[str]:
        async with self.session_factory() as session:
            rows = (await session.scalars(select(ChunkRow.ticker).distinct())).all()
        return sorted({str(ticker).upper() for ticker in rows})

    async def list_chunks(
        self,
        ticker: str,
        sections: list[str] | None = None,
        form_types: list[str] | None = None,
        accession_nos: list[str] | None = None,
    ) -> list[StoredChunk]:
        async with self.session_factory() as session:
            stmt = select(ChunkRow).where(ChunkRow.ticker == ticker.upper())
            if sections:
                stmt = stmt.where(ChunkRow.section.in_(sections))
            if form_types:
                stmt = stmt.where(ChunkRow.form_type.in_(form_types))
            if accession_nos:
                stmt = stmt.where(ChunkRow.accession_no.in_(accession_nos))
            rows = (await session.scalars(stmt)).all()
            return [_chunk_from_row(row) for row in rows]

    async def search(
        self,
        query: str,
        query_embedding: list[float],
        ticker: str,
        top_k: int,
        sections: list[str] | None = None,
        form_types: list[str] | None = None,
        accession_nos: list[str] | None = None,
        rrf_k: int = 60,
    ) -> list[RetrievedChunk]:
        chunks = await self.list_chunks(ticker, sections, form_types, accession_nos)
        if not chunks:
            return []
        dense_ids = await self._dense_ids(
            query_embedding, ticker, max(top_k * 4, 20), sections, form_types, accession_nos
        )
        return fuse_chunks(
            chunks,
            query,
            query_embedding,
            top_k,
            rrf_k,
            dense_ids=dense_ids or None,
        )

    async def _dense_ids(
        self,
        query_embedding: list[float],
        ticker: str,
        limit: int,
        sections: list[str] | None,
        form_types: list[str] | None,
        accession_nos: list[str] | None,
    ) -> list[str]:
        async with self.session_factory() as session:
            stmt = (
                select(ChunkRow.id)
                .where(ChunkRow.ticker == ticker.upper())
                .where(ChunkRow.embedding.is_not(None))
                .order_by(ChunkRow.embedding.cosine_distance(query_embedding))
                .limit(limit)
            )
            if sections:
                stmt = stmt.where(ChunkRow.section.in_(sections))
            if form_types:
                stmt = stmt.where(ChunkRow.form_type.in_(form_types))
            if accession_nos:
                stmt = stmt.where(ChunkRow.accession_no.in_(accession_nos))
            ids = (await session.scalars(stmt)).all()
            return [str(item) for item in ids]


def _chunk_from_row(row: ChunkRow) -> StoredChunk:
    embedding = list(row.embedding) if row.embedding is not None else []
    return StoredChunk(
        chunk_id=str(row.id),
        ticker=row.ticker,
        cik=row.cik,
        form_type=row.form_type,
        filing_date=row.filing_date,
        accession_no=row.accession_no,
        section=row.section,
        chunk_index=row.chunk_index,
        text=row.text,
        char_start=row.char_start,
        char_end=row.char_end,
        token_count=row.token_count,
        embedding=embedding,
    )


async def create_index_store(settings: Settings) -> IndexStore:
    if settings.index_backend == "memory":
        return MemoryIndexStore()
    store = PostgresIndexStore(settings)
    await store.init_schema()
    return store
