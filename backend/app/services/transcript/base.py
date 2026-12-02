"""Transcript provider interface.

The YouTube Data API's ``captions.download`` only works for videos the authenticated user owns,
so transcripts for arbitrary public videos come from separate mechanisms. Each mechanism is a
``TranscriptProvider``; ``TranscriptChain`` tries them in the configured order and reports
"Transcript unavailable" (with reasons) instead of failing the analysis.
"""

from __future__ import annotations

import html
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.core.errors import TranscriptUnavailableError
from app.core.logging import get_logger

log = get_logger("transcript")

_NOISE_RE = re.compile(r"\[(?:music|applause|laughter|laughs|inaudible|silence|sound|cheering|♪+)[^\]]*\]", re.I)
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class SegmentData:
    start: float
    end: float
    text: str


@dataclass
class TranscriptResult:
    segments: list[SegmentData]
    provider: str
    language: str | None = None
    is_generated: bool | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class TranscriptChunk:
    index: int
    start: float
    end: float
    text: str
    segment_indices: list[int]


def clean_caption_text(text: str) -> str:
    text = html.unescape(text or "")
    text = _TAG_RE.sub(" ", text)
    text = _NOISE_RE.sub(" ", text)
    text = text.replace(">>", " ").replace("​", "")
    text = re.sub(r"[♪♫♬]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalise_segments(raw: list[SegmentData]) -> list[SegmentData]:
    """Clean caption text, drop empty lines, enforce monotonically increasing timestamps."""
    out: list[SegmentData] = []
    for seg in sorted(raw, key=lambda s: s.start):
        text = clean_caption_text(seg.text)
        if not text:
            continue
        start = max(0.0, float(seg.start))
        end = max(start, float(seg.end))
        if out and start < out[-1].start:
            start = out[-1].start
        out.append(SegmentData(start, end, text))
    return out


def chunk_segments(segments: list[SegmentData], target_seconds: float = 30.0,
                   max_chars: int = 900) -> list[TranscriptChunk]:
    """Merge caption lines into ~``target_seconds`` evidence chunks, preferring sentence ends."""
    chunks: list[TranscriptChunk] = []
    buf: list[int] = []

    def flush() -> None:
        if not buf:
            return
        first, last = segments[buf[0]], segments[buf[-1]]
        text = " ".join(segments[i].text for i in buf)
        chunks.append(TranscriptChunk(len(chunks), first.start, max(last.end, last.start), text, list(buf)))
        buf.clear()

    for i, seg in enumerate(segments):
        buf.append(i)
        span = seg.end - segments[buf[0]].start
        chars = sum(len(segments[j].text) for j in buf)
        sentence_end = seg.text.rstrip().endswith((".", "!", "?", "।"))
        if span >= target_seconds or chars >= max_chars or (sentence_end and span >= 0.6 * target_seconds):
            flush()
    flush()
    return chunks


class TranscriptProvider(ABC):
    name: str = "base"

    @abstractmethod
    def fetch(self, video_id: str) -> TranscriptResult:
        """Return a transcript or raise ``TranscriptUnavailableError`` with a short reason."""


class TranscriptChain(TranscriptProvider):
    name = "chain"

    def __init__(self, providers: list[TranscriptProvider]) -> None:
        self.providers = providers

    def fetch(self, video_id: str) -> TranscriptResult:
        reasons: list[str] = []
        for provider in self.providers:
            try:
                result = provider.fetch(video_id)
            except TranscriptUnavailableError as exc:
                reasons.append(f"{provider.name}: {exc.message}")
                continue
            except Exception as exc:  # a broken provider must not break the analysis
                log.warning("transcript provider crashed", extra={"fields": {"provider": provider.name,
                                                                              "error": type(exc).__name__}})
                reasons.append(f"{provider.name}: unexpected error ({type(exc).__name__})")
                continue
            if result.segments:
                result.notes.extend(reasons)
                return result
            reasons.append(f"{provider.name}: empty transcript")
        raise TranscriptUnavailableError("Transcript unavailable", details={"reasons": reasons})
