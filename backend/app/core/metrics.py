"""Per-run observability: stage timings, counters, cache hits, LLM latency and token usage.

A ``RunMetrics`` instance travels with one analysis job; its ``to_dict()`` is stored on the
``analyses.metrics`` column and exposed to developers through ``GET /api/videos/{id}/metrics``.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator

from app.core.logging import log_event


@dataclass
class LLMCall:
    purpose: str
    provider: str
    model: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    ok: bool = True
    error: str | None = None


@dataclass
class RunMetrics:
    video_id: str | None = None
    job_id: str | None = None
    stages: dict[str, dict[str, Any]] = field(default_factory=dict)
    counters: dict[str, float] = field(default_factory=dict)
    cache: dict[str, int] = field(default_factory=lambda: {"hits": 0, "misses": 0})
    llm_calls: list[LLMCall] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @contextmanager
    def stage(self, name: str, **fields: Any) -> Iterator[dict[str, Any]]:
        """Time a pipeline stage; the yielded dict can be filled with stage-specific counts."""
        info: dict[str, Any] = dict(fields)
        start = time.perf_counter()
        try:
            yield info
        finally:
            info["duration_ms"] = round((time.perf_counter() - start) * 1000, 1)
            self.stages[name] = info
            log_event(name, video_id=self.video_id, job_id=self.job_id, **info)

    def incr(self, key: str, value: float = 1) -> None:
        with self._lock:
            self.counters[key] = self.counters.get(key, 0) + value

    def set(self, key: str, value: float) -> None:
        self.counters[key] = value

    def cache_hit(self, n: int = 1) -> None:
        with self._lock:
            self.cache["hits"] += n

    def cache_miss(self, n: int = 1) -> None:
        with self._lock:
            self.cache["misses"] += n

    def record_llm(self, call: LLMCall) -> None:
        with self._lock:
            self.llm_calls.append(call)

    def record_error(self, stage: str, code: str, message: str) -> None:
        self.errors.append({"stage": stage, "code": code, "message": message})

    def to_dict(self) -> dict[str, Any]:
        llm = [c.__dict__ for c in self.llm_calls]
        return {
            "stages": self.stages,
            "counters": self.counters,
            "cache": self.cache,
            "llm_calls": llm,
            "llm_total_latency_ms": round(sum(c.latency_ms for c in self.llm_calls), 1),
            "llm_input_tokens": sum(c.input_tokens or 0 for c in self.llm_calls),
            "llm_output_tokens": sum(c.output_tokens or 0 for c in self.llm_calls),
            "errors": self.errors,
            "total_duration_ms": round(sum(s.get("duration_ms", 0) for s in self.stages.values()), 1),
        }


class NullMetrics(RunMetrics):
    """Metrics sink for code paths that run outside a job (tests, chat)."""
