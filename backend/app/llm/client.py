import asyncio
import json
import logging
import random
import re
from typing import Any, Protocol

import httpx

from app.config import Settings
from app.llm.runtime import ChatRuntime, current_retry_limit, resolve_chat_runtime
from app.telemetry.usage import current_usage

logger = logging.getLogger(__name__)
RETRYABLE = {429, 500, 502, 503, 504}
FALLBACK_MARKERS = (
    "404",
    "429",
    "500",
    "502",
    "503",
    "504",
    "failed after retries",
    "unavailable",
)
FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)
TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
JSON_ATTEMPTS = 3
_DEAD_MODEL_KEYS: dict[str, set[str]] = {}
_KEY_CURSOR: dict[str, int] = {}


def reset_llm_key_health() -> None:
    _DEAD_MODEL_KEYS.clear()
    _KEY_CURSOR.clear()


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
        payload = {
            "model": self.settings.embedding_model,
            "input": texts,
            "dimensions": self.settings.embedding_dim,
        }
        data = await self._post("/embeddings", payload)
        usage = data.get("usage") or {}
        meter = current_usage()
        if meter is not None:
            meter.add_embedding(int(usage.get("total_tokens") or usage.get("prompt_tokens") or 0))
        items = sorted(data.get("data", []), key=lambda item: item.get("index", 0))
        vectors = [item.get("embedding") for item in items]
        if len(vectors) != len(texts) or any(not isinstance(vector, list) for vector in vectors):
            raise LLMError("embedding provider returned an unexpected payload")
        expected = self.settings.embedding_dim
        if any(len(vector) != expected for vector in vectors):
            actual = len(vectors[0]) if vectors else 0
            raise LLMError(
                f"embedding dimension mismatch: expected {expected}, got {actual}"
            )
        return vectors  # type: ignore[return-value]

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        runtime = ChatRuntime(
            provider="gemini",
            base_url=self.settings.gemini_base_url,
            api_keys=tuple(self.settings.require_gemini_api_keys()),
            model=self.settings.embedding_model,
        )
        return await _post_json(self.http, self.settings, runtime, path, payload)


class ChatClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self.settings = settings
        self.http = http

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        runtime = resolve_chat_runtime(self.settings)
        payload = {
            "model": runtime.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        last_error: Exception | None = None
        for _attempt in range(JSON_ATTEMPTS):
            try:
                data = await _post_json(
                    self.http, self.settings, runtime, "/chat/completions", payload
                )
            except LLMError as exc:
                detail = str(exc).lower()
                if "response_format" not in detail and "json_object" not in detail:
                    raise
                payload.pop("response_format", None)
                data = await _post_json(
                    self.http, self.settings, runtime, "/chat/completions", payload
                )
            usage = data.get("usage") or {}
            meter = current_usage()
            if meter is not None:
                meter.add_chat(
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0),
                )
            try:
                parsed = _parse_json_content(data["choices"][0]["message"]["content"])
            except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError) as exc:
                last_error = exc
                logger.warning("retrying LLM request after invalid JSON")
                continue
            if not isinstance(parsed, dict):
                last_error = LLMError("chat provider JSON must be an object")
                logger.warning("retrying LLM request after non-object JSON")
                continue
            return parsed
        raise LLMError("chat provider returned invalid JSON") from last_error


def _parse_json_content(content: Any) -> Any:
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") in {None, "text"}:
                parts.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                parts.append(item)
        content = "".join(parts)
    if isinstance(content, dict):
        return content
    if not isinstance(content, str):
        raise ValueError("chat content was not text")
    text = FENCE_RE.sub("", content.strip()).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise
        snippet = TRAILING_COMMA_RE.sub(r"\1", text[start : end + 1])
        return json.loads(snippet)


