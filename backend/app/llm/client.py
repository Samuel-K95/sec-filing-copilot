import asyncio
import json
import logging
import random
from typing import Any, Protocol

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)
RETRYABLE = {429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    pass


class SupportsEmbed(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class SupportsChat(Protocol):
    async def complete_json(self, system: str, user: str) -> dict[str, Any]: ...


class EmbeddingClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self.settings = settings
        self.http = http

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        payload = {"model": self.settings.embedding_model, "input": texts}
        data = await self._post("/embeddings", payload)
        items = sorted(data.get("data", []), key=lambda item: item.get("index", 0))
        vectors = [item.get("embedding") for item in items]
        if len(vectors) != len(texts) or any(not isinstance(vector, list) for vector in vectors):
            raise LLMError("embedding provider returned an unexpected payload")
        return vectors  # type: ignore[return-value]

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await _post_json(self.http, self.settings, path, payload)


class ChatClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self.settings = settings
        self.http = http

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        payload = {
            "model": self.settings.chat_model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        data = await _post_json(self.http, self.settings, "/chat/completions", payload)
        try:
            content = data["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMError("chat provider returned invalid JSON") from exc
        if not isinstance(parsed, dict):
            raise LLMError("chat provider JSON must be an object")
        return parsed


async def _post_json(
    http: httpx.AsyncClient,
    settings: Settings,
    path: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    api_key = settings.require_openai_api_key()
    url = settings.openai_base_url.rstrip("/") + path
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    last_error: Exception | None = None
    for attempt in range(1, settings.llm_max_retries + 1):
        try:
            response = await http.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            last_error = exc
            await _backoff(attempt)
            continue
        if response.status_code in RETRYABLE:
            last_error = LLMError(f"LLM {response.status_code} for {path}")
            await _backoff(attempt)
            continue
        if response.status_code >= 400:
            raise LLMError(f"LLM {response.status_code}: {response.text[:300]}")
        data = response.json()
        if not isinstance(data, dict):
            raise LLMError("LLM response was not an object")
        return data
    raise LLMError(f"LLM request failed after retries: {path}") from last_error


async def _backoff(attempt: int) -> None:
    delay = min(2**attempt, 8) + random.uniform(0, 0.2)
    logger.warning("retrying LLM request after %.2fs", delay)
    await asyncio.sleep(delay)
