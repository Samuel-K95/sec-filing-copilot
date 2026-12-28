from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class UsageMeter:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    embedding_tokens: int = 0

    def add_chat(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.prompt_tokens += max(prompt_tokens, 0)
        self.completion_tokens += max(completion_tokens, 0)

    def add_embedding(self, tokens: int) -> None:
        self.embedding_tokens += max(tokens, 0)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens + self.embedding_tokens


_USAGE: ContextVar[UsageMeter | None] = ContextVar("usage_meter", default=None)


def current_usage() -> UsageMeter | None:
    return _USAGE.get()


@contextmanager
def track_usage() -> Iterator[UsageMeter]:
    meter = UsageMeter()
    token = _USAGE.set(meter)
    try:
        yield meter
    finally:
        _USAGE.reset(token)
