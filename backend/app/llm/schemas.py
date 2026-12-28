from datetime import datetime

from pydantic import BaseModel, Field


class ChatModelPublic(BaseModel):
    id: str
    label: str
    vendor: str


class LlmSettingsUpdate(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    chat_model: str = Field(min_length=3, max_length=128)


class LlmSettingsPublic(BaseModel):
    provider: str
    chat_model: str
    has_key: bool
    key_last4: str | None = None
    using_operator_default: bool
    default_model: str
    models: list[ChatModelPublic]
    updated_at: datetime | None = None
