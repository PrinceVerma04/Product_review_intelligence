"""Configurable LLM providers behind one small interface.

``LLM_PROVIDER`` selects: ``openai`` | ``groq`` (OpenAI-compatible REST) | ``anthropic`` (official
Anthropic SDK) | ``ollama`` (local REST) | ``none`` (no LLM; the deterministic extractive generator
is used). Every call returns text plus latency and token usage for observability. API keys come
from the environment only and never reach the frontend or the logs.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import Settings
from app.core.errors import ConfigurationError, LLMError
from app.core.logging import get_logger
from app.core.metrics import LLMCall, RunMetrics

log = get_logger("llm")


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    stop_reason: str | None = None


class LLMClient(Protocol):
    provider: str
    model: str

    def complete(self, system: str, user: str, *, json_schema: dict | None = None, max_tokens: int = 4096,
                 purpose: str = "summary") -> LLMResponse: ...


def _record(metrics: RunMetrics | None, purpose: str, resp: LLMResponse | None, provider: str, model: str,
            started: float, error: str | None = None) -> None:
    if metrics is None:
        return
    metrics.record_llm(LLMCall(purpose, provider, model, round((time.perf_counter() - started) * 1000, 1),
                               resp.input_tokens if resp else None, resp.output_tokens if resp else None,
                               ok=error is None, error=error))


def _retry_after_seconds(resp: httpx.Response) -> float | None:
    """Seconds requested by the provider (Retry-After header, or Groq/OpenAI rate-limit reset hints)."""
    for header in ("retry-after", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        value = resp.headers.get(header)
        if not value:
            continue
        try:
            return float(value)
        except ValueError:
            # "7.5s" / "1m2s" style durations
            total, num = 0.0, ""
            for ch in value:
                if ch.isdigit() or ch == ".":
                    num += ch
                elif ch in "hms" and num:
                    total += float(num) * {"h": 3600, "m": 60, "s": 1}[ch]
                    num = ""
            if total:
                return total
    return None


class _HttpRetryMixin:
    max_retries = 5
    max_wait_seconds = 65.0

    def _post(self, client: httpx.Client, url: str, payload: dict, headers: dict | None = None) -> dict:
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            wait: float | None = None
            try:
                resp = client.post(url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                last = exc
            except httpx.HTTPError as exc:
                last = exc
            else:
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code in (408, 409, 429) or resp.status_code >= 500:
                    last = LLMError(f"LLM provider returned {resp.status_code}")
                    wait = _retry_after_seconds(resp) if resp.status_code == 429 else None
                else:
                    detail = resp.text[:300]
                    raise LLMError(f"LLM request rejected ({resp.status_code}): {detail}",
                                   details={"status": resp.status_code})
            if attempt < self.max_retries:
                # honour the provider's rate-limit hint (per-minute token windows), else back off
                delay = wait + random.uniform(0.2, 1.0) if wait else 2 ** attempt + random.uniform(0, 0.5)
                time.sleep(min(self.max_wait_seconds, delay))
        raise LLMError(f"LLM request failed after retries: {type(last).__name__}")


class OpenAICompatibleClient(_HttpRetryMixin):
    """OpenAI Chat Completions API; also used for Groq's OpenAI-compatible endpoint."""

    def __init__(self, provider: str, model: str, api_key: str, base_url: str, timeout: float,
                 metrics: RunMetrics | None = None) -> None:
        self.provider = provider
        self.model = model
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout,
                                  headers={"Authorization": f"Bearer {api_key}"})
        self.metrics = metrics

    def complete(self, system: str, user: str, *, json_schema: dict | None = None, max_tokens: int = 4096,
                 purpose: str = "summary") -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        if self.model.startswith("openai/gpt-oss") or self.model.startswith(("o1", "o3", "o4", "gpt-5")):
            # reasoning models: keep reasoning short and leave room for it in the token budget
            payload["reasoning_effort"] = "low"
            payload.pop("temperature", None)
        started = time.perf_counter()
        try:
            data = self._post(self._http, "/chat/completions", payload)
            choice = (data.get("choices") or [{}])[0]
            text = ((choice.get("message") or {}).get("content") or "").strip()
            usage = data.get("usage") or {}
            resp = LLMResponse(text, self.provider, self.model, round((time.perf_counter() - started) * 1000, 1),
                               usage.get("prompt_tokens"), usage.get("completion_tokens"), choice.get("finish_reason"))
            if not text:
                raise LLMError("LLM returned an empty response")
        except LLMError as exc:
            _record(self.metrics, purpose, None, self.provider, self.model, started, exc.message)
            raise
        _record(self.metrics, purpose, resp, self.provider, self.model, started)
        return resp


