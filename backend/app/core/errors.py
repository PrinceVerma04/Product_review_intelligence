"""Application errors with stable codes and user-safe messages.

Users only ever see ``code`` + ``message``. Stack traces and upstream payloads go to the logs
(redacted), never into API responses.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    code = "internal_error"
    status_code = 500
    default_message = "Something went wrong while processing the request."

    def __init__(self, message: str | None = None, *, details: dict[str, Any] | None = None) -> None:
        self.message = message or self.default_message
        self.details = details or {}
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        return body


class InvalidURLError(AppError):
    code = "invalid_url"
    status_code = 400
    default_message = "That does not look like a valid YouTube video URL."


class ConfigurationError(AppError):
    code = "configuration_error"
    status_code = 503
    default_message = "The server is missing required configuration."


class VideoNotFoundError(AppError):
    code = "video_not_found"
    status_code = 404
    default_message = "The video was not found. It may be private, deleted or region-restricted."


class CommentsDisabledError(AppError):
    code = "comments_disabled"
    status_code = 409
    default_message = "Comments are disabled for this video."


class TranscriptUnavailableError(AppError):
    code = "transcript_unavailable"
    status_code = 404
    default_message = "Transcript unavailable for this video."


class QuotaExceededError(AppError):
    code = "quota_exceeded"
    status_code = 503
    default_message = "The YouTube API quota is exhausted for today. Cached analyses are still available."


class UpstreamTimeoutError(AppError):
    code = "upstream_timeout"
    status_code = 504
    default_message = "An upstream service timed out. Please try again."


class UpstreamError(AppError):
    code = "upstream_error"
    status_code = 502
    default_message = "An upstream service returned an error."


class InsufficientDataError(AppError):
    code = "insufficient_data"
    status_code = 422
    default_message = "Not enough transcript or comment data was available to analyse this video."


class LLMError(AppError):
    code = "llm_error"
    status_code = 502
    default_message = "The language model request failed."


class EmbeddingError(AppError):
    code = "embedding_error"
    status_code = 500
    default_message = "The embedding model failed to load or run."


class NotFoundError(AppError):
    code = "not_found"
    status_code = 404
    default_message = "Not found."


class SummaryNotAvailableError(AppError):
    code = "summary_not_available"
    status_code = 404
    default_message = "The video was analysed, but no summary exists in this language yet."


class RateLimitedError(AppError):
    code = "rate_limited"
    status_code = 429
    default_message = "Too many requests. Please wait a moment and try again."


class ValidationFailedError(AppError):
    code = "validation_error"
    status_code = 422
    default_message = "The request was invalid."


class UnauthorizedError(AppError):
    code = "unauthorized"
    status_code = 401
    default_message = "A valid admin token is required."
