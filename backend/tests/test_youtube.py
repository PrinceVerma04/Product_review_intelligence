import json

import httpx
import pytest

from app.core.config import YouTubeCfg
from app.core.errors import ConfigurationError, InvalidURLError, QuotaExceededError, VideoNotFoundError
from app.services.youtube.client import YouTubeClient, parse_iso_duration
from app.services.youtube.url import comment_url, format_timestamp, parse_youtube_url, watch_url

VID = "dQw4w9WgXcQ"


# ------------------------------------------------------------------ URL parsing
@pytest.mark.parametrize("url,start", [
    (f"https://www.youtube.com/watch?v={VID}", None),
    (f"https://youtube.com/watch?v={VID}&list=PL123&t=95", 95),
    (f"youtube.com/watch?v={VID}", None),
    (f"https://m.youtube.com/watch?v={VID}", None),
    (f"https://youtu.be/{VID}?t=1m30s", 90),
    (f"https://www.youtube.com/embed/{VID}", None),
    (f"https://www.youtube-nocookie.com/embed/{VID}?start=12", 12),
    (f"https://youtube.com/v/{VID}", None),
    (f"https://www.youtube.com/shorts/{VID}", None),
    (f"https://www.youtube.com/live/{VID}?feature=share", None),
    (f"https://music.youtube.com/watch?v={VID}", None),
    (VID, None),
    (f"  https://www.youtube.com/watch?v={VID}  ", None),
])
def test_parse_valid_urls(url, start):
    ref = parse_youtube_url(url)
    assert ref.video_id == VID
    assert ref.start_seconds == start


@pytest.mark.parametrize("url", [
    "", "   ", "https://vimeo.com/123456", "https://evil.com/watch?v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=short", "https://www.youtube.com/channel/UC123",
    "javascript:alert(1)", "ftp://youtube.com/watch?v=dQw4w9WgXcQ", "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ extra",
])
def test_parse_invalid_urls(url):
    with pytest.raises(InvalidURLError):
        parse_youtube_url(url)


def test_url_too_long():
    with pytest.raises(InvalidURLError):
        parse_youtube_url(f"https://www.youtube.com/watch?v={VID}&x=" + "a" * 3000)


def test_links_and_timestamps():
    assert watch_url(VID, 762.4) == f"https://www.youtube.com/watch?v={VID}&t=762s"
    assert comment_url(VID, "Ugx1") == f"https://www.youtube.com/watch?v={VID}&lc=Ugx1"
    assert format_timestamp(762) == "12:42"
    assert format_timestamp(3725) == "1:02:05"
    assert parse_iso_duration("PT1H2M3S") == 3723
    assert parse_iso_duration("PT45S") == 45


# ------------------------------------------------------------------ API client (mocked transport)
def _thread(i: int, replies: int = 0, inline: int = 0):
    return {
        "id": f"t{i}",
        "snippet": {"totalReplyCount": replies, "topLevelComment": {"id": f"t{i}", "snippet": {
            "textDisplay": f"comment {i}", "likeCount": i, "publishedAt": "2026-01-01T00:00:00Z",
            "authorChannelId": {"value": f"UC{i}"}}}},
        "replies": {"comments": [{"id": f"t{i}.r{j}", "snippet": {"textDisplay": f"reply {j}", "likeCount": 0,
                                                                   "publishedAt": "2026-01-02T00:00:00Z",
                                                                   "parentId": f"t{i}"}} for j in range(inline)]},
    }


def make_client(handler, **cfg):
    return YouTubeClient("SECRET-KEY-123456", YouTubeCfg(requests_per_second=0, **cfg),
                         transport=httpx.MockTransport(handler), sleep=lambda s: None)


def test_requires_api_key():
    with pytest.raises(ConfigurationError):
        YouTubeClient(None)


