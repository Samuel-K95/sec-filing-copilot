import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.agent.plan import is_all_scope
from app.api.deps import (
    bind_user_chat,
    get_chat_store,
    get_current_user,
    get_rate_limiter,
    require_csrf,
)
from app.auth.rate_limit import UserRateLimiter
from app.auth.store import UserRecord
from app.chat.history import turn_payload
from app.chat.schemas import (
    ChatTurnResponse,
    MessageCreateRequest,
    ThreadCreateRequest,
    ThreadDetail,
    ThreadPublic,
    ThreadUpdateRequest,
)
from app.chat.service import ChatService
from app.chat.store import ChatStore
from app.edgar.client import UnknownTickerError
from app.llm.client import LLMError
from app.retrieval.hybrid import EmptyIndexError

router = APIRouter(prefix="/v1/threads", tags=["threads"])


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.chat_service


def _limit(limiter: UserRateLimiter, user: UserRecord) -> None:
    if not limiter.check(user.id):
        raise HTTPException(status_code=429, detail="rate limit exceeded")


@router.get("", response_model=list[ThreadPublic])
async def list_threads(
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
    q: str | None = None,
) -> list[ThreadPublic]:
    threads = await store.list_threads(user.id, q)
    return [thread.public() for thread in threads]


@router.post("", response_model=ThreadPublic)
async def create_thread(
    body: ThreadCreateRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
) -> ThreadPublic:
    require_csrf(request)
    title = (body.title or "New filing chat").strip() or "New filing chat"
    thread = await store.create_thread(user.id, title, body.ticker)
    return thread.public()


@router.get("/{thread_id}", response_model=ThreadDetail)
async def get_thread(
    thread_id: str,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
) -> ThreadDetail:
    thread = await store.get_thread(user.id, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="thread not found")
    messages = await store.list_messages(thread.id)
    return ThreadDetail(
        **thread.public().model_dump(),
        messages=[item.public() for item in messages],
    )


@router.patch("/{thread_id}", response_model=ThreadPublic)
async def update_thread(
    thread_id: str,
    body: ThreadUpdateRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
) -> ThreadPublic:
    require_csrf(request)
    thread = await store.update_thread(user.id, thread_id, body.title, body.ticker)
    if thread is None:
        raise HTTPException(status_code=404, detail="thread not found")
    return thread.public()


@router.delete("/{thread_id}")
async def delete_thread(
    thread_id: str,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
) -> dict[str, str]:
    require_csrf(request)
    deleted = await store.delete_thread(user.id, thread_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="thread not found")
    return {"status": "ok"}


