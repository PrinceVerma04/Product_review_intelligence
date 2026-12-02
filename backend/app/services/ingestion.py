"""Fetch and cache raw video data (metadata, transcript, comments) keyed by ``video_id``.

Raw rows are reused within ``cache.raw_ttl_hours`` unless ``refresh`` is requested. When the API
quota is exhausted, a stale cached copy is used (with a warning) rather than failing.
Raw data is only ever inserted/updated, never deleted by an analysis.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (CommentsDisabledError, QuotaExceededError, TranscriptUnavailableError,
                             UpstreamError, UpstreamTimeoutError)
from app.core.metrics import RunMetrics
from app.models import Comment, TranscriptSegment, Video
from app.services.transcript.base import TranscriptProvider
from app.services.youtube.client import RawComment, VideoMetadata, YouTubeClient


def hash_author(channel_id: str | None, salt: str) -> str | None:
    if not channel_id:
        return None
    return hashlib.sha256(f"{salt}:{channel_id}".encode("utf-8")).hexdigest()[:32]


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass
class IngestionResult:
    video: Video
    comments: list[Comment]
    segments: list[TranscriptSegment]
    warnings: list[str] = field(default_factory=list)
    cache: dict[str, bool] = field(default_factory=dict)  # part -> served from cache


class IngestionService:
    def __init__(self, session: Session, settings: Settings, youtube_factory: Callable[[], YouTubeClient],
                 transcript_provider: TranscriptProvider, metrics: RunMetrics | None = None) -> None:
        self.session = session
        self.settings = settings
        self.cfg = settings.pipeline
        self.youtube_factory = youtube_factory
        self.transcript_provider = transcript_provider
        self.metrics = metrics or RunMetrics()
        self._yt: YouTubeClient | None = None

    @property
    def youtube(self) -> YouTubeClient:
        if self._yt is None:
            self._yt = self.youtube_factory()
        return self._yt

    def close(self) -> None:
        if self._yt is not None:
            self.metrics.set("youtube_quota_units", self._yt.quota_units_used)
            self._yt.close()

    def _fresh(self, ts: datetime | None) -> bool:
        ts = _aware(ts)
        if ts is None:
            return False
        return datetime.now(timezone.utc) - ts < timedelta(hours=self.cfg.cache.raw_ttl_hours)

    # ------------------------------------------------------------------------------------
    def ingest_metadata(self, video_id: str, refresh: bool, warnings: list[str], cache: dict[str, bool]) -> Video:
        video = self.session.get(Video, video_id)
        if video is not None and not refresh and self._fresh(video.metadata_fetched_at):
            cache["metadata"] = True
            self.metrics.cache_hit()
            return video
        self.metrics.cache_miss()
        try:
            meta = self.youtube.get_video(video_id)
        except (QuotaExceededError, UpstreamError, UpstreamTimeoutError) as exc:
            if video is not None:
                warnings.append(f"Using cached video metadata: {exc.message}")
                cache["metadata"] = True
                return video
            raise
        video = self._upsert_video(video, meta)
        cache["metadata"] = False
        return video

    def _upsert_video(self, video: Video | None, meta: VideoMetadata) -> Video:
        if video is None:
            video = Video(id=meta.video_id)
            self.session.add(video)
        video.title = meta.title
        video.description = meta.description
        video.channel_id = meta.channel_id
        video.channel_title = meta.channel_title
        video.published_at = meta.published_at
        video.duration_seconds = meta.duration_seconds
        video.view_count = meta.view_count
        video.like_count = meta.like_count
        video.comment_count = meta.comment_count
        video.default_language = meta.default_language
        video.default_audio_language = meta.default_audio_language
        video.tags = meta.tags
        video.category_id = meta.category_id
        video.thumbnail_url = meta.thumbnail_url
        video.has_paid_product_placement = meta.has_paid_product_placement
        video.metadata_fetched_at = datetime.now(timezone.utc)
        self.session.flush()
        return video

    # ------------------------------------------------------------------------------------
    def ingest_transcript(self, video: Video, refresh: bool, warnings: list[str],
                          cache: dict[str, bool]) -> list[TranscriptSegment]:
        if not refresh and video.transcript_status in ("ok", "unavailable") and self._fresh(video.transcript_fetched_at):
            cache["transcript"] = True
            self.metrics.cache_hit()
            return list(video.segments)
        self.metrics.cache_miss()
        cache["transcript"] = False
        try:
            result = self.transcript_provider.fetch(video.id)
        except TranscriptUnavailableError as exc:
            video.transcript_status = "unavailable"
            reasons = exc.details.get("reasons") or [exc.message]
            video.transcript_note = "; ".join(reasons)[:2000]
            video.transcript_fetched_at = datetime.now(timezone.utc)
            warnings.append("Transcript unavailable")
            # keep previously stored segments (e.g. an earlier upload) if there are any
            return list(video.segments)
        self.session.execute(delete(TranscriptSegment).where(TranscriptSegment.video_id == video.id))
        self.session.flush()
        self.session.expire(video, ["segments"])
        segments = [
            TranscriptSegment(video_id=video.id, segment_index=i, start_time=s.start, end_time=s.end, text=s.text,
                              language=result.language, is_generated=result.is_generated, provider=result.provider)
            for i, s in enumerate(result.segments)
        ]
        self.session.add_all(segments)
        video.transcript_status = "ok"
        video.transcript_provider = result.provider
        video.transcript_language = result.language
        video.transcript_is_generated = result.is_generated
        video.transcript_note = "; ".join(result.notes)[:2000] or None
        video.transcript_fetched_at = datetime.now(timezone.utc)
        self.session.flush()
        return segments

    # ------------------------------------------------------------------------------------
    def _stored_comments(self, video_id: str, limit: int) -> list[Comment]:
        stmt = (select(Comment).where(Comment.video_id == video_id)
                .order_by(Comment.like_count.desc(), Comment.id).limit(limit))
        return list(self.session.scalars(stmt))

    def ingest_comments(self, video: Video, refresh: bool, warnings: list[str], cache: dict[str, bool]) -> list[Comment]:
        limits = self.cfg.limits
        complete_enough = video.comments_status in ("ok", "disabled") or (
            video.comments_status == "capped" and video.comments_total_fetched >= limits.max_comments)
        if not refresh and complete_enough and self._fresh(video.comments_fetched_at):
            cache["comments"] = True
            self.metrics.cache_hit()
            return self._stored_comments(video.id, limits.max_comments)
        self.metrics.cache_miss()
        cache["comments"] = False
        try:
            result = self.youtube.fetch_comments(video.id, limits.max_comments, limits.max_replies_per_thread)
        except CommentsDisabledError:
            result = None
            video.comments_status = "disabled"
        except (QuotaExceededError, UpstreamError, UpstreamTimeoutError) as exc:
            stored = self._stored_comments(video.id, limits.max_comments)
            if stored:
                warnings.append(f"Using cached comments: {exc.message}")
                cache["comments"] = True
                return stored
            raise
        if result is None or result.status == "disabled":
            video.comments_status = "disabled"
            video.comments_note = "Comments are disabled for this video."
            video.comments_fetched_at = datetime.now(timezone.utc)
            warnings.append("Comments are disabled for this video")
            return []
        salt = self.settings.author_hash_salt.get_secret_value()
        rows = self._upsert_comments(video.id, result.comments, salt)
        capped = len(result.comments) >= limits.max_comments
        video.comments_status = "partial" if result.status == "partial" else ("capped" if capped else "ok")
        video.comments_note = result.note
        video.comments_total_fetched = len(result.comments)
        video.comments_fetched_at = datetime.now(timezone.utc)
        if result.note:
            warnings.append(result.note)
        self.metrics.set("comment_pages", result.pages)
        return rows

    def _upsert_comments(self, video_id: str, raw: list[RawComment], salt: str) -> list[Comment]:
        ids = [c.comment_id for c in raw if c.comment_id]
        existing: dict[str, Comment] = {}
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            for row in self.session.scalars(select(Comment).where(Comment.id.in_(chunk))):
                existing[row.id] = row
        now = datetime.now(timezone.utc)
        out: list[Comment] = []
        seen: set[str] = set()
        for c in raw:
            if not c.comment_id or c.comment_id in seen:
                continue
            seen.add(c.comment_id)
            row = existing.get(c.comment_id)
            if row is None:
                row = Comment(id=c.comment_id, video_id=video_id)
                self.session.add(row)
            row.parent_id = c.parent_id
            row.text = c.text or ""
            row.author_hash = hash_author(c.author_channel_id, salt)
            row.like_count = c.like_count
            row.reply_count = c.reply_count
            row.published_at = c.published_at
            row.updated_at_yt = c.updated_at
            row.is_reply = c.is_reply
            row.fetched_at = now
            out.append(row)
        self.session.flush()
        return out

    # ------------------------------------------------------------------------------------
    def ingest(self, video_id: str, refresh: bool = False, fetch_transcript: bool = True,
               fetch_comments: bool = True, progress=None) -> IngestionResult:
        progress = progress or (lambda _stage: None)
        warnings: list[str] = []
        cache: dict[str, bool] = {}
        try:
            progress("extract_video_info")
            with self.metrics.stage("extract_video_info") as info:
                video = self.ingest_metadata(video_id, refresh, warnings, cache)
                info.update(cached=cache.get("metadata"), duration_seconds=video.duration_seconds)
            segments: list[TranscriptSegment] = []
            if fetch_transcript:
                progress("fetch_transcript")
                with self.metrics.stage("fetch_transcript") as info:
                    segments = self.ingest_transcript(video, refresh, warnings, cache)
                    info.update(cached=cache.get("transcript"), segments=len(segments),
                                provider=video.transcript_provider, status=video.transcript_status)
            comments: list[Comment] = []
            if fetch_comments:
                progress("fetch_comments")
                with self.metrics.stage("fetch_comments") as info:
                    comments = self.ingest_comments(video, refresh, warnings, cache)
                    info.update(cached=cache.get("comments"), comments=len(comments), status=video.comments_status)
            self.session.flush()
        finally:
            self.close()
        return IngestionResult(video, comments, segments, warnings, cache)
