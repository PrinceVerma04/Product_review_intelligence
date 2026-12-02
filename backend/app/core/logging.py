"""Structured JSON logging with secret redaction.

Usage::

    log_event("comment_relevance", video_id=vid, comments_processed=5000, relevant_comments=721,
              duration_ms=8230)

Every record passes through ``RedactingFilter`` which masks configured secret values and common
credential shapes (``key=...`` query params, ``sk-...``/``AIza...`` keys, bearer tokens), so a
stray URL or exception message cannot leak an API key into the logs.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

LOGGER_NAME = "pri"

_PATTERNS = [
    re.compile(r"(?i)([?&](?:key|api_key|apikey|token)=)[^&\s\"']+"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"\bgsk_[A-Za-z0-9]{12,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}"),
    re.compile(r"(?i)(x-api-key['\"]?\s*[:=]\s*['\"]?)[A-Za-z0-9._\-]{12,}"),
]

_secret_values: list[str] = []


def set_secret_values(values: list[str]) -> None:
    _secret_values.clear()
    _secret_values.extend(sorted({v for v in values if v}, key=len, reverse=True))


def redact(text: str) -> str:
    if not text:
        return text
    for value in _secret_values:
        if value in text:
            text = text.replace(value, "***")
    for pattern in _PATTERNS:
        if pattern.groups:
            text = pattern.sub(lambda m: m.group(1) + "***", text)
        else:
            text = pattern.sub("***", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact(record.msg)
        if record.args:
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            record.fields = {k: (redact(v) if isinstance(v, str) else v) for k, v in fields.items()}
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = f"{record.levelname:<7} {record.name}: {record.getMessage()}"
        fields = getattr(record, "fields", None)
        if fields:
            base += " " + " ".join(f"{k}={v}" for k, v in fields.items())
        if record.exc_info:
            base += "\n" + redact(self.formatException(record.exc_info))
        return base


_configured = False


def configure_logging(level: str = "INFO", json_output: bool = True, secrets: list[str] | None = None) -> None:
    global _configured
    set_secret_values(secrets or [])
    root = logging.getLogger(LOGGER_NAME)
    root.setLevel(level.upper())
    if not _configured:
        handler = logging.StreamHandler(sys.stdout)
        handler.addFilter(RedactingFilter())
        root.addHandler(handler)
        root.propagate = False
        _configured = True
    for handler in root.handlers:
        handler.setFormatter(JsonFormatter() if json_output else TextFormatter())
    # Third-party loggers can print request URLs (which may contain ?key=...). Keep them quiet
    # and redacted.
    for name in ("httpx", "httpcore", "urllib3", "googleapiclient"):
        lib = logging.getLogger(name)
        lib.setLevel(logging.WARNING)
        if not any(isinstance(f, RedactingFilter) for f in lib.filters):
            lib.addFilter(RedactingFilter())


def get_logger(name: str | None = None) -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def log_event(stage: str, level: int = logging.INFO, msg: str | None = None, **fields: Any) -> None:
    get_logger("events").log(level, msg or stage, extra={"fields": {"stage": stage, **fields}})
