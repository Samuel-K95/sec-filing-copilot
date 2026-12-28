from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.agent.schemas import QueryResponse


class ThreadCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    ticker: str = Field(default="AAPL", min_length=1, max_length=16)


class ThreadUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    ticker: str | None = Field(default=None, min_length=1, max_length=16)


class ThreadPublic(BaseModel):
    id: str
    title: str
    ticker: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    ticker: str | None = Field(default=None, min_length=1, max_length=16)
    web_search: bool = True


class MessagePublic(BaseModel):
    id: str
    thread_id: str
    role: Literal["user", "assistant"]
    content: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class ThreadDetail(ThreadPublic):
    messages: list[MessagePublic] = Field(default_factory=list)


class ChatTurnResponse(BaseModel):
    thread: ThreadPublic
    user_message: MessagePublic
    assistant_message: MessagePublic
    answer: QueryResponse