async def _post_json(
    http: httpx.AsyncClient,
    settings: Settings,
    runtime: ChatRuntime,
    path: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    if not runtime.api_keys:
        raise LLMError("no API key is configured for this model")
    models = [str(payload.get("model") or runtime.model)]
    if path == "/chat/completions" and runtime.provider == "gemini":
        for fallback in settings.chat_fallback_model_list:
            if fallback not in models:
                models.append(fallback)
    last_error: LLMError | None = None
    for index, model in enumerate(models):
        attempt_payload = dict(payload)
        attempt_payload["model"] = model
        try:
            return await _post_json_with_model(
                http, settings, runtime, path, attempt_payload
            )
        except LLMError as exc:
            last_error = exc
            if index == len(models) - 1 or not _should_fallback(exc):
                raise
            logger.warning(
                "LLM model %s failed; falling back to %s",
                model,
                models[index + 1],
            )
    raise last_error or LLMError(f"LLM request failed after retries: {path}")


async def _post_json_with_model(
    http: httpx.AsyncClient,
    settings: Settings,
    runtime: ChatRuntime,
    path: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    url = runtime.base_url.rstrip("/") + path
    last_error: Exception | None = None
    model = str(payload.get("model") or runtime.model)
    retries = current_retry_limit(settings.llm_max_retries)
    saw_404 = False
    rounds = 0

    while rounds < retries:
        busy: set[str] = set()
        rotated = False
        while True:
            api_key = _next_api_key(runtime.api_keys, model, skip=busy)
            if api_key is None:
                break
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                **dict(runtime.extra_headers),
            }
            try:
                response = await http.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=settings.llm_timeout_seconds,
                )
            except httpx.HTTPError as exc:
                last_error = exc
                busy.add(api_key)
                rotated = True
                logger.warning(
                    "LLM transport error on %s; rotating API key (%s)",
                    model,
                    type(exc).__name__,
                )
                continue

            if response.status_code == 404:
                saw_404 = True
                last_error = LLMError(f"LLM 404 for {path}: {response.text[:300]}")
                _mark_key_dead(model, api_key)
                logger.warning("LLM 404 for model %s; skipping that API key", model)
                continue

            if response.status_code in RETRYABLE:
                last_error = LLMError(f"LLM {response.status_code} for {path}")
                busy.add(api_key)
                rotated = True
                logger.warning(
                    "LLM %s for model %s; rotating API key",
                    response.status_code,
                    model,
                )
                continue

            if response.status_code >= 400:
                raise LLMError(f"LLM {response.status_code}: {response.text[:300]}")

            data = response.json()
            if not isinstance(data, dict):
                raise LLMError("LLM response was not an object")
            return data

        if saw_404 and _next_api_key(runtime.api_keys, model) is None:
            raise LLMError(
                f"LLM 404 for {path}: model {model} is unavailable for the configured keys"
            )
        if not rotated:
            break
        rounds += 1
        if rounds < retries:
            await _backoff(rounds, reason="all live keys busy")

    raise LLMError(f"LLM request failed after retries: {path}") from last_error


def _next_api_key(
    keys: tuple[str, ...],
    model: str,
    skip: set[str] | None = None,
) -> str | None:
    dead = _DEAD_MODEL_KEYS.get(model, set())
    blocked = dead | (skip or set())
    if not keys:
        return None
    start = _KEY_CURSOR.get(model, 0) % len(keys)
    for offset in range(len(keys)):
        index = (start + offset) % len(keys)
        key = keys[index]
        if key in blocked:
            continue
        _KEY_CURSOR[model] = index + 1
        return key
    return None


def _mark_key_dead(model: str, api_key: str) -> None:
    _DEAD_MODEL_KEYS.setdefault(model, set()).add(api_key)


def _should_fallback(exc: LLMError) -> bool:
    detail = str(exc).lower()
    return any(marker in detail for marker in FALLBACK_MARKERS)


async def _backoff(attempt: int, reason: str = "") -> None:
    delay = min(2**attempt, 8) + random.uniform(0, 0.2)
    if reason:
        logger.warning("retrying LLM request after %.2fs (%s)", delay, reason)
    else:
        logger.warning("retrying LLM request after %.2fs", delay)
    await asyncio.sleep(delay)
