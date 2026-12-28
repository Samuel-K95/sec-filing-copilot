from typing import Any

from app.chat.store import MessageRecord

PAIR_LIMIT = 3
MAX_PAIR_CHARS = 1000
CATEGORIES = {"chat", "filing", "refuse"}


def recent_pairs(
    history: list[MessageRecord] | None, limit: int = PAIR_LIMIT
) -> list[dict[str, str]]:
    pairs: list[dict[str, str]] = []
    pending: MessageRecord | None = None
    for message in history or []:
        if message.role == "user":
            pending = message
            continue
        if message.role != "assistant" or pending is None:
            continue
        pairs.append(
            {
                "user": pending.content[:MAX_PAIR_CHARS],
                "assistant": message.content[:MAX_PAIR_CHARS],
                "category": pair_category(pending, message),
            }
        )
        pending = None
    return pairs[-limit:]


def pair_category(user: MessageRecord, assistant: MessageRecord) -> str:
    for payload in (user.payload, assistant.payload):
        value = str(payload.get("category") or payload.get("intent") or "").strip().lower()
        if value in CATEGORIES:
            return value
    status = str(assistant.payload.get("status") or "").strip().lower()
    if status in {"answered", "abstain"}:
        return "filing"
    return "chat"


def turn_payload(
    ticker: str,
    question: str,
    intent: str,
    research_memory: dict[str, Any] | None = None,
    web_search: bool = True,
) -> dict[str, Any]:
    payload = {
        "ticker": ticker,
        "question": question,
        "intent": intent,
        "category": intent,
        "web_search": web_search,
    }
    if research_memory is not None:
        payload["research_memory"] = research_memory
    return payload
