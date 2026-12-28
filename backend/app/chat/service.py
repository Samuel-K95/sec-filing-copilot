from collections.abc import AsyncIterator
from typing import Any

from app.agent.schemas import QueryResponse
from app.agent.service import QueryService
from app.chat.conversation import (
    REFUSE_FALLBACK,
    classify_intent,
    converse,
    missing_index_response,
)
from app.chat.intent import Intent
from app.chat.rewrite import rewrite_followup
from app.chat.store import ChatStore, MessageRecord, ThreadRecord
from app.guardrails import inspect_prompt
from app.llm.client import SupportsChat
from app.retrieval.hybrid import EmptyIndexError


class ChatService:
    def __init__(self, store: ChatStore, query_service: QueryService, chat: SupportsChat) -> None:
        self.store = store
        self.query_service = query_service
        self.chat = chat

    async def classify(
        self,
        question: str,
        ticker: str | None = None,
        history: list[MessageRecord] | None = None,
    ) -> Intent:
        guarded = inspect_prompt(question, ticker)
        if guarded.action == "reject":
            return "refuse"
        return await classify_intent(self.chat, guarded.cleaned_text, history)

    async def prepare_turn(
        self, thread: ThreadRecord, content: str, ticker: str | None
    ) -> tuple[str, str, Intent, list[MessageRecord]]:
        history = await self.store.list_messages(thread.id)
        current_ticker = ticker or thread.ticker
        guarded = inspect_prompt(content, current_ticker)
        if guarded.action == "reject":
            ticker_out = guarded.cleaned_ticker or current_ticker.upper()
            return ticker_out, guarded.cleaned_text, "refuse", history
        current_ticker = guarded.cleaned_ticker
        cleaned = guarded.cleaned_text
        intent = await classify_intent(self.chat, cleaned, history)
        if intent != "filing":
            return current_ticker, cleaned, intent, history
        _ignored_ticker, question = await rewrite_followup(
            self.chat,
            current_ticker,
            cleaned,
            history,
        )
        rewritten = inspect_prompt(question, current_ticker)
        if rewritten.action == "reject":
            ticker_out = rewritten.cleaned_ticker or current_ticker
            return ticker_out, rewritten.cleaned_text, "refuse", history
        return current_ticker, rewritten.cleaned_text, intent, history

    async def answer(
        self,
        ticker: str,
        question: str,
        intent: Intent | None = None,
        history: list[MessageRecord] | None = None,
        memory: dict[str, Any] | None = None,
        web_search: bool = True,
    ) -> QueryResponse:
        guarded = inspect_prompt(question, ticker)
        if guarded.action == "reject":
            return _guardrail_refuse(guarded.cleaned_ticker or ticker)
        ticker = guarded.cleaned_ticker
        question = guarded.cleaned_text
        resolved = intent or await classify_intent(self.chat, question, history)
        if resolved != "filing":
            return await converse(self.chat, ticker, question, resolved, history)
        try:
            return await self.query_service.aquery(
                ticker, question, memory=memory, web_search=web_search
            )
        except EmptyIndexError:
            return missing_index_response(ticker)

    async def stream(
        self,
        ticker: str,
        question: str,
        intent: Intent | None = None,
        history: list[MessageRecord] | None = None,
        memory: dict[str, Any] | None = None,
        web_search: bool = True,
    ) -> AsyncIterator[dict[str, Any]]:
        guarded = inspect_prompt(question, ticker)
        if guarded.action == "reject":
            yield {"event": "status", "data": {"stage": "conversation", "intent": "refuse"}}
            response = _guardrail_refuse(guarded.cleaned_ticker or ticker)
            yield {"event": "answer", "data": response.model_dump(mode="json")}
            return
        ticker = guarded.cleaned_ticker
        question = guarded.cleaned_text
        resolved = intent or await classify_intent(self.chat, question, history)
        if resolved != "filing":
            yield {"event": "status", "data": {"stage": "conversation", "intent": resolved}}
            response = await converse(self.chat, ticker, question, resolved, history)
            yield {"event": "answer", "data": response.model_dump(mode="json")}
            return
        yield {"event": "status", "data": {"stage": "filing", "intent": "filing"}}
        try:
            async for item in self.query_service.astream(
                ticker, question, memory=memory, web_search=web_search
            ):
                yield item
        except EmptyIndexError:
            response = missing_index_response(ticker)
            yield {"event": "answer", "data": response.model_dump(mode="json")}

    def assistant_text(self, response: QueryResponse) -> str:
        if response.status == "abstain":
            return f"Abstain: {response.abstain_reason}"
        return response.answer or ""


def _guardrail_refuse(ticker: str) -> QueryResponse:
    return QueryResponse(status="chat", ticker=ticker, answer=REFUSE_FALLBACK)
