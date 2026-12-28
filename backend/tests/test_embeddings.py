import pytest
from app.config import Settings
from app.llm.client import EmbeddingClient, LLMError


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.status_code = 200
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class FakeHttp:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.last_json: dict | None = None

    async def post(self, url: str, headers: dict, json: dict, **_kwargs: object) -> FakeResponse:
        self.last_json = json
        return FakeResponse(self.payload)


@pytest.mark.asyncio
async def test_embed_requests_configured_dimensions() -> None:
    settings = Settings(
        gemini_api_keys="test-key",
        embedding_model="gemini-embedding-2",
        embedding_dim=768,
    )
    http = FakeHttp({"data": [{"index": 0, "embedding": [0.1] * 768}]})
    client = EmbeddingClient(settings, http)  # type: ignore[arg-type]
    vectors = await client.embed(["supply chain risk"])
    assert http.last_json is not None
    assert http.last_json["dimensions"] == 768
    assert len(vectors[0]) == 768


@pytest.mark.asyncio
async def test_embed_rejects_wrong_dimension() -> None:
    settings = Settings(
        gemini_api_keys="test-key",
        embedding_model="gemini-embedding-2",
        embedding_dim=768,
    )
    http = FakeHttp({"data": [{"index": 0, "embedding": [0.1] * 3072}]})
    client = EmbeddingClient(settings, http)  # type: ignore[arg-type]
    with pytest.raises(LLMError, match="dimension mismatch"):
        await client.embed(["supply chain risk"])
