from __future__ import annotations

import re
from dataclasses import dataclass

CUSTOM_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*/[a-zA-Z0-9._:-]+$")


@dataclass(frozen=True)
class ChatModelOption:
    id: str
    label: str
    vendor: str


CHAT_MODELS: tuple[ChatModelOption, ...] = (
    ChatModelOption("google/gemini-3.5-flash", "Gemini 3.5 Flash", "Google"),
    ChatModelOption("google/gemini-2.5-flash-lite", "Gemini 2.5 Flash Lite", "Google"),
    ChatModelOption("google/gemini-2.5-pro-preview", "Gemini 2.5 Pro", "Google"),
    ChatModelOption("openai/gpt-4o-mini", "GPT-4o mini", "OpenAI"),
    ChatModelOption("openai/gpt-4.1-mini", "GPT-4.1 mini", "OpenAI"),
    ChatModelOption("openai/gpt-5-mini", "GPT-5 mini", "OpenAI"),
    ChatModelOption("anthropic/claude-haiku-4.5", "Claude Haiku 4.5", "Anthropic"),
    ChatModelOption("anthropic/claude-sonnet-4.5", "Claude Sonnet 4.5", "Anthropic"),
    ChatModelOption("anthropic/claude-sonnet-4.6", "Claude Sonnet 4.6", "Anthropic"),
    ChatModelOption("meta-llama/llama-3.3-70b-instruct", "Llama 3.3 70B", "Meta"),
)

DEFAULT_OPENROUTER_MODEL = "google/gemini-3.5-flash"
ALLOWED_MODEL_IDS = {item.id for item in CHAT_MODELS}


def catalog_payload() -> list[dict[str, str]]:
    return [{"id": item.id, "label": item.label, "vendor": item.vendor} for item in CHAT_MODELS]


def normalize_chat_model(model: str) -> str:
    value = model.strip()
    if value in ALLOWED_MODEL_IDS:
        return value
    if CUSTOM_MODEL_RE.fullmatch(value):
        return value
    raise ValueError(
        "chat model must be one of the listed OpenRouter models or a provider/model id"
    )
