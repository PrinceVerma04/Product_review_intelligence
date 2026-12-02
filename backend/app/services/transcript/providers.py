"""Concrete transcript providers.

* ``YouTubeCaptionProvider`` - public caption tracks via ``youtube-transcript-api`` (one request
  per video; no bulk scraping, no access-control bypass). YouTube may block requests from some
  cloud IP ranges; that surfaces as "Transcript unavailable" with the reason.
* ``ExternalTranscriptProvider`` - a transcript supplied by the user/operator as
  ``data/transcripts/<video_id>.(json|srt|vtt)`` or uploaded via ``POST /api/videos/{id}/transcript``.
* ``LocalASRProvider`` - speech-to-text with ``faster-whisper`` on an audio file the operator placed
  in ``data/audio/<video_id>.*``. The system never downloads audio from YouTube itself; obtaining
  audio is left to the operator, subject to YouTube's Terms of Service and local law.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.core.errors import TranscriptUnavailableError
from app.services.transcript.base import SegmentData, TranscriptProvider, TranscriptResult, normalise_segments

# --------------------------------------------------------------------------------------------
# Subtitle parsing helpers (shared by the external provider and the upload endpoint)
# --------------------------------------------------------------------------------------------

_TS_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")


def _ts_to_seconds(value: str) -> float:
    match = _TS_RE.search(value)
    if not match:
        raise ValueError(f"bad timestamp: {value!r}")
    h, m, s, ms = match.groups()
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def parse_srt_or_vtt(text: str) -> list[SegmentData]:
    segments: list[SegmentData] = []
    blocks = re.split(r"\r?\n\s*\r?\n", text.replace("﻿", ""))
    for block in blocks:
        lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip()]
        if not lines:
            continue
        idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if idx is None:
            continue
        left, right = lines[idx].split("-->", 1)
        try:
            start, end = _ts_to_seconds(left), _ts_to_seconds(right)
        except ValueError:
            continue
        body = " ".join(lines[idx + 1:])
        if body:
            segments.append(SegmentData(start, end, body))
    return segments


def parse_transcript_json(data: Any) -> tuple[list[SegmentData], str | None]:
    language = None
    items = data
    if isinstance(data, dict):
        language = data.get("language")
        items = data.get("segments") or data.get("transcript") or []
    if not isinstance(items, list):
        raise ValueError("expected a list of segments")
    segments: list[SegmentData] = []
    for item in items:
        if not isinstance(item, dict) or "text" not in item or "start" not in item:
            raise ValueError("each segment needs 'start' and 'text'")
        start = float(item["start"])
        if "end" in item:
            end = float(item["end"])
        else:
            end = start + float(item.get("duration", 0.0))
        segments.append(SegmentData(start, end, str(item["text"])))
    return segments, language


def parse_uploaded_transcript(content: str | list | dict, fmt: str | None = None) -> tuple[list[SegmentData], str | None]:
    if isinstance(content, (list, dict)):
        return parse_transcript_json(content)
    stripped = content.lstrip()
    if fmt == "json" or stripped.startswith(("[", "{")):
        return parse_transcript_json(json.loads(content))
    return parse_srt_or_vtt(content), None


# --------------------------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------------------------


class YouTubeCaptionProvider(TranscriptProvider):
    name = "youtube_captions"

    def __init__(self, preferred_languages: list[str] | None = None, api: Any = None) -> None:
        self.preferred = preferred_languages or ["en", "hi"]
        self._api = api

    def _client(self) -> Any:
        if self._api is None:
            from youtube_transcript_api import YouTubeTranscriptApi
            self._api = YouTubeTranscriptApi()
        return self._api

    def _choose(self, transcripts: list[Any]) -> Any:
        """Manual tracks in a preferred language, then generated ones, then anything."""
        def lang_rank(t: Any) -> int:
            code = (t.language_code or "").lower()
            for i, pref in enumerate(self.preferred):
                if code == pref.lower() or code.split("-")[0] == pref.lower().split("-")[0]:
                    return i
            return len(self.preferred)

        return sorted(transcripts, key=lambda t: (bool(t.is_generated), lang_rank(t)))[0]

    def fetch(self, video_id: str) -> TranscriptResult:
        try:
            from youtube_transcript_api import YouTubeTranscriptApiException
        except ImportError as exc:  # pragma: no cover - dependency is in requirements
            raise TranscriptUnavailableError("youtube-transcript-api is not installed") from exc
        try:
            listing = list(self._client().list(video_id))
            if not listing:
                raise TranscriptUnavailableError("no caption tracks")
            chosen = self._choose(listing)
            fetched = chosen.fetch()
            raw = fetched.to_raw_data()
        except TranscriptUnavailableError:
            raise
        except YouTubeTranscriptApiException as exc:
            reason = type(exc).__name__
            hint = {
                "TranscriptsDisabled": "captions are disabled for this video",
                "NoTranscriptFound": "no caption track found",
                "VideoUnavailable": "video unavailable",
                "RequestBlocked": "YouTube blocked the caption request from this network",
                "IpBlocked": "YouTube blocked the caption request from this IP",
                "AgeRestricted": "video is age-restricted",
            }.get(reason, reason)
            raise TranscriptUnavailableError(hint) from exc
        segments = [SegmentData(float(r["start"]), float(r["start"]) + float(r.get("duration", 0.0)), r["text"])
                    for r in raw]
        return TranscriptResult(normalise_segments(segments), self.name, chosen.language_code, bool(chosen.is_generated))


class ExternalTranscriptProvider(TranscriptProvider):
    name = "external"

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)

    def fetch(self, video_id: str) -> TranscriptResult:
        for ext in ("json", "srt", "vtt"):
            path = self.directory / f"{video_id}.{ext}"
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            try:
                if ext == "json":
                    segments, language = parse_transcript_json(json.loads(text))
                else:
                    segments, language = parse_srt_or_vtt(text), None
            except (ValueError, json.JSONDecodeError) as exc:
                raise TranscriptUnavailableError(f"could not parse {path.name}: {exc}") from exc
            return TranscriptResult(normalise_segments(segments), self.name, language, None)
        raise TranscriptUnavailableError("no external transcript file")


class LocalASRProvider(TranscriptProvider):
    name = "local_asr"
    AUDIO_EXTENSIONS = ("wav", "mp3", "m4a", "webm", "ogg", "flac")

    def __init__(self, audio_dir: str | Path, model_size: str = "small", device: str = "auto") -> None:
        self.audio_dir = Path(audio_dir)
        self.model_size = model_size
        self.device = device

    def fetch(self, video_id: str) -> TranscriptResult:
        audio = next((self.audio_dir / f"{video_id}.{ext}" for ext in self.AUDIO_EXTENSIONS
                      if (self.audio_dir / f"{video_id}.{ext}").exists()), None)
        if audio is None:
            raise TranscriptUnavailableError("no local audio file for ASR")
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise TranscriptUnavailableError("faster-whisper is not installed (pip install faster-whisper)") from exc
        attempts = [("cuda", "float16"), ("cpu", "int8")] if self.device in ("auto", "cuda") else [("cpu", "int8")]
        last_error: Exception | None = None
        for device, compute_type in attempts:
            try:
                model = WhisperModel(self.model_size, device=device, compute_type=compute_type)
                result, info = model.transcribe(str(audio), vad_filter=True)
                # segments are produced lazily; consume them inside the try so GPU errors surface here
                segments = [SegmentData(s.start, s.end, s.text) for s in result]
            except (RuntimeError, ValueError) as exc:  # e.g. cuBLAS/cuDNN DLLs missing -> retry on CPU
                last_error = exc
                continue
            return TranscriptResult(normalise_segments(segments), self.name, getattr(info, "language", None), True)
        raise TranscriptUnavailableError(f"local ASR failed: {type(last_error).__name__}")


def build_transcript_chain(provider_names: list[str], preferred_languages: list[str], data_dir: str | Path,
                           asr_model: str = "small"):
    from app.services.transcript.base import TranscriptChain

    data_dir = Path(data_dir)
    registry = {
        "youtube_captions": lambda: YouTubeCaptionProvider(preferred_languages),
        "external": lambda: ExternalTranscriptProvider(data_dir / "transcripts"),
        "local_asr": lambda: LocalASRProvider(data_dir / "audio", asr_model),
    }
    providers = [registry[name]() for name in provider_names if name in registry]
    return TranscriptChain(providers)
