from __future__ import annotations

import httpx

from app.config import Settings


class OpenRouterKeyError(ValueError):
    pass


async def validate_openrouter_key(
    http: httpx.AsyncClient, settings: Settings, api_key: str
) -> None:
    key = api_key.strip()
    if len(key) < 16:
        raise OpenRouterKeyError("OpenRouter API key looks too short")
    url = settings.openrouter_base_url.rstrip("/") + "/key"
    try:
        response = await http.get(
            url,
            headers={"Authorization": f"Bearer {key}"},
            timeout=settings.llm_timeout_seconds,
        )
    except httpx.HTTPError as exc:
        raise OpenRouterKeyError("could not reach OpenRouter to validate the API key") from exc
    if response.status_code in {401, 403}:
        raise OpenRouterKeyError("OpenRouter rejected this API key")
    if response.status_code >= 400:
        raise OpenRouterKeyError(f"OpenRouter key check failed ({response.status_code})")
