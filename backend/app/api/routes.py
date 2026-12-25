from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.agent.graph import FilingAgent
from app.agent.schemas import QueryRequest, QueryResponse
from app.api.deps import (
    get_agent,
    get_cache,
    get_client,
    get_index_service,
    get_ingest_service,
    get_retriever,
    get_store,
)
from app.db.store import IndexStore
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient, UnknownTickerError
from app.edgar.ingest import IngestService
from app.edgar.models import IngestResult
from app.indexing.indexer import IndexService
from app.indexing.models import IndexResult, RetrievedChunk
from app.llm.client import LLMError
from app.retrieval.hybrid import EmptyIndexError, HybridRetriever

router = APIRouter()


class IngestRequest(BaseModel):
    tickers: list[str] | None = Field(default=None, max_length=20)


class IndexRequest(BaseModel):
    tickers: list[str] | None = Field(default=None, max_length=20)


class RetrieveRequest(BaseModel):
    ticker: str
    query: str = Field(min_length=2, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=30)
    sections: list[str] | None = None
    form_types: list[str] | None = None


class RetrieveResponse(BaseModel):
    ticker: str
    hits: list[RetrievedChunk]


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(
    cache: Annotated[DiskCache, Depends(get_cache)],
    store: Annotated[IndexStore, Depends(get_store)],
) -> dict[str, str]:
    if not cache.writable():
        raise HTTPException(status_code=503, detail="cache directory is not writable")
    if not await store.ping():
        raise HTTPException(status_code=503, detail="index store is unavailable")
    return {"status": "ready"}


@router.post("/v1/ingest", response_model=IngestResult)
async def ingest(
    body: IngestRequest,
    service: Annotated[IngestService, Depends(get_ingest_service)],
) -> IngestResult:
    result = await service.ingest_tickers(body.tickers)
    if result.status == "error":
        raise HTTPException(status_code=502, detail=result.model_dump(mode="json"))
    return result


@router.post("/v1/index", response_model=IndexResult)
async def index_filings(
    body: IndexRequest,
    service: Annotated[IndexService, Depends(get_index_service)],
) -> IndexResult:
    try:
        result = await service.index_tickers(body.tickers)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if result.status == "error":
        detail = result.model_dump(mode="json")
        if any("OPENAI_API_KEY" in error for error in result.errors):
            raise HTTPException(status_code=503, detail=detail)
        raise HTTPException(status_code=502, detail=detail)
    return result


@router.post("/v1/retrieve", response_model=RetrieveResponse)
async def retrieve(
    body: RetrieveRequest,
    retriever: Annotated[HybridRetriever, Depends(get_retriever)],
    client: Annotated[EdgarClient, Depends(get_client)],
) -> RetrieveResponse:
    try:
        await client.resolve_company(body.ticker)
        hits = await retriever.retrieve(
            body.query,
            body.ticker,
            top_k=body.top_k,
            sections=body.sections,
            form_types=body.form_types,
        )
    except UnknownTickerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EmptyIndexError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (LLMError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return RetrieveResponse(ticker=body.ticker.upper(), hits=hits)


@router.post("/v1/query", response_model=QueryResponse)
async def query(
    body: QueryRequest,
    agent: Annotated[FilingAgent, Depends(get_agent)],
    client: Annotated[EdgarClient, Depends(get_client)],
) -> QueryResponse:
    try:
        await client.resolve_company(body.ticker)
        return await agent.aquery(body.ticker, body.question)
    except UnknownTickerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EmptyIndexError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (LLMError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/v1/companies/{ticker}")
async def get_company(
    ticker: str,
    client: Annotated[EdgarClient, Depends(get_client)],
) -> dict[str, object]:
    try:
        identity = await client.resolve_company(ticker)
        submissions, submissions_artifact = await client.get_submissions(identity.cik)
        facts, facts_artifact = await client.get_company_facts(identity.cik)
    except UnknownTickerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    filings = client.select_filings(identity.ticker, identity.cik, submissions)
    return {
        "identity": identity.model_dump(),
        "filings": [filing.model_dump(mode="json") for filing in filings],
        "submissions_cache": submissions_artifact.model_dump(mode="json"),
        "company_facts_cache": facts_artifact.model_dump(mode="json"),
        "company_facts_entity": facts.get("entityName"),
    }
