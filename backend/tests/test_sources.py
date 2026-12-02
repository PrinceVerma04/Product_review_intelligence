import pytest

from app.core.errors import TranscriptUnavailableError
from app.services.description import parse_description
from app.services.transcript.base import (SegmentData, TranscriptChain, TranscriptProvider, TranscriptResult,
                                          chunk_segments, clean_caption_text, normalise_segments)
from app.services.transcript.providers import ExternalTranscriptProvider, parse_srt_or_vtt, parse_uploaded_transcript

DESCRIPTION = """Zenvo X5 Pro full review after 2 weeks!
This video is sponsored by Zenvo. #ad
Buy here (affiliate link): https://amzn.to/3abcd
Flipkart: https://www.flipkart.com/zenvo-x5?affid=creator1
Follow me: https://instagram.com/creator

Specs:
Display: 6.7" AMOLED 120Hz
Battery: 5000 mAh, 67W charging
Price: ₹29,999

0:00 Intro
1:20 Design
5:45 Battery
9:10 Verdict
"""


def test_description_parsing():
    d = parse_description(DESCRIPTION)
    assert d.is_sponsored and "ad_hashtag" in d.sponsor_indicators
    assert d.has_affiliate_links
    kinds = {link.domain: link.kind for link in d.links}
    assert kinds["amzn.to"] == "affiliate" and kinds["flipkart.com"] == "affiliate" and kinds["instagram.com"] == "social"
    assert [c.start_seconds for c in d.chapters] == [0, 80, 345, 550]
    assert any("5000 mAh" in s.text for s in d.specs)
    assert any("29,999" in p for p in d.prices)


def test_description_without_disclosures():
    d = parse_description("Honest review, not sponsored by anyone.\nhttps://bit.ly/xyz")
    assert not d.has_affiliate_links
    assert d.links[0].kind == "shortener"


SRT = """1
00:00:01,000 --> 00:00:04,500
Hello and welcome [Music]

2
00:00:04,500 --> 00:00:09,000
The battery lasts around six hours.
"""

VTT = """WEBVTT

00:00:01.000 --> 00:00:03.000
<c>First line</c>

00:01:02.500 --> 00:01:05.000
Second &amp; last
"""


def test_subtitle_parsing():
    srt = normalise_segments(parse_srt_or_vtt(SRT))
    assert srt[0].text == "Hello and welcome" and srt[1].start == 4.5
    vtt = normalise_segments(parse_srt_or_vtt(VTT))
    assert vtt[1].start == 62.5 and vtt[1].text == "Second & last"
    segs, lang = parse_uploaded_transcript({"language": "hi", "segments": [{"start": 0, "duration": 3, "text": "a"}]})
    assert lang == "hi" and segs[0].end == 3


def test_caption_cleanup():
    assert clean_caption_text("[Music] >> so &amp; then  [Applause]") == "so & then"
    assert clean_caption_text("♪ Never gonna give you up ♪") == "Never gonna give you up"


def test_chunking_keeps_timestamps():
    segs = [SegmentData(i * 5.0, i * 5.0 + 5, f"Sentence {i}.") for i in range(20)]
    chunks = chunk_segments(segs, target_seconds=30)
    assert chunks[0].start == 0.0
    assert all(c.end > c.start for c in chunks)
    assert sum(len(c.segment_indices) for c in chunks) == 20
    assert all(chunks[i].start <= chunks[i + 1].start for i in range(len(chunks) - 1))


class _Failing(TranscriptProvider):
    name = "failing"

    def fetch(self, video_id):
        raise TranscriptUnavailableError("captions are disabled for this video")


class _Crashing(TranscriptProvider):
    name = "crashing"

    def fetch(self, video_id):
        raise RuntimeError("boom")


class _Working(TranscriptProvider):
    name = "working"

    def fetch(self, video_id):
        return TranscriptResult([SegmentData(0, 1, "hi")], self.name, "en", False)


def test_transcript_chain_fallback_and_reasons():
    result = TranscriptChain([_Failing(), _Crashing(), _Working()]).fetch("x")
    assert result.provider == "working" and len(result.notes) == 2
    with pytest.raises(TranscriptUnavailableError) as err:
        TranscriptChain([_Failing(), _Crashing()]).fetch("x")
    assert err.value.message == "Transcript unavailable"
    assert len(err.value.details["reasons"]) == 2


def test_external_provider(tmp_path):
    (tmp_path / "abcdefghijk.srt").write_text(SRT, encoding="utf-8")
    result = ExternalTranscriptProvider(tmp_path).fetch("abcdefghijk")
    assert result.provider == "external" and len(result.segments) == 2
    with pytest.raises(TranscriptUnavailableError):
        ExternalTranscriptProvider(tmp_path).fetch("zzzzzzzzzzz")


def test_local_asr_falls_back_to_cpu(tmp_path, monkeypatch):
    """GPU libraries missing (cuBLAS/cuDNN) must not break local ASR: it retries on CPU."""
    import sys
    import types

    from app.services.transcript.providers import LocalASRProvider

    calls = []

    class FakeModel:
        def __init__(self, size, device, compute_type):
            calls.append(device)
            self.device = device

        def transcribe(self, path, vad_filter=True):
            def gen():
                if self.device == "cuda":
                    raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
                yield types.SimpleNamespace(start=0.0, end=2.0, text=" The battery lasts all day.")
            return gen(), types.SimpleNamespace(language="en")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    (tmp_path / "abcdefghijk.wav").write_bytes(b"RIFF")
    result = LocalASRProvider(tmp_path, "tiny").fetch("abcdefghijk")
    assert calls == ["cuda", "cpu"]
    assert result.provider == "local_asr" and result.segments[0].text == "The battery lasts all day."
    with pytest.raises(TranscriptUnavailableError):
        LocalASRProvider(tmp_path, "tiny").fetch("zzzzzzzzzzz")  # no audio file
