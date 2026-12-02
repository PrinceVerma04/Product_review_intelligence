"""Offline sample videos backed by the synthetic seed evaluation set.

``demoVideo01`` ... ``demoVideo06`` behave like real video ids: the ingestion layer calls a
``SampleYouTubeClient`` / ``SampleTranscriptProvider`` that serve the fixture data through the same
interfaces as the YouTube API, so the demo, the API tests and the evaluation harness exercise the
real pipeline without network access or an API key. The data is synthetic (fictional products)
and is labelled as such in the UI.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT
from app.core.errors import TranscriptUnavailableError, VideoNotFoundError
from app.services.transcript.base import SegmentData, TranscriptProvider, TranscriptResult
from app.services.youtube.client import CommentFetchResult, RawComment, VideoMetadata

DATASET = PROJECT_ROOT / "evaluation" / "datasets" / "seed_eval_set.json"
_REF_TIME = datetime(2026, 9, 1, tzinfo=timezone.utc)


def sample_id(index: int) -> str:
    return f"demoVideo{index:02d}"


@lru_cache(maxsize=1)
def load_samples(path: str | None = None) -> dict[str, dict[str, Any]]:
    p = Path(path) if path else DATASET
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    return {sample_id(i + 1): v for i, v in enumerate(data.get("videos", []))}


def is_sample(video_id: str) -> bool:
    return video_id in load_samples()


def list_samples() -> list[dict[str, Any]]:
    return [{"video_id": vid, "title": v["title"], "channel": v.get("channel"), "video_key": v.get("video_key"),
             "synthetic": True} for vid, v in load_samples().items()]


def _duration(v: dict) -> int:
    segs = v.get("transcript_segments") or []
    return int(segs[-1]["end"]) if segs else 0


class SampleYouTubeClient:
    """Same interface as ``YouTubeClient`` for the sample ids; delegates real ids to ``fallback``."""

    def __init__(self, fallback_factory=None) -> None:
        self._fallback_factory = fallback_factory
        self._fallback = None
        self.quota_units_used = 0

    def _real(self):
        if self._fallback is None:
            if self._fallback_factory is None:
                raise VideoNotFoundError()
            self._fallback = self._fallback_factory()
        return self._fallback

    def get_video(self, video_id: str) -> VideoMetadata:
        v = load_samples().get(video_id)
        if v is None:
            return self._real().get_video(video_id)
        return VideoMetadata(
            video_id=video_id, title=v["title"], description=v.get("description", ""),
            channel_id=None, channel_title=v.get("channel"), published_at=_REF_TIME - timedelta(days=60),
            duration_seconds=_duration(v), view_count=None, like_count=None, comment_count=len(v.get("comments", [])),
            default_language=None, default_audio_language=v.get("transcript_language"), tags=[],
            category_id="28", thumbnail_url=None, has_paid_product_placement=None, privacy_status="public")

    def fetch_comments(self, video_id: str, max_comments: int, max_replies_per_thread: int = 20,
                       order: str | None = None) -> CommentFetchResult:
        v = load_samples().get(video_id)
        if v is None:
            return self._real().fetch_comments(video_id, max_comments, max_replies_per_thread, order)
        comments = []
        for c in v.get("comments", [])[:max_comments]:
            published = _REF_TIME - timedelta(days=c.get("published_days_ago", 10))
            comments.append(RawComment(
                comment_id=c["comment_id"], parent_id=c.get("parent_comment_id"), text=c["text"],
                author_channel_id=f"author-{c['comment_id']}", like_count=int(c.get("like_count", 0)),
                reply_count=int(c.get("reply_count", 0)), published_at=published, updated_at=published,
                is_reply=c.get("parent_comment_id") is not None))
        return CommentFetchResult(comments, "ok", None, sum(1 for c in comments if not c.is_reply), 1)

    def close(self) -> None:
        if self._fallback is not None:
            self._fallback.close()


class SampleTranscriptProvider(TranscriptProvider):
    name = "sample_fixture"

    def fetch(self, video_id: str) -> TranscriptResult:
        v = load_samples().get(video_id)
        if v is None:
            raise TranscriptUnavailableError("not a sample video")
        segs = [SegmentData(float(s["start"]), float(s["end"]), s["text"]) for s in v.get("transcript_segments", [])]
        return TranscriptResult(segs, self.name, v.get("transcript_language"), False)
