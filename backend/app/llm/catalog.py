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
    ChatModelOption("google/gemini-3.8-flash", "Gemini 3.8 Flash", "Google"),
    ChatModelOption("google/gemini-3.7-flash", "Gemini 3.7 Flash", "Google"),
    ChatModelOption("google/gemini-3.6-flash", "Gemini 3.6 Flash", "Google"),
    ChatModelOption("google/gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite", "Google"),
    ChatModelOption("google/gemini-4-neon", "Gemini 4 Neon", "Google"),
    ChatModelOption("google/gemini-helium", "Gemini Helium", "Google"),
    ChatModelOption("openai/gpt-5.6-luna", "GPT-5.6 Luna", "OpenAI"),
    ChatModelOption("openai/gpt-5.6-terra", "GPT-5.6 Terra", "OpenAI"),
    ChatModelOption("openai/gpt-5.6-sol", "GPT-5.6 Sol", "OpenAI"),
    ChatModelOption("openai/gpt-6-luna", "GPT-6 Luna", "OpenAI"),
    ChatModelOption("openai/gpt-6-sol", "GPT-6 Sol", "OpenAI"),
    ChatModelOption("openai/gpt-6-astra", "GPT-6 Astra", "OpenAI"),
    ChatModelOption("openai/gpt-6.2-sol", "GPT-6.2 Sol", "OpenAI"),
    ChatModelOption("openai/gpt-6.2-astra", "GPT-6.2 Astra", "OpenAI"),
    ChatModelOption("openai/gpt-6.3-astra", "GPT-6.3 Astra", "OpenAI"),
    ChatModelOption("anthropic/claude-haiku-5.5", "Claude Haiku 5.5", "Anthropic"),
    ChatModelOption("anthropic/claude-sonnet-5.5", "Claude Sonnet 5.5", "Anthropic"),
    ChatModelOption("anthropic/claude-sonnet-5.6", "Claude Sonnet 5.6", "Anthropic"),
    ChatModelOption("anthropic/claude-opus-5.5", "Claude Opus 5.5", "Anthropic"),
    ChatModelOption("anthropic/claude-opus-5.6", "Claude Opus 5.6", "Anthropic"),
    ChatModelOption("anthropic/claude-fable-5.2", "Claude Fable 5.2", "Anthropic"),
    ChatModelOption("x-ai/grok-4.6", "Grok 4.6", "xAI"),
    ChatModelOption("x-ai/grok-4.7", "Grok 4.7", "xAI"),
    ChatModelOption("deepseek/deepseek-v4.1-flash", "DeepSeek V4.1 Flash", "DeepSeek"),
    ChatModelOption("deepseek/deepseek-v4-pro-0813", "DeepSeek V4 Pro", "DeepSeek"),
    ChatModelOption("qwen/qwen3.8-flash", "Qwen 3.8 Flash", "Qwen"),
    ChatModelOption("qwen/qwen4-max", "Qwen 4 Max", "Qwen"),
    ChatModelOption("mistralai/mistral-5-flash", "Mistral 5 Flash", "Mistral"),
    ChatModelOption("mistralai/mistral-large-4-0", "Mistral Large 4", "Mistral"),
)

DEFAULT_OPENROUTER_MODEL = "google/gemini-3.8-flash"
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
