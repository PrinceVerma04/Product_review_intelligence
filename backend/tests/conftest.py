"""Shared fixtures. Tests run fully offline: hashing embeddings, no LLM, temporary SQLite."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# Must be set before app settings are first read.
os.environ.update({
    "PRI_DISABLE_DOTENV": "1",
    "APP_MODE": "demo",
    "EMBEDDING_PROVIDER": "hashing",
    "LLM_PROVIDER": "none",
    "SENTIMENT_BACKEND": "lexicon",
    "WORKER_MODE": "external",
    "VECTOR_STORE": "memory",
    "LOG_JSON": "false",
    "LOG_LEVEL": "WARNING",
    "YOUTUBE_API_KEY": "",
    "ADMIN_TOKEN": "",
    "REDIS_URL": "",
})


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    from app.core.config import get_settings, reset_settings_cache

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    reset_settings_cache()
    s = get_settings()
    yield s
    reset_settings_cache()


@pytest.fixture()
def db(settings):
    from app.db.session import configure_engine, create_all, session_factory

    engine = configure_engine(settings.database_url)
    create_all(engine)
    factory = session_factory()
    yield factory
    engine.dispose()


@pytest.fixture()
def session(db):
    s = db()
    yield s
    s.close()


@pytest.fixture()
def embedder():
    from app.ml.embeddings import HashingEmbedder

    return HashingEmbedder()


@pytest.fixture()
def runner(settings, db, embedder):
    from app.pipelines.analysis import AnalysisRunner

    return AnalysisRunner(settings, db, embedder=embedder)


@pytest.fixture()
def client(settings, db, runner):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.workers.queue import Worker

    app = create_app(settings, start_worker=False, migrate=False)
    with TestClient(app) as c:
        c.worker = Worker(settings, db, runner=runner)  # tests drive the worker synchronously
        yield c


def drain(client) -> None:
    while client.worker.run_once():
        pass


@pytest.fixture()
def seed():
    import json

    from app.core.config import PROJECT_ROOT

    path = PROJECT_ROOT / "evaluation" / "datasets" / "seed_eval_set.json"
    return json.loads(path.read_text(encoding="utf-8"))


def core_inputs(video: dict, video_id: str = "testVideo01"):
    from datetime import datetime, timedelta, timezone

    from app.pipelines.core import CommentInput, VideoInput
    from app.services.transcript.base import SegmentData

    now = datetime(2026, 9, 1, tzinfo=timezone.utc)
    vid = VideoInput(video_id, video["title"], video.get("description", ""), [], video.get("channel"))
    segs = [SegmentData(s["start"], s["end"], s["text"]) for s in video.get("transcript_segments", [])]
    comments = [CommentInput(c["comment_id"], c["text"], c.get("like_count", 0), c.get("reply_count", 0),
                             now - timedelta(days=c.get("published_days_ago", 10)), f"a-{c['comment_id']}",
                             c.get("parent_comment_id") is not None, c.get("parent_comment_id"))
                for c in video.get("comments", [])]
    return vid, segs, comments
