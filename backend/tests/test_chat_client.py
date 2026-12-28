import pytest
from app.config import Settings
from app.llm.client import ChatClient, LLMError, _parse_json_content, reset_llm_key_health
from app.llm.runtime import (
    ChatRuntime,
    conversation_retries,
    reset_chat_runtime,
    set_chat_runtime,
)


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.status_code = 200
        self._payload = payload
        self.text = ""

    def json(self) -> dict:
        return self._payload


class FakeHttp:
    def __init__(self) -> None:
        self.last_url = ""
        self.last_json: dict | None = None
        self.last_headers: dict | None = None

    async def post(self, url: str, headers: dict, json: dict, **_kwargs: object) -> FakeResponse:
        self.last_url = url
        self.last_headers = headers
        self.last_json = json
        return FakeResponse(
            {
                "choices": [{"message": {"content": '{"intent":"chat"}'}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            }
        )


@pytest.mark.asyncio
async def test_chat_client_uses_user_openrouter_runtime() -> None:
    settings = Settings(gemini_api_keys="operator-key", chat_model="gemini-2.5-flash")
    http = FakeHttp()
    client = ChatClient(settings, http)  # type: ignore[arg-type]
    token = set_chat_runtime(
        ChatRuntime(
            provider="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_keys=("user-openrouter-key",),
            model="openai/gpt-4o-mini",
            extra_headers=(("X-Title", "SEC Filing Copilot"),),
        )
    )
    try:
        payload = await client.complete_json("Return JSON.", "hello")
    finally:
        reset_chat_runtime(token)
    assert payload == {"intent": "chat"}
    assert http.last_url == "https://openrouter.ai/api/v1/chat/completions"
    assert http.last_json is not None
    assert http.last_json["model"] == "openai/gpt-4o-mini"
    assert http.last_headers is not None
    assert http.last_headers["Authorization"] == "Bearer user-openrouter-key"


def test_parse_json_content_repairs_fences_and_trailing_commas() -> None:
    payload = _parse_json_content('```json\n{"status":"answered","claims":[],}\n```')
    assert payload == {"status": "answered", "claims": []}


class ScriptedHttp:
    def __init__(self, responses: list[tuple[int, dict | str]]) -> None:
        self.responses = list(responses)
        self.models: list[str] = []
        self.keys: list[str] = []

    async def post(self, url: str, headers: dict, json: dict, **_kwargs: object):
        self.models.append(str(json.get("model") or ""))
        self.keys.append(headers["Authorization"].removeprefix("Bearer "))
        status, payload = self.responses.pop(0)
        return ScriptedResponse(status, payload)


class ScriptedResponse:
    def __init__(self, status_code: int, payload: dict | str) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = payload if isinstance(payload, str) else str(payload)

    def json(self) -> dict:
        if isinstance(self._payload, dict):
            return self._payload
        return {"error": self._payload}


@pytest.mark.asyncio
async def test_chat_client_skips_keys_that_404_for_the_model() -> None:
    reset_llm_key_health()
    settings = Settings(
        gemini_api_keys="dead-key,live-key",
        chat_model="gemini-2.5-flash",
        gemini_chat_fallback_model="",
        gemini_chat_fallback_models="",
        llm_max_retries=2,
    )
    http = ScriptedHttp(
        [
            (404, "model unavailable"),
            (
                200,
                {
                    "choices": [{"message": {"content": '{"intent":"chat"}'}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            ),
        ]
    )
    client = ChatClient(settings, http)  # type: ignore[arg-type]
    with conversation_retries(2):
        payload = await client.complete_json("Return JSON.", "hello")
    assert payload == {"intent": "chat"}
    assert http.keys == ["dead-key", "live-key"]
    reset_llm_key_health()


@pytest.mark.asyncio
async def test_chat_client_falls_back_when_all_keys_404() -> None:
    reset_llm_key_health()
    settings = Settings(
        gemini_api_keys="dead-key",
        chat_model="gemini-2.5-flash",
        gemini_chat_fallback_model="gemini-3.5-flash-lite",
        gemini_chat_fallback_models="gemini-3.5-flash-lite",
        llm_max_retries=2,
    )
    http = ScriptedHttp(
        [
            (404, "model unavailable"),
            (
                200,
                {
                    "choices": [{"message": {"content": '{"ok":true}'}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            ),
        ]
    )
    client = ChatClient(settings, http)  # type: ignore[arg-type]
    payload = await client.complete_json("Return JSON.", "hello")
    assert payload == {"ok": True}
    assert http.models == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]
    reset_llm_key_health()


@pytest.mark.asyncio
async def test_chat_client_does_not_retry_404_as_a_transient_error(monkeypatch) -> None:
    reset_llm_key_health()
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("app.llm.client.asyncio.sleep", fake_sleep)
    settings = Settings(
        gemini_api_keys="only-key",
        chat_model="gemini-2.5-flash",
        gemini_chat_fallback_model="",
        gemini_chat_fallback_models="",
        llm_max_retries=5,
    )
    http = ScriptedHttp([(404, "model unavailable")])
    client = ChatClient(settings, http)  # type: ignore[arg-type]
    with pytest.raises(LLMError, match="404"):
        await client.complete_json("Return JSON.", "hello")
    assert sleeps == []
    reset_llm_key_health()


def _ok(content: str = '{"ok":true}') -> tuple[int, dict]:
    return (
        200,
        {
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
    )


@pytest.mark.asyncio
async def test_chat_client_rotates_key_immediately_after_503(monkeypatch) -> None:
    reset_llm_key_health()
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("app.llm.client.asyncio.sleep", fake_sleep)
    settings = Settings(
        gemini_api_keys="busy-key,ready-key",
        chat_model="gemini-2.5-flash",
        gemini_chat_fallback_models="",
        llm_max_retries=2,
    )
    http = ScriptedHttp([(503, "unavailable"), _ok('{"intent":"chat"}')])
    client = ChatClient(settings, http)  # type: ignore[arg-type]
    payload = await client.complete_json("Return JSON.", "hello")
    assert payload == {"intent": "chat"}
    assert http.keys == ["busy-key", "ready-key"]
    assert sleeps == []
    reset_llm_key_health()


@pytest.mark.asyncio
async def test_chat_client_falls_back_through_lite_models_after_503() -> None:
    reset_llm_key_health()
    settings = Settings(
        gemini_api_keys="only-key",
        chat_model="gemini-2.5-flash",
        gemini_chat_fallback_models=(
            "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-flash-lite-latest"
        ),
        llm_max_retries=1,
    )
    http = ScriptedHttp(
        [
            (503, "unavailable"),
            (503, "unavailable"),
            _ok(),
        ]
    )
    client = ChatClient(settings, http)  # type: ignore[arg-type]
    payload = await client.complete_json("Return JSON.", "hello")
    assert payload == {"ok": True}
    assert http.models == [
        "gemini-2.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    ]
    reset_llm_key_health()


@pytest.mark.asyncio
async def test_openrouter_runtime_does_not_use_gemini_fallback_chain() -> None:
    reset_llm_key_health()
    settings = Settings(
        gemini_api_keys="operator-key",
        chat_model="gemini-2.5-flash",
        gemini_chat_fallback_models="gemini-3.5-flash-lite",
        llm_max_retries=1,
    )
    http = ScriptedHttp([(503, "unavailable")])
    client = ChatClient(settings, http)  # type: ignore[arg-type]
    token = set_chat_runtime(
        ChatRuntime(
            provider="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_keys=("user-openrouter-key",),
            model="openai/gpt-4o-mini",
        )
    )
    try:
        with pytest.raises(LLMError):
            await client.complete_json("Return JSON.", "hello")
    finally:
        reset_chat_runtime(token)
    assert http.models == ["openai/gpt-4o-mini"]
    reset_llm_key_health()
