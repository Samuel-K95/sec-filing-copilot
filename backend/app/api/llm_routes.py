from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import get_current_user, get_llm_store, require_csrf
from app.auth.store import UserRecord
from app.llm.catalog import DEFAULT_OPENROUTER_MODEL, catalog_payload, normalize_chat_model
from app.llm.openrouter import OpenRouterKeyError, validate_openrouter_key
from app.llm.schemas import ChatModelPublic, LlmSettingsPublic, LlmSettingsUpdate
from app.llm.store import LlmSettingsRecord, LlmSettingsStore, encryption_secret

router = APIRouter(prefix="/v1/llm", tags=["llm"])


def _public(record: LlmSettingsRecord | None, default_model: str) -> LlmSettingsPublic:
    models = [ChatModelPublic(**item) for item in catalog_payload()]
    if record is None:
        return LlmSettingsPublic(
            provider="gemini",
            chat_model=default_model,
            has_key=False,
            using_operator_default=True,
            default_model=default_model,
            models=models,
        )
    return LlmSettingsPublic(
        provider=record.provider,
        chat_model=record.chat_model,
        has_key=True,
        key_last4=record.key_last4,
        using_operator_default=False,
        default_model=default_model,
        models=models,
        updated_at=record.updated_at,
    )


@router.get("/models")
async def list_models(
    user: Annotated[UserRecord, Depends(get_current_user)],
) -> dict[str, object]:
    return {"models": catalog_payload(), "default_model": DEFAULT_OPENROUTER_MODEL}


@router.get("/settings", response_model=LlmSettingsPublic)
async def get_llm_settings(
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[LlmSettingsStore, Depends(get_llm_store)],
) -> LlmSettingsPublic:
    record = await store.get(user.id)
    return _public(record, request.app.state.settings.chat_model)


@router.put("/settings", response_model=LlmSettingsPublic)
async def update_llm_settings(
    body: LlmSettingsUpdate,
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[LlmSettingsStore, Depends(get_llm_store)],
) -> LlmSettingsPublic:
    require_csrf(request)
    try:
        chat_model = normalize_chat_model(body.chat_model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    existing = await store.get(user.id)
    api_key = (body.api_key or "").strip()
    settings = request.app.state.settings
    if api_key:
        try:
            await validate_openrouter_key(request.app.state.llm_http, settings, api_key)
        except OpenRouterKeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        record = await store.upsert(
            user.id, api_key, chat_model, encryption_secret(settings)
        )
        return _public(record, settings.chat_model)
    if existing is None:
        raise HTTPException(status_code=400, detail="paste an OpenRouter API key first")
    record = await store.update_model(user.id, chat_model)
    return _public(record, settings.chat_model)


@router.delete("/settings", response_model=LlmSettingsPublic)
async def clear_llm_settings(
    request: Request,
    user: Annotated[UserRecord, Depends(get_current_user)],
    store: Annotated[LlmSettingsStore, Depends(get_llm_store)],
) -> LlmSettingsPublic:
    require_csrf(request)
    await store.delete(user.id)
    return _public(None, request.app.state.settings.chat_model)
