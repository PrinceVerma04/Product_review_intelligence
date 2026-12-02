"""YouTube URL validation and video-ID extraction.

Only YouTube hosts are accepted (no open redirect / SSRF surface): the backend never fetches the
URL the user typed, it only extracts the 11-character video id and calls the official API.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from app.core.errors import InvalidURLError

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "gaming.youtube.com",
    "youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com",
}

PATH_PREFIXES = ("/embed/", "/v/", "/shorts/", "/live/", "/e/")

_TIME_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$")


@dataclass(frozen=True)
class VideoRef:
    video_id: str
    start_seconds: int | None = None

    @property
    def watch_url(self) -> str:
        return watch_url(self.video_id)


def watch_url(video_id: str, seconds: float | None = None) -> str:
    url = f"https://www.youtube.com/watch?v={video_id}"
    if seconds is not None and seconds >= 0:
        url += f"&t={int(seconds)}s"
    return url


def comment_url(video_id: str, comment_id: str) -> str:
    """Public link that opens the video with the comment highlighted (``lc`` parameter)."""
    return f"https://www.youtube.com/watch?v={video_id}&lc={comment_id}"


def format_timestamp(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _parse_start(value: str | None) -> int | None:
    if not value:
        return None
    if value.isdigit():
        return int(value)
    match = _TIME_RE.match(value)
    if not match or not any(match.groups()):
        return None
    h, m, s = (int(g) if g else 0 for g in match.groups())
    return h * 3600 + m * 60 + s


def is_valid_video_id(value: str) -> bool:
    return bool(VIDEO_ID_RE.match(value or ""))


def parse_youtube_url(raw: str, max_length: int = 2048) -> VideoRef:
    """Return the video reference for a YouTube URL (or a bare 11-char id).

    Raises ``InvalidURLError`` for anything else.
    """
    if raw is None:
        raise InvalidURLError("A YouTube URL is required.")
    text = raw.strip()
    if not text:
        raise InvalidURLError("A YouTube URL is required.")
    if len(text) > max_length:
        raise InvalidURLError(f"The URL is longer than {max_length} characters.")
    if any(ch.isspace() for ch in text):
        raise InvalidURLError()

    if is_valid_video_id(text):
        return VideoRef(text)

    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", text):
        text = "https://" + text
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https"):
        raise InvalidURLError("Only http(s) YouTube links are supported.")
    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        raise InvalidURLError("Only youtube.com and youtu.be links are supported.")

    query = parse_qs(parsed.query)
    start = _parse_start((query.get("t") or query.get("start") or [None])[0])
    video_id: str | None = None

    if host.endswith("youtu.be"):
        video_id = parsed.path.lstrip("/").split("/")[0]
    elif parsed.path in ("/watch", "/watch/"):
        video_id = (query.get("v") or [None])[0]
    else:
        for prefix in PATH_PREFIXES:
            if parsed.path.startswith(prefix):
                video_id = parsed.path[len(prefix):].split("/")[0]
                break
        if video_id is None and parsed.path.startswith("/attribution_link"):
            inner = (query.get("u") or [""])[0]
            inner_q = parse_qs(urlparse(inner).query)
            video_id = (inner_q.get("v") or [None])[0]

    if not video_id or not is_valid_video_id(video_id):
        raise InvalidURLError("Could not find a valid video id in that YouTube URL.")
    return VideoRef(video_id, start)
