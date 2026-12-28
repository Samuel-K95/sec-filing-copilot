from __future__ import annotations

import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import Settings
from app.telemetry.usage import UsageMeter

logger = logging.getLogger(__name__)

# gpt-4o-mini / text-embedding-3-small list prices, USD per token.
CHAT_INPUT_COST = 0.15 / 1_000_000
CHAT_OUTPUT_COST = 0.60 / 1_000_000
EMBED_COST = 0.02 / 1_000_000


@dataclass
class SpanRecord:
    name: str
    started_at: float
    ended_at: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def latency_ms(self) -> float | None:
        if self.ended_at is None:
            return None
        return round((self.ended_at - self.started_at) * 1000, 2)


@dataclass
class TraceRecord:
    trace_id: str
    ticker: str
    question: str
    started_at: datetime
    cache_hit: bool = False
    status: str | None = None
    ttft_ms: float | None = None
    latency_ms: float | None = None
    retrieval_score: float | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    embedding_tokens: int = 0
    cost_usd: float = 0.0
    spans: list[SpanRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "ticker": self.ticker,
            "question": self.question,
            "started_at": self.started_at.isoformat(),
            "cache_hit": self.cache_hit,
            "status": self.status,
            "ttft_ms": self.ttft_ms,
            "latency_ms": self.latency_ms,
            "retrieval_score": self.retrieval_score,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "embedding_tokens": self.embedding_tokens,
            "cost_usd": self.cost_usd,
            "spans": [
                {
                    "name": span.name,
                    "latency_ms": span.latency_ms,
                    "metadata": span.metadata,
                }
                for span in self.spans
            ],
        }


class Tracer:
    def __init__(self, settings: Settings, http: httpx.AsyncClient, maxlen: int = 200) -> None:
        self.settings = settings
        self.http = http
        self.traces: deque[TraceRecord] = deque(maxlen=maxlen)

    def start(self, ticker: str, question: str) -> TraceRecord:
        trace = TraceRecord(
            trace_id=str(uuid.uuid4()),
            ticker=ticker.upper(),
            question=question,
            started_at=datetime.now(UTC),
        )
        self.traces.appendleft(trace)
        return trace

    def span(self, trace: TraceRecord, name: str, **metadata: Any) -> SpanRecord:
        span = SpanRecord(name=name, started_at=time.perf_counter(), metadata=metadata)
        trace.spans.append(span)
        return span

    def end_span(self, span: SpanRecord, **metadata: Any) -> None:
        span.ended_at = time.perf_counter()
        span.metadata.update(metadata)

    def finish(
        self,
        trace: TraceRecord,
        *,
        status: str,
        cache_hit: bool,
        ttft_ms: float,
        latency_ms: float,
        usage: UsageMeter | None,
        retrieval_score: float | None = None,
    ) -> None:
        trace.status = status
        trace.cache_hit = cache_hit
        trace.ttft_ms = round(ttft_ms, 2)
        trace.latency_ms = round(latency_ms, 2)
        trace.retrieval_score = retrieval_score
        if usage is not None:
            trace.prompt_tokens = usage.prompt_tokens
            trace.completion_tokens = usage.completion_tokens
            trace.embedding_tokens = usage.embedding_tokens
            trace.cost_usd = round(
                usage.prompt_tokens * CHAT_INPUT_COST
                + usage.completion_tokens * CHAT_OUTPUT_COST
                + usage.embedding_tokens * EMBED_COST,
                6,
            )

    async def publish(self, trace: TraceRecord) -> None:
        public_key = self.settings.langfuse_public_key.strip()
        secret_key = self.settings.langfuse_secret_key.strip()
        if not public_key or not secret_key:
            return
        batch: list[dict[str, Any]] = [
            {
                "id": trace.trace_id,
                "type": "trace-create",
                "timestamp": trace.started_at.isoformat(),
                "body": {
                    "id": trace.trace_id,
                    "name": "filing-query",
                    "input": {"ticker": trace.ticker, "question": trace.question},
                    "output": {"status": trace.status, "cache_hit": trace.cache_hit},
                    "metadata": trace.to_dict(),
                },
            }
        ]
        for index, span in enumerate(trace.spans):
            batch.append(
                {
                    "id": f"{trace.trace_id}-{index}",
                    "type": "span-create",
                    "timestamp": trace.started_at.isoformat(),
                    "body": {
                        "id": f"{trace.trace_id}-{index}",
                        "traceId": trace.trace_id,
                        "name": span.name,
                        "metadata": span.metadata,
                        "startTime": trace.started_at.isoformat(),
                    },
                }
            )
        payload = {"batch": batch}
        url = self.settings.langfuse_host.rstrip("/") + "/api/public/ingestion"
        try:
            response = await self.http.post(url, json=payload, auth=(public_key, secret_key))
            if response.status_code >= 400:
                logger.warning("langfuse ingest failed: %s", response.status_code)
        except httpx.HTTPError:
            logger.warning("langfuse ingest unavailable", exc_info=True)

    def summary(self) -> dict[str, Any]:
        rows = list(self.traces)
        if not rows:
            return {
                "requests": 0,
                "cache_hit_rate": 0.0,
                "median_ttft_ms": None,
                "median_latency_ms": None,
                "total_cost_usd": 0.0,
                "recent": [],
            }
        ttfts = sorted(item.ttft_ms for item in rows if item.ttft_ms is not None)
        latencies = sorted(item.latency_ms for item in rows if item.latency_ms is not None)
        hits = sum(1 for item in rows if item.cache_hit)
        return {
            "requests": len(rows),
            "cache_hit_rate": round(hits / len(rows), 4),
            "median_ttft_ms": _median(ttfts),
            "median_latency_ms": _median(latencies),
            "total_cost_usd": round(sum(item.cost_usd for item in rows), 6),
            "recent": [item.to_dict() for item in rows[:25]],
        }


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    mid = len(values) // 2
    if len(values) % 2:
        return values[mid]
    return round((values[mid - 1] + values[mid]) / 2, 2)