@router.post("/{thread_id}/messages", response_model=ChatTurnResponse)
async def create_message(
    thread_id: str,
    body: MessageCreateRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
    limiter: Annotated[UserRateLimiter, Depends(get_rate_limiter)],
    _chat: Annotated[None, Depends(bind_user_chat)],
) -> ChatTurnResponse:
    require_csrf(request)
    _limit(limiter, user)
    thread = await store.get_thread(user.id, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="thread not found")
    ticker, question, intent, history = await chat_service.prepare_turn(
        thread, body.content, body.ticker
    )
    if ticker != thread.ticker:
        thread = await store.update_thread(user.id, thread.id, ticker=ticker) or thread
    if thread.title == "New filing chat":
        thread = await store.update_thread(user.id, thread.id, title=body.content[:80]) or thread
    memory_snapshot = dict(thread.research_memory or {})
    user_message = await store.add_message(
        thread.id,
        "user",
        body.content,
        turn_payload(ticker, question, intent, memory_snapshot, web_search=body.web_search),
    )
    client = request.app.state.edgar_client
    try:
        if intent == "filing" and not is_all_scope(ticker):
            await client.resolve_company(ticker)
        answer = await chat_service.answer(
            ticker,
            question,
            intent,
            history,
            memory=memory_snapshot,
            web_search=body.web_search,
        )
    except UnknownTickerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EmptyIndexError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (LLMError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if intent == "filing" and answer.research_memory:
        thread = (
            await store.update_thread(
                user.id, thread.id, research_memory=answer.research_memory
            )
            or thread
        )
    assistant = await store.add_message(
        thread.id,
        "assistant",
        chat_service.assistant_text(answer),
        {**answer.public_dump(), "intent": intent, "category": intent},
    )
    thread = await store.get_thread(user.id, thread.id) or thread
    return ChatTurnResponse(
        thread=thread.public(),
        user_message=user_message.public(),
        assistant_message=assistant.public(),
        answer=answer,
    )


@router.post("/{thread_id}/messages/stream")
async def stream_message(
    thread_id: str,
    body: MessageCreateRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
    limiter: Annotated[UserRateLimiter, Depends(get_rate_limiter)],
    _chat: Annotated[None, Depends(bind_user_chat)],
) -> StreamingResponse:
    require_csrf(request)
    _limit(limiter, user)
    thread = await store.get_thread(user.id, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="thread not found")
    ticker, question, intent, history = await chat_service.prepare_turn(
        thread, body.content, body.ticker
    )
    if ticker != thread.ticker:
        await store.update_thread(user.id, thread.id, ticker=ticker)
    if thread.title == "New filing chat":
        await store.update_thread(user.id, thread.id, title=body.content[:80])
    memory_snapshot = dict(thread.research_memory or {})
    await store.add_message(
        thread.id,
        "user",
        body.content,
        turn_payload(
            ticker, question, intent, memory_snapshot, web_search=body.web_search
        ),
    )
    client = request.app.state.edgar_client
    if intent == "filing" and not is_all_scope(ticker):
        try:
            await client.resolve_company(ticker)
        except UnknownTickerError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    async def events():
        try:
            final = None
            async for item in chat_service.stream(
                ticker,
                question,
                intent,
                history,
                memory=memory_snapshot,
                web_search=body.web_search,
            ):
                if item["event"] == "answer":
                    final = item["data"]
                    public = dict(item["data"])
                    public.pop("research_memory", None)
                    yield f"event: {item['event']}\ndata: {json.dumps(public)}\n\n"
                    continue
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'])}\n\n"
            if final is None:
                raise RuntimeError("stream ended without a final answer")
            from app.agent.schemas import QueryResponse

            response = QueryResponse.model_validate(final)
            if intent == "filing" and (final.get("research_memory") or response.research_memory):
                await store.update_thread(
                    user.id,
                    thread.id,
                    research_memory=final.get("research_memory") or response.research_memory,
                )
            message = await store.add_message(
                thread.id,
                "assistant",
                chat_service.assistant_text(response),
                {**response.public_dump(), "intent": intent, "category": intent},
            )
            payload = json.dumps(message.public().model_dump(mode="json"))
            yield f"event: message\ndata: {payload}\n\n"
        except EmptyIndexError as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 409})}\n\n"
        except (LLMError, ValueError) as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 502})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{thread_id}/regenerate/stream")
async def regenerate(
    thread_id: str,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[ChatStore, Depends(get_chat_store)],
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
    limiter: Annotated[UserRateLimiter, Depends(get_rate_limiter)],
    _chat: Annotated[None, Depends(bind_user_chat)],
) -> StreamingResponse:
    require_csrf(request)
    _limit(limiter, user)
    thread = await store.get_thread(user.id, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="thread not found")
    await store.delete_last_assistant(thread.id)
    messages = await store.list_messages(thread.id)
    last_user = next((item for item in reversed(messages) if item.role == "user"), None)
    if last_user is None:
        raise HTTPException(status_code=409, detail="no user message to regenerate")
    ticker = str(last_user.payload.get("ticker") or thread.ticker)
    question = str(last_user.payload.get("question") or last_user.content)
    history = [item for item in messages if item.id != last_user.id]
    intent = await chat_service.classify(question, ticker, history)
    memory_snapshot = last_user.payload.get("research_memory")
    if not isinstance(memory_snapshot, dict):
        memory_snapshot = dict(thread.research_memory or {})
    web_search = bool(last_user.payload.get("web_search", True))
    await store.update_thread(user.id, thread.id, research_memory=memory_snapshot)

    async def events():
        try:
            final = None
            async for item in chat_service.stream(
                ticker,
                question,
                intent,
                history,
                memory=memory_snapshot,
                web_search=web_search,
            ):
                if item["event"] == "answer":
                    final = item["data"]
                    public = dict(item["data"])
                    public.pop("research_memory", None)
                    yield f"event: {item['event']}\ndata: {json.dumps(public)}\n\n"
                    continue
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'])}\n\n"
            if final is None:
                raise RuntimeError("stream ended without a final answer")
            from app.agent.schemas import QueryResponse

            response = QueryResponse.model_validate(final)
            if intent == "filing" and (final.get("research_memory") or response.research_memory):
                await store.update_thread(
                    user.id,
                    thread.id,
                    research_memory=final.get("research_memory") or response.research_memory,
                )
            message = await store.add_message(
                thread.id,
                "assistant",
                chat_service.assistant_text(response),
                {**response.public_dump(), "intent": intent, "category": intent},
            )
            payload = json.dumps(message.public().model_dump(mode="json"))
            yield f"event: message\ndata: {payload}\n\n"
        except EmptyIndexError as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 409})}\n\n"
        except (LLMError, ValueError) as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 502})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
