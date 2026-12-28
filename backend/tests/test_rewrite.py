from datetime import UTC, datetime

from app.chat.rewrite import rewrite_followup
from app.chat.store import MessageRecord
from tests.fakes import ScriptedChat


async def test_first_question_skips_rewrite() -> None:
    chat = ScriptedChat([])
    ticker, question = await rewrite_followup(chat, "aapl", "What supply chain risks exist?", [])
    assert ticker == "AAPL"
    assert question == "What supply chain risks exist?"
    assert chat.calls == []


async def test_refuse_followup_skips_rewrite() -> None:
    chat = ScriptedChat([])
    history = [
        MessageRecord(
            id="1",
            thread_id="t1",
            role="user",
            content="What supply chain risks does Apple disclose?",
            created_at=datetime.now(UTC),
        )
    ]
    ticker, question = await rewrite_followup(chat, "AAPL", "What's the weather today?", history)
    assert ticker == "AAPL"
    assert question == "What's the weather today?"
    assert chat.calls == []


async def test_greeting_followup_skips_rewrite() -> None:
    chat = ScriptedChat([])
    history = [
        MessageRecord(
            id="1",
            thread_id="t1",
            role="user",
            content="What supply chain risks does Apple disclose?",
            created_at=datetime.now(UTC),
        )
    ]
    ticker, question = await rewrite_followup(chat, "AAPL", "hi", history)
    assert ticker == "AAPL"
    assert question == "hi"
    assert chat.calls == []


async def test_followup_rewrite_uses_history() -> None:
    chat = ScriptedChat(
        [{"ticker": "AAPL", "question": "What supply chain risks did Apple disclose last year?"}]
    )
    history = [
        MessageRecord(
            id="1",
            thread_id="t1",
            role="user",
            content="What supply chain risks does Apple disclose?",
            created_at=datetime.now(UTC),
        ),
        MessageRecord(
            id="2",
            thread_id="t1",
            role="assistant",
            content="Apple discloses supplier concentration risk.",
            created_at=datetime.now(UTC),
        ),
    ]
    ticker, question = await rewrite_followup(chat, "AAPL", "what about last year?", history)
    assert ticker == "AAPL"
    assert "last year" in question
    assert chat.calls
    assert "what about last year?" in chat.calls[0][1]
    assert "Apple discloses supplier concentration risk." in chat.calls[0][1]


async def test_followup_rewrite_keeps_session_ticker() -> None:
    chat = ScriptedChat(
        [{"ticker": "NVDA", "question": "What supply chain risks does NVIDIA disclose?"}]
    )
    history = [
        MessageRecord(
            id="1",
            thread_id="t1",
            role="user",
            content="What supply chain risks does Apple disclose?",
            created_at=datetime.now(UTC),
        ),
        MessageRecord(
            id="2",
            thread_id="t1",
            role="assistant",
            content="Apple discloses supplier concentration risk.",
            created_at=datetime.now(UTC),
        ),
    ]
    ticker, question = await rewrite_followup(chat, "AAPL", "what about NVIDIA?", history)
    assert ticker == "AAPL"
    assert "NVIDIA" in question
    assert chat.calls
