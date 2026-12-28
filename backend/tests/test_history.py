from datetime import UTC, datetime

from app.chat.conversation import classify_intent, converse
from app.chat.history import recent_pairs
from app.chat.rewrite import rewrite_followup
from app.chat.store import MessageRecord
from tests.fakes import ScriptedChat


def _message(
    message_id: str,
    role: str,
    content: str,
    payload: dict | None = None,
) -> MessageRecord:
    return MessageRecord(
        id=message_id,
        thread_id="t1",
        role=role,
        content=content,
        payload=payload or {},
        created_at=datetime.now(UTC),
    )


def test_recent_pairs_keeps_last_three_with_category() -> None:
    history = []
    for index in range(4):
        history.append(
            _message(
                f"u{index}",
                "user",
                f"Question {index} about Apple risks",
                {"intent": "filing", "category": "filing"},
            )
        )
        history.append(
            _message(
                f"a{index}",
                "assistant",
                f"Answer {index}",
                {"status": "answered", "category": "filing"},
            )
        )
    pairs = recent_pairs(history)
    assert len(pairs) == 3
    assert pairs[0]["user"] == "Question 1 about Apple risks"
    assert pairs[-1]["assistant"] == "Answer 3"
    assert all(pair["category"] == "filing" for pair in pairs)


def test_recent_pairs_infers_chat_category() -> None:
    history = [
        _message("u1", "user", "hi"),
        _message("a1", "assistant", "Hello. Ask about a 10-K.", {"status": "chat"}),
    ]
    pairs = recent_pairs(history)
    assert pairs == [
        {
            "user": "hi",
            "assistant": "Hello. Ask about a 10-K.",
            "category": "chat",
        }
    ]


async def test_classify_sends_history_pairs_with_category() -> None:
    chat = ScriptedChat([{"intent": "filing", "reason": "follow-up"}])
    history = [
        _message(
            "u1",
            "user",
            "What supply chain risks does Apple disclose?",
            {"category": "filing"},
        ),
        _message("a1", "assistant", "Supplier concentration.", {"category": "filing"}),
    ]
    intent = await classify_intent(chat, "tell me more", history)
    assert intent == "filing"
    assert chat.calls
    assert "tell me more" in chat.calls[0][1]
    assert "filing" in chat.calls[0][1]
    assert "Supplier concentration." in chat.calls[0][1]


async def test_converse_sends_history_pairs_with_category() -> None:
    chat = ScriptedChat([{"answer": "You're welcome. Ask another filing question."}])
    history = [
        _message("u1", "user", "hi", {"category": "chat"}),
        _message("a1", "assistant", "Hello.", {"category": "chat"}),
    ]
    response = await converse(chat, "AAPL", "thanks", "chat", history)
    assert response.status == "chat"
    assert "chat" in chat.calls[0][1]
    assert "Hello." in chat.calls[0][1]


async def test_rewrite_sends_last_pairs_with_category() -> None:
    chat = ScriptedChat(
        [{"ticker": "AAPL", "question": "What supply chain risks did Apple disclose last year?"}]
    )
    history = [
        _message(
            "u1",
            "user",
            "What supply chain risks does Apple disclose?",
            {"category": "filing"},
        ),
        _message(
            "a1",
            "assistant",
            "Apple discloses supplier concentration risk.",
            {"category": "filing"},
        ),
    ]
    ticker, question = await rewrite_followup(chat, "AAPL", "what about last year?", history)
    assert ticker == "AAPL"
    assert "last year" in question
    assert "'category': 'filing'" in chat.calls[0][1] or '"category": "filing"' in chat.calls[0][1]