class OllamaClient(_HttpRetryMixin):
    provider = "ollama"

    def __init__(self, model: str, base_url: str, timeout: float, metrics: RunMetrics | None = None) -> None:
        self.model = model
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self.metrics = metrics

    def complete(self, system: str, user: str, *, json_schema: dict | None = None, max_tokens: int = 4096,
                 purpose: str = "summary") -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": max_tokens},
        }
        if json_schema is not None:
            payload["format"] = json_schema
        started = time.perf_counter()
        try:
            data = self._post(self._http, "/api/chat", payload)
            text = ((data.get("message") or {}).get("content") or "").strip()
            resp = LLMResponse(text, self.provider, self.model, round((time.perf_counter() - started) * 1000, 1),
                               data.get("prompt_eval_count"), data.get("eval_count"), data.get("done_reason"))
            if not text:
                raise LLMError("LLM returned an empty response")
        except LLMError as exc:
            _record(self.metrics, purpose, None, self.provider, self.model, started, exc.message)
            raise
        _record(self.metrics, purpose, resp, self.provider, self.model, started)
        return resp


# Models that accept the server-side refusal fallback and the effort parameter.
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-sonnet-5-5")
_NO_EFFORT_MODELS = ("claude-haiku-4-5", "claude-sonnet-4-5")


class AnthropicClient:
    """Claude via the official ``anthropic`` SDK (Messages API).

    * Structured JSON output through ``output_config.format`` (json_schema).
    * ``output_config.effort`` is set explicitly on models that support it ("medium" for synthesis,
      "low" for light tasks), since Claude Opus 5.5 defaults to "medium" and others to "high".
    * Server-side refusal fallback (``fallbacks="default"``) is enabled on models that support it;
      a final ``stop_reason == "refusal"`` is surfaced as an ``LLMError`` and the pipeline falls back
      to the extractive generator.
    * The SDK retries 408/409/429/5xx/connection errors itself (``max_retries``).
    """

    provider = "anthropic"

    def __init__(self, model: str, api_key: str, timeout: float, metrics: RunMetrics | None = None,
                 effort: str = "medium") -> None:
        import anthropic

        self._anthropic = anthropic
        self.model = model
        self.client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=3)
        self.metrics = metrics
        self.effort = effort

    def complete(self, system: str, user: str, *, json_schema: dict | None = None, max_tokens: int = 16000,
                 purpose: str = "summary") -> LLMResponse:
        anthropic = self._anthropic
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max(max_tokens, 4096),
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        output_config: dict[str, Any] = {}
        if json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        if not self.model.startswith(_NO_EFFORT_MODELS):
            output_config["effort"] = self.effort
        if output_config:
            kwargs["output_config"] = output_config
        started = time.perf_counter()
        try:
            if self.model.startswith(_FALLBACK_MODELS):
                message = self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
            else:
                message = self.client.messages.create(**kwargs)
        except anthropic.AuthenticationError as exc:
            _record(self.metrics, purpose, None, self.provider, self.model, started, "authentication")
            raise LLMError("Anthropic authentication failed; check ANTHROPIC_API_KEY.") from exc
        except anthropic.BadRequestError as exc:
            _record(self.metrics, purpose, None, self.provider, self.model, started, "bad_request")
            raise LLMError(f"Anthropic rejected the request: {exc.message}"[:300],
                           details={"status": exc.status_code}) from exc
        except anthropic.RateLimitError as exc:
            _record(self.metrics, purpose, None, self.provider, self.model, started, "rate_limited")
            raise LLMError("Anthropic rate limit reached after retries.") from exc
        except anthropic.APIStatusError as exc:
            _record(self.metrics, purpose, None, self.provider, self.model, started, f"status_{exc.status_code}")
            raise LLMError(f"Anthropic API error ({exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            _record(self.metrics, purpose, None, self.provider, self.model, started, "connection")
            raise LLMError("Could not reach the Anthropic API.") from exc
        if message.stop_reason == "refusal":
            _record(self.metrics, purpose, None, self.provider, self.model, started, "refusal")
            raise LLMError("The model declined this request.")
        text = "".join(b.text for b in message.content if getattr(b, "type", None) == "text").strip()
        usage = getattr(message, "usage", None)
        resp = LLMResponse(text, self.provider, getattr(message, "model", self.model),
                           round((time.perf_counter() - started) * 1000, 1),
                           getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None),
                           message.stop_reason)
        if not text:
            _record(self.metrics, purpose, None, self.provider, self.model, started, "empty")
            raise LLMError("LLM returned an empty response")
        _record(self.metrics, purpose, resp, self.provider, self.model, started)
        return resp


