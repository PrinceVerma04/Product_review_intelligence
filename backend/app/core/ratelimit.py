"""Per-client fixed-window rate limiting.

In-memory by default; shared across API replicas through Redis when ``REDIS_URL`` is set
(INCR + EXPIRE on a per-minute key). Limits per bucket come from ``rate_limits`` in the config.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from app.core.config import Settings
from app.core.errors import RateLimitedError
from app.core.logging import get_logger

log = get_logger("ratelimit")


class RateLimiter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._counts: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()
        self._window = 0
        self._redis = None
        if settings.redis_url:
            try:
                import redis

                self._redis = redis.Redis.from_url(settings.redis_url, socket_timeout=1)
                self._redis.ping()
            except Exception as exc:  # noqa: BLE001 - fall back to memory, never block requests
                log.warning("redis unavailable for rate limiting; using memory",
                            extra={"fields": {"error": type(exc).__name__}})
                self._redis = None

    def limit_for(self, bucket: str) -> int:
        cfg = self.settings.pipeline.rate_limits
        return {"analyze": cfg.analyze_per_minute, "chat": cfg.chat_per_minute}.get(bucket, cfg.default_per_minute)

    def check(self, client: str, bucket: str) -> None:
        limit = self.limit_for(bucket)
        if limit <= 0:
            return
        window = int(time.time() // 60)
        key = f"pri:rl:{bucket}:{client}:{window}"
        if self._redis is not None:
            try:
                count = self._redis.incr(key)
                if count == 1:
                    self._redis.expire(key, 70)
                if count > limit:
                    raise RateLimitedError()
                return
            except RateLimitedError:
                raise
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            if window != self._window:
                self._counts.clear()
                self._window = window
            self._counts[key] += 1
            if self._counts[key] > limit:
                raise RateLimitedError()
