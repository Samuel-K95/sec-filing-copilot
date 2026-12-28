import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.plan import is_all_scope
from app.agent.schemas import QueryRequest, QueryResponse
from app.agent.service import QueryService
from app.api.deps import (
    bind_user_chat,
    get_cache,
    get_client,
    get_current_user,
    get_index_service,
    get_ingest_service,
    get_query_service,
    get_rate_limiter,
    get_retriever,
    get_store,
    get_sync_service,
    get_tracer,
    require_admin,
    require_csrf,
)
from app.auth.rate_limit import UserRateLimiter
from app.auth.store import UserRecord
from app.db.store import IndexStore
from app.edgar.cache import DiskCache
from app.edgar.client import EdgarClient, UnknownTickerError
from app.edgar.ingest import IngestService
from app.edgar.models import IngestResult
from app.edgar.sync import SyncResult, SyncService
from app.evals.runner import load_latest_eval, run_eval
from app.guardrails import inspect_prompt
from app.indexing.indexer import IndexService
from app.indexing.models import IndexResult, RetrievedChunk
from app.llm.client import LLMError
from app.retrieval.hybrid import EmptyIndexError, HybridRetriever
from app.telemetry.tracer import Tracer

router = APIRouter()


class IngestRequest(BaseModel):
    tickers: list[str] | None = Field(default=None, max_length=20)


class IndexRequest(BaseModel):
    tickers: list[str] | None = Field(default=None, max_length=20)


class SyncRequest(BaseModel):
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


class EvalRunRequest(BaseModel):
    live: bool = False


def _limit(limiter: UserRateLimiter, user: UserRecord) -> None:
    if not limiter.check(user.id):
        raise HTTPException(status_code=429, detail="rate limit exceeded")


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


@router.get("/v1/tickers")
async def list_tickers(
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[IndexStore, Depends(get_store)],
) -> dict[str, object]:
    indexed = await store.list_tickers()
    seed = request.app.state.settings.seed_ticker_list
    return {"seed": seed, "indexed": indexed, "user_id": user.id}


@router.post("/v1/ingest", response_model=IngestResult)
async def ingest(
    body: IngestRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(require_admin)],
    service: Annotated[IngestService, Depends(get_ingest_service)],
) -> IngestResult:
    require_csrf(request)
    result = await service.ingest_tickers(body.tickers)
    if result.status == "error":
        raise HTTPException(status_code=502, detail=result.model_dump(mode="json"))
    return result


@router.post("/v1/index", response_model=IndexResult)
async def index_filings(
    body: IndexRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(require_admin)],
    service: Annotated[IndexService, Depends(get_index_service)],
) -> IndexResult:
    require_csrf(request)
    try:
        result = await service.index_tickers(body.tickers)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if result.status == "error":
        detail = result.model_dump(mode="json")
        if any("GEMINI_API_KEYS" in error for error in result.errors):
            raise HTTPException(status_code=503, detail=detail)
        raise HTTPException(status_code=502, detail=detail)
    return result


@router.post("/v1/sync", response_model=SyncResult)
async def sync_filings(
    body: SyncRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(require_admin)],
    service: Annotated[SyncService, Depends(get_sync_service)],
) -> SyncResult:
    require_csrf(request)
    try:
        result = await service.sync_tickers(body.tickers)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if result.status == "error":
        detail = result.model_dump(mode="json")
        errors = [*result.ingest.errors, *result.index.errors]
        if any("GEMINI_API_KEYS" in error for error in errors):
            raise HTTPException(status_code=503, detail=detail)
        raise HTTPException(status_code=502, detail=detail)
    return result


@router.post("/v1/retrieve", response_model=RetrieveResponse)
async def retrieve(
    body: RetrieveRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    limiter: Annotated[UserRateLimiter, Depends(get_rate_limiter)],
    retriever: Annotated[HybridRetriever, Depends(get_retriever)],
    client: Annotated[EdgarClient, Depends(get_client)],
) -> RetrieveResponse:
    require_csrf(request)
    _limit(limiter, user)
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
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    limiter: Annotated[UserRateLimiter, Depends(get_rate_limiter)],
    service: Annotated[QueryService, Depends(get_query_service)],
    client: Annotated[EdgarClient, Depends(get_client)],
    _chat: Annotated[None, Depends(bind_user_chat)],
) -> QueryResponse:
    require_csrf(request)
    _limit(limiter, user)
    guarded = inspect_prompt(body.question, body.ticker)
    if guarded.action == "reject":
        return QueryResponse(
            status="abstain",
            ticker=guarded.cleaned_ticker or body.ticker,
            abstain_reason="unsupported_question",
        )
    try:
        if not is_all_scope(guarded.cleaned_ticker):
            await client.resolve_company(guarded.cleaned_ticker)
        return await service.aquery(
            guarded.cleaned_ticker, guarded.cleaned_text, web_search=body.web_search
        )
    except UnknownTickerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EmptyIndexError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (LLMError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/v1/query/stream")
async def query_stream(
    body: QueryRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    limiter: Annotated[UserRateLimiter, Depends(get_rate_limiter)],
    service: Annotated[QueryService, Depends(get_query_service)],
    client: Annotated[EdgarClient, Depends(get_client)],
    _chat: Annotated[None, Depends(bind_user_chat)],
) -> StreamingResponse:
    require_csrf(request)
    _limit(limiter, user)
    guarded = inspect_prompt(body.question, body.ticker)
    if guarded.action == "reject":
        rejected = QueryResponse(
            status="abstain",
            ticker=guarded.cleaned_ticker or body.ticker,
            abstain_reason="unsupported_question",
        )

        async def blocked():
            yield f"event: status\ndata: {json.dumps({'stage': 'guardrail', 'blocked': True})}\n\n"
            yield f"event: answer\ndata: {json.dumps(rejected.model_dump(mode='json'))}\n\n"

        return StreamingResponse(
            blocked(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    try:
        if not is_all_scope(guarded.cleaned_ticker):
            await client.resolve_company(guarded.cleaned_ticker)
    except UnknownTickerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    async def events():
        try:
            async for item in service.astream(
                guarded.cleaned_ticker, guarded.cleaned_text, web_search=body.web_search
            ):
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'])}\n\n"
        except EmptyIndexError as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 409})}\n\n"
        except (LLMError, ValueError) as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 502})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/v1/telemetry")
async def telemetry(
    user: Annotated[UserRecord, Depends(require_admin)],
    tracer: Annotated[Tracer, Depends(get_tracer)],
) -> dict[str, object]:
    return tracer.summary()


@router.get("/v1/evals/latest")
async def latest_eval(
    user: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, object]:
    payload = load_latest_eval()
    if payload is None:
        return {"status": "missing", "detail": "no eval run recorded yet"}
    return payload


@router.post("/v1/evals/run")
async def run_evals(
    body: EvalRunRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, object]:
    require_csrf(request)
    return await run_eval(request.app.state.agent, request.app.state.settings, live=body.live)


@router.get("/v1/companies/{ticker}")
async def get_company(
    ticker: str,
    user: Annotated[UserRecord, Depends(get_current_user)],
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
