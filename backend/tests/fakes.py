import hashlib
import math
from typing import Any


class HashEmbedder:
    def __init__(self, dim: int = 32) -> None:
        self.dim = dim

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [_vector(text, self.dim) for text in texts]


class ScriptedChat:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, system: str, user: str) -> dict[str, Any]:
        self.calls.append((system, user))
        if not self.responses:
            raise AssertionError("no scripted chat responses left")
        return self.responses.pop(0)


def _vector(text: str, dim: int) -> list[float]:
    values = []
    seed = text.lower()
    for index in range(dim):
        digest = hashlib.sha256(f"{seed}:{index}".encode()).digest()
        values.append((digest[0] / 255.0) * 2 - 1)
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]
