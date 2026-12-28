from app.agent.schemas import QueryResponse
from app.cache.semantic import MemorySemanticCache
from app.config import Settings
from app.llm.catalog import DEFAULT_OPENROUTER_MODEL
from app.llm.crypto import decrypt_secret, encrypt_secret
from app.llm.runtime import ChatRuntime, cache_scope, reset_chat_runtime, set_chat_runtime
from fastapi.testclient import TestClient
from tests.test_auth import csrf_headers, register


def test_encrypt_roundtrip() -> None:
    token = encrypt_secret("test-session-secret", "sk-or-example-key")
    assert "sk-or-example-key" not in token
    assert decrypt_secret("test-session-secret", token) == "sk-or-example-key"


def test_settings_page_requires_login(api_client: TestClient) -> None:
    redirected = api_client.get("/app/settings", follow_redirects=False)
    assert redirected.status_code == 302
    assert redirected.headers["location"] == "/login"


def test_llm_settings_hide_raw_key(api_client: TestClient, monkeypatch) -> None:
    register(api_client, "models@example.com")
    page = api_client.get("/app/settings")
    assert page.status_code == 200
    assert "OpenRouter API key" in page.text

    async def fake_validate(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr("app.api.llm_routes.validate_openrouter_key", fake_validate)
    saved = api_client.put(
        "/v1/llm/settings",
        json={"api_key": "sk-or-test-key-1234", "chat_model": DEFAULT_OPENROUTER_MODEL},
        headers=csrf_headers(api_client),
    )
    assert saved.status_code == 200, saved.text
    payload = saved.json()
    assert payload["has_key"] is True
    assert payload["key_last4"] == "1234"
    assert payload["chat_model"] == DEFAULT_OPENROUTER_MODEL
    assert "sk-or-test-key-1234" not in saved.text
    assert payload["using_operator_default"] is False

    switched = api_client.put(
        "/v1/llm/settings",
        json={"chat_model": "openai/gpt-5.6-luna"},
        headers=csrf_headers(api_client),
    )
    assert switched.status_code == 200
    assert switched.json()["chat_model"] == "openai/gpt-5.6-luna"
    assert switched.json()["key_last4"] == "1234"

    cleared = api_client.delete("/v1/llm/settings", headers=csrf_headers(api_client))
    assert cleared.status_code == 200
    assert cleared.json()["using_operator_default"] is True
    assert cleared.json()["has_key"] is False


def test_llm_settings_reject_bad_model(api_client: TestClient) -> None:
    register(api_client, "bad-model@example.com")
    response = api_client.put(
        "/v1/llm/settings",
        json={"api_key": "sk-or-test-key-1234", "chat_model": "not a model"},
        headers=csrf_headers(api_client),
    )
    assert response.status_code == 400


def test_llm_settings_require_key_before_model_only_update(api_client: TestClient) -> None:
    register(api_client, "need-key@example.com")
    response = api_client.put(
        "/v1/llm/settings",
        json={"chat_model": DEFAULT_OPENROUTER_MODEL},
        headers=csrf_headers(api_client),
    )
    assert response.status_code == 400
    assert "OpenRouter API key" in response.json()["detail"]


async def test_cache_isolated_by_chat_model(settings: Settings) -> None:
    cache = MemorySemanticCache(settings)
    response = QueryResponse(status="abstain", ticker="AAPL", abstain_reason="out_of_scope")
    first = set_chat_runtime(
        ChatRuntime("openrouter", "https://openrouter.ai/api/v1", ("k",), "openai/gpt-4o-mini")
    )
    try:
        await cache.store("AAPL", "Will AAPL close above 300 next Friday?", [1.0, 0.0], response)
        assert cache_scope() == "openrouter:openai/gpt-4o-mini"
        hit = await cache.lookup_exact("AAPL", "Will AAPL close above 300 next Friday?")
        assert hit is not None
    finally:
        reset_chat_runtime(first)

    second = set_chat_runtime(
        ChatRuntime("openrouter", "https://openrouter.ai/api/v1", ("k",), "google/gemini-3.5-flash")
    )
    try:
        miss = await cache.lookup_exact("AAPL", "Will AAPL close above 300 next Friday?")
        assert miss is None
    finally:
        reset_chat_runtime(second)
