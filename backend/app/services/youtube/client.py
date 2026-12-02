"""YouTube Data API v3 client (official REST API, API-key auth).

Implements metadata retrieval, comment-thread + reply pagination, retries with exponential
backoff, client-side rate limiting, quota accounting (every ``list`` call costs 1 unit) and
mapping of API error reasons to application errors. The API key is sent only to
googleapis.com, is never logged and is never exposed to the frontend.
"""

from __future__ import annotations

import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

import httpx

from app.core.config import YouTubeCfg
from app.core.errors import (AppError, CommentsDisabledError, ConfigurationError, QuotaExceededError, UpstreamError,
                             UpstreamTimeoutError, VideoNotFoundError)
from app.core.logging import get_logger, log_event

log = get_logger("youtube")

API_BASE = "https://www.googleapis.com/youtube/v3"
_RETRY_STATUS = {429, 500, 502, 503, 504}
_RETRY_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "backendError", "processingFailure"}
_QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded", "dailyLimitExceededUnreg"}
_DURATION_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$")


@dataclass
class VideoMetadata:
    video_id: str
    title: str
    description: str
    channel_id: str | None = None
    channel_title: str | None = None
    published_at: datetime | None = None
    duration_seconds: int | None = None
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    default_language: str | None = None
    default_audio_language: str | None = None
    tags: list[str] = field(default_factory=list)
    category_id: str | None = None
    thumbnail_url: str | None = None
    has_paid_product_placement: bool | None = None
    privacy_status: str | None = None
    live_broadcast_content: str | None = None


@dataclass
class RawComment:
    comment_id: str
    parent_id: str | None
    text: str
    author_channel_id: str | None
    like_count: int
    reply_count: int
    published_at: datetime | None
    updated_at: datetime | None
    is_reply: bool


@dataclass
class CommentFetchResult:
    comments: list[RawComment]
    status: str  # ok | disabled | partial
    note: str | None = None
    threads_seen: int = 0
    pages: int = 0


def parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_iso_duration(value: str | None) -> int | None:
    if not value:
        return None
    match = _DURATION_RE.match(value)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = (int(days or 0) * 86400 + int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds or 0))
    return int(total)


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class _RateLimiter:
    def __init__(self, per_second: float) -> None:
        self.min_interval = 1.0 / per_second if per_second > 0 else 0.0
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        if self.min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self.min_interval
        if delay > 0:
            time.sleep(delay)