def test_video_metadata_parsing():
    def handler(request):
        assert request.url.params["key"] == "SECRET-KEY-123456"
        return httpx.Response(200, json={"items": [{"snippet": {
            "title": "Zenvo X5 Pro Review", "description": "desc", "channelTitle": "Chan", "publishedAt":
                "2026-05-01T10:00:00Z", "tags": ["phone"], "thumbnails": {"high": {"url": "https://i.ytimg.com/x.jpg"}}},
            "statistics": {"viewCount": "1000", "likeCount": "50", "commentCount": "12"},
            "contentDetails": {"duration": "PT12M30S"}, "status": {"privacyStatus": "public"},
            "paidProductPlacementDetails": {"hasPaidProductPlacement": True}}]})

    meta = make_client(handler).get_video(VID)
    assert meta.title == "Zenvo X5 Pro Review"
    assert meta.duration_seconds == 750 and meta.view_count == 1000 and meta.comment_count == 12
    assert meta.has_paid_product_placement is True


def test_video_not_found():
    client = make_client(lambda r: httpx.Response(200, json={"items": []}))
    with pytest.raises(VideoNotFoundError):
        client.get_video(VID)


def test_comment_pagination_and_replies():
    calls = {"threads": 0, "replies": 0}

    def handler(request):
        path = request.url.path
        if path.endswith("commentThreads"):
            calls["threads"] += 1
            if "pageToken" not in request.url.params:
                return httpx.Response(200, json={"items": [_thread(1, replies=7, inline=5), _thread(2)],
                                                 "nextPageToken": "P2"})
            return httpx.Response(200, json={"items": [_thread(3)]})
        if path.endswith("comments"):
            calls["replies"] += 1
            return httpx.Response(200, json={"items": [
                {"id": f"t1.r{j}", "snippet": {"textDisplay": f"reply {j}", "likeCount": 1, "parentId": "t1"}}
                for j in range(7)]})
        raise AssertionError(path)

    client = make_client(handler)
    result = client.fetch_comments(VID, max_comments=100, max_replies_per_thread=10)
    ids = [c.comment_id for c in result.comments]
    assert calls["threads"] == 2 and result.pages == 2
    assert "t3" in ids and len([i for i in ids if i.startswith("t1.r")]) == 7  # 5 inline + 2 fetched, no dupes
    assert len(ids) == len(set(ids))
    assert client.quota_units_used == 3
    top = next(c for c in result.comments if c.comment_id == "t1")
    assert top.reply_count == 7 and not top.is_reply
    assert all(c.is_reply for c in result.comments if c.comment_id.startswith("t1.r"))


def test_max_comments_cap():
    def handler(request):
        return httpx.Response(200, json={"items": [_thread(i) for i in range(100)], "nextPageToken": "more"})

    result = make_client(handler).fetch_comments(VID, max_comments=150)
    assert len(result.comments) == 150


def test_comments_disabled_is_not_fatal():
    def handler(request):
        return httpx.Response(403, json={"error": {"code": 403, "message": "disabled",
                                                   "errors": [{"reason": "commentsDisabled"}]}})

    result = make_client(handler).fetch_comments(VID, 100)
    assert result.status == "disabled" and result.comments == []


def test_quota_exceeded_raises_and_hides_key():
    def handler(request):
        return httpx.Response(403, json={"error": {"code": 403, "message": "quota",
                                                   "errors": [{"reason": "quotaExceeded"}]}})

    with pytest.raises(QuotaExceededError) as err:
        make_client(handler).get_video(VID)
    assert "SECRET-KEY" not in json.dumps(err.value.to_dict())


def test_retries_transient_errors():
    attempts = {"n": 0}

    def handler(request):
        attempts["n"] += 1
        if attempts["n"] < 3:
            return httpx.Response(503, json={"error": {"code": 503, "errors": [{"reason": "backendError"}]}})
        return httpx.Response(200, json={"items": [{"snippet": {"title": "ok"}, "statistics": {},
                                                    "contentDetails": {}, "status": {}}]})

    assert make_client(handler).get_video(VID).title == "ok"
    assert attempts["n"] == 3


def test_partial_results_when_quota_runs_out_mid_fetch():
    def handler(request):
        if "pageToken" not in request.url.params:
            return httpx.Response(200, json={"items": [_thread(1)], "nextPageToken": "P2"})
        return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})

    result = make_client(handler).fetch_comments(VID, 500)
    assert result.status == "partial" and len(result.comments) == 1