def get_llm(settings: Settings, *, fast: bool = False, metrics: RunMetrics | None = None) -> LLMClient | None:
    """Build the configured client, or None when LLM_PROVIDER=none."""
    provider = settings.llm_provider
    if provider == "none":
        return None
    model = settings.resolved_llm_fast_model() if fast else settings.resolved_llm_model()
    assert model is not None
    timeout = settings.llm_timeout_seconds
    if provider in ("openai", "groq"):
        key = settings.openai_api_key if provider == "openai" else settings.groq_api_key
        if key is None or not key.get_secret_value():
            raise ConfigurationError(f"LLM_PROVIDER={provider} but its API key is not set.")
        base = (settings.openai_base_url or "https://api.openai.com/v1") if provider == "openai" \
            else "https://api.groq.com/openai/v1"
        return OpenAICompatibleClient(provider, model, key.get_secret_value(), base, timeout, metrics)
    if provider == "anthropic":
        key = settings.anthropic_api_key
        if key is None or not key.get_secret_value():
            raise ConfigurationError("LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set.")
        return AnthropicClient(model, key.get_secret_value(), timeout, metrics, effort="low" if fast else "medium")
    if provider == "ollama":
        return OllamaClient(model, settings.ollama_base_url, timeout, metrics)
    raise ConfigurationError(f"Unknown LLM_PROVIDER {provider!r}")


def is_too_large(exc: LLMError) -> bool:
    """Provider rejected the request because prompt + output budget exceed its limits."""
    status = (exc.details or {}).get("status")
    text = exc.message.lower()
    return status == 413 or "too large" in text or "context length" in text or "maximum context" in text


def repair_truncated_json(text: str) -> str | None:
    """Salvage a JSON object cut off by an output-token limit: keep everything up to the last complete
    value inside an array/object and close the open brackets. Returns None if nothing is salvageable."""
    start = text.find("{")
    if start < 0:
        return None
    stack: list[str] = []
    in_string = escaped = False
    best: tuple[int, list[str]] | None = None
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if not stack:
                break
            stack.pop()
            if not stack:
                return text[start:i + 1]
            best = (i + 1, list(stack))  # a complete value just closed inside a container
    if best is None:
        return None
    end, open_closers = best
    return text[start:end] + "".join(reversed(open_closers))


def parse_json_response(text: str) -> dict:
    """Parse a JSON object from a model response (tolerates code fences, leading prose and output
    truncated by a token limit)."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        data = None
        if start >= 0 and end > start:
            try:
                data = json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                data = None
        if data is None:
            repaired = repair_truncated_json(cleaned)
            if repaired is None:
                raise LLMError("The model did not return JSON.")
            try:
                data = json.loads(repaired)
            except json.JSONDecodeError as exc:
                raise LLMError("The model returned malformed JSON.") from exc
    if not isinstance(data, dict):
        raise LLMError("The model returned JSON that is not an object.")
    return data
