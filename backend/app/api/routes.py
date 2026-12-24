from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import get_cache, get_client, get_ingest_service
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient, UnknownTickerError
from app.edgar.ingest import IngestService
from app.edgar.models import IngestResult

router = APIRouter()


class IngestRequest(BaseModel):
    tickers: list[str] | None = Field(default=None, max_length=20)


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(cache: Annotated[DiskCache, Depends(get_cache)]) -> dict[str, str]:
    if not cache.writable():
        raise HTTPException(status_code=503, detail="cache directory is not writable")
    return {"status": "ready"}


@router.post("/v1/ingest", response_model=IngestResult)
async def ingest(
    body: IngestRequest,
    service: Annotated[IngestService, Depends(get_ingest_service)],
) -> IngestResult:
    result = await service.ingest_tickers(body.tickers)
    if result.status == "error":
        raise HTTPException(status_code=502, detail=result.model_dump())
    return result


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