class YouTubeClient:
    def __init__(self, api_key: str | None, cfg: YouTubeCfg | None = None,
                 transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        if not api_key:
            raise ConfigurationError("YOUTUBE_API_KEY is not configured on the server.")
        self.cfg = cfg or YouTubeCfg()
        self._key = api_key
        self._http = httpx.Client(base_url=API_BASE, timeout=self.cfg.timeout_seconds, transport=transport,
                                  headers={"Accept": "application/json"})
        self._limiter = _RateLimiter(self.cfg.requests_per_second)
        self._sleep = sleep
        self._units_lock = threading.Lock()
        self.quota_units_used = 0

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "YouTubeClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------------------------
    # Low-level request with retries + error mapping
    # ------------------------------------------------------------------------------------
    def _get(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        attempts = self.cfg.max_retries + 1
        last_error: AppError | None = None
        for attempt in range(attempts):
            self._limiter.wait()
            try:
                response = self._http.get(endpoint, params={**params, "key": self._key})
            except httpx.TimeoutException:
                last_error = UpstreamTimeoutError("The YouTube API timed out.")
            except httpx.HTTPError as exc:
                last_error = UpstreamError(f"Could not reach the YouTube API ({type(exc).__name__}).")
            else:
                with self._units_lock:
                    self.quota_units_used += 1
                if response.status_code == 200:
                    return response.json()
                error = self._map_error(response)
                if not getattr(error, "retryable", False):
                    raise error
                last_error = error
            if attempt < attempts - 1:
                delay = min(30.0, (2 ** attempt) + random.uniform(0, 0.5))
                log_event("youtube_retry", endpoint=endpoint, attempt=attempt + 1, delay_s=round(delay, 2),
                          error=last_error.code if last_error else None)
                self._sleep(delay)
        assert last_error is not None
        raise last_error

    @staticmethod
    def _reasons(payload: dict[str, Any]) -> tuple[set[str], str]:
        err = payload.get("error") or {}
        reasons = {e.get("reason", "") for e in err.get("errors", []) if isinstance(e, dict)}
        for detail in err.get("details", []) or []:
            if isinstance(detail, dict) and detail.get("reason"):
                reasons.add(detail["reason"])
        return reasons, str(err.get("message", ""))

    def _map_error(self, response: httpx.Response) -> AppError:
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        reasons, message = self._reasons(payload)
        status = response.status_code
        if reasons & _QUOTA_REASONS:
            return QuotaExceededError()
        if "commentsDisabled" in reasons:
            return CommentsDisabledError()
        if status == 404 or "videoNotFound" in reasons:
            return VideoNotFoundError()
        if status in (400, 403) and ({"keyInvalid", "API_KEY_INVALID", "keyExpired", "accessNotConfigured"} & reasons
                                     or "API key not valid" in message):
            return ConfigurationError("The YouTube API key is invalid or the YouTube Data API is not enabled.")
        if status == 403 and "forbidden" in reasons:
            return VideoNotFoundError("This video's data is not accessible (private or restricted).")
        if status in _RETRY_STATUS or reasons & _RETRY_REASONS:
            err = UpstreamError(f"YouTube API temporary error ({status}).")
            err.retryable = True  # type: ignore[attr-defined]
            return err
        err = UpstreamError(f"YouTube API error ({status}).", details={"reasons": sorted(reasons)})
        if status == 400 and reasons & {"invalidPart", "unknownPart"}:
            err.code = "invalid_part"
        return err

    # ------------------------------------------------------------------------------------
    # Metadata
    # ------------------------------------------------------------------------------------
    def get_video(self, video_id: str) -> VideoMetadata:
        parts = "snippet,statistics,contentDetails,status,paidProductPlacementDetails"
        try:
            data = self._get("videos", {"part": parts, "id": video_id})
        except UpstreamError as exc:
            if exc.code != "invalid_part":
                raise
            data = self._get("videos", {"part": "snippet,statistics,contentDetails,status", "id": video_id})
        items = data.get("items") or []
        if not items:
            raise VideoNotFoundError()
        item = items[0]
        snippet = item.get("snippet", {})
        stats = item.get("statistics", {})
        details = item.get("contentDetails", {})
        status = item.get("status", {})
        thumbs = snippet.get("thumbnails", {})
        thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
        paid = item.get("paidProductPlacementDetails", {})
        return VideoMetadata(
            video_id=video_id,
            title=snippet.get("title", ""),
            description=snippet.get("description", ""),
            channel_id=snippet.get("channelId"),
            channel_title=snippet.get("channelTitle"),
            published_at=parse_iso_datetime(snippet.get("publishedAt")),
            duration_seconds=parse_iso_duration(details.get("duration")),
            view_count=_int(stats.get("viewCount")),
            like_count=_int(stats.get("likeCount")),
            comment_count=_int(stats.get("commentCount")),
            default_language=snippet.get("defaultLanguage"),
            default_audio_language=snippet.get("defaultAudioLanguage"),
            tags=list(snippet.get("tags") or [])[:50],
            category_id=snippet.get("categoryId"),
            thumbnail_url=thumb,
            has_paid_product_placement=paid.get("hasPaidProductPlacement"),
            privacy_status=status.get("privacyStatus"),
            live_broadcast_content=snippet.get("liveBroadcastContent"),
        )

    # ------------------------------------------------------------------------------------
    # Comments
    # ------------------------------------------------------------------------------------
    @staticmethod
    def _to_comment(item: dict[str, Any], parent_id: str | None, reply_count: int = 0) -> RawComment:
        snip = item.get("snippet", {})
        author = (snip.get("authorChannelId") or {}).get("value")
        return RawComment(
            comment_id=item.get("id", ""),
            parent_id=parent_id,
            text=snip.get("textDisplay") or snip.get("textOriginal") or "",
            author_channel_id=author,
            like_count=_int(snip.get("likeCount")) or 0,
            reply_count=reply_count,
            published_at=parse_iso_datetime(snip.get("publishedAt")),
            updated_at=parse_iso_datetime(snip.get("updatedAt")),
            is_reply=parent_id is not None,
        )

    def _fetch_replies(self, parent_id: str, limit: int) -> list[RawComment]:
        replies: list[RawComment] = []
        token: str | None = None
        while len(replies) < limit:
            params = {"part": "snippet", "parentId": parent_id, "maxResults": 100, "textFormat": "plainText"}
            if token:
                params["pageToken"] = token
            data = self._get("comments", params)
            for item in data.get("items", []):
                replies.append(self._to_comment(item, parent_id))
                if len(replies) >= limit:
                    break
            token = data.get("nextPageToken")
            if not token:
                break
        return replies

    def fetch_comments(self, video_id: str, max_comments: int, max_replies_per_thread: int = 20,
                       order: str | None = None) -> CommentFetchResult:
        """Fetch top-level comments and replies until ``max_comments`` is reached.

        Inline replies returned with each thread are used first; threads with more replies than
        the inline set get extra ``comments.list`` calls (bounded by ``max_replies_per_thread``),
        executed with a small thread pool.
        """
        comments: list[RawComment] = []
        need_more_replies: list[tuple[str, int, int]] = []  # (thread id, already have, total)
        token: str | None = None
        pages = threads = 0
        status, note = "ok", None
        try:
            while len(comments) < max_comments:
                params: dict[str, Any] = {"part": "snippet,replies", "videoId": video_id, "maxResults": 100,
                                          "textFormat": "plainText", "order": order or self.cfg.comment_order}
                if token:
                    params["pageToken"] = token
                data = self._get("commentThreads", params)
                pages += 1
                for thread in data.get("items", []):
                    threads += 1
                    snip = thread.get("snippet", {})
                    top = snip.get("topLevelComment") or {}
                    total_replies = _int(snip.get("totalReplyCount")) or 0
                    comments.append(self._to_comment(top, None, total_replies))
                    inline = (thread.get("replies") or {}).get("comments") or []
                    for reply in inline[:max_replies_per_thread]:
                        comments.append(self._to_comment(reply, top.get("id")))
                    have = min(len(inline), max_replies_per_thread)
                    if total_replies > have and have < max_replies_per_thread:
                        need_more_replies.append((top.get("id"), have, total_replies))
                    if len(comments) >= max_comments:
                        break
                token = data.get("nextPageToken")
                if not token:
                    break
        except CommentsDisabledError:
            return CommentFetchResult([], "disabled", "Comments are disabled for this video.", 0, pages)
        except (QuotaExceededError, UpstreamError, UpstreamTimeoutError) as exc:
            if not comments:
                raise
            status, note = "partial", f"Comment fetching stopped early: {exc.message}"

        budget = max_comments - len(comments)
        if budget > 0 and need_more_replies and status == "ok":
            jobs = []
            for thread_id, have, total in need_more_replies:
                if budget <= 0:
                    break
                want = min(max_replies_per_thread, total)
                jobs.append((thread_id, have, want))
                budget -= max(0, want - have)
            seen = {c.comment_id for c in comments}
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = {pool.submit(self._fetch_replies, tid, want): tid for tid, _have, want in jobs}
                for future, tid in futures.items():
                    try:
                        for reply in future.result():
                            if reply.comment_id not in seen and len(comments) < max_comments:
                                seen.add(reply.comment_id)
                                comments.append(reply)
                    except AppError as exc:
                        status = "partial"
                        note = f"Some replies could not be fetched: {exc.message}"
                        log.warning("reply fetch failed", extra={"fields": {"thread": tid, "code": exc.code}})
        return CommentFetchResult(comments[:max_comments], status, note, threads, pages)
