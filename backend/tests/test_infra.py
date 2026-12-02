"""Queue, migrations, vector stores, logging redaction, caching, pipeline core."""

import io
import json
import logging

import httpx
import numpy as np
import pytest
from sqlalchemy import create_engine, inspect

from app.core.logging import JsonFormatter, RedactingFilter, log_event, redact, set_secret_values
from app.models import Job
from app.pipelines.core import run_core_analysis
from app.retrieval.vector_store import MemoryVectorStore, QdrantVectorStore
from app.workers.queue import claim_next, enqueue, recover_stale
from tests.conftest import core_inputs


def test_migrations_create_full_schema(tmp_path):
    from app.db.base import Base
    import app.models  # noqa: F401
    from app.db.session import run_migrations

    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    run_migrations(url)
    tables = set(inspect(create_engine(url)).get_table_names())
    assert set(Base.metadata.tables) <= tables
    assert "alembic_version" in tables


def test_queue_claim_is_exclusive(session, db):
    job = enqueue(session, "demoVideo01", "analyze", {})
    assert claim_next(db) == job.id
    assert claim_next(db) is None  # already running


def test_stale_jobs_are_recovered(session, db):
    from datetime import datetime, timedelta, timezone

    job = enqueue(session, "demoVideo01", "analyze", {})
    claim_next(db)
    s = db()
    row = s.get(Job, job.id)
    row.heartbeat_at = datetime.now(timezone.utc) - timedelta(hours=2)
    row.attempts = 2
    s.commit()
    assert recover_stale(db, 30) == 1
    s.expire_all()
    assert s.get(Job, job.id).status == "failed"
    s.close()


def test_log_redaction():
    set_secret_values(["my-super-secret-value"])
    assert "my-super-secret-value" not in redact("token my-super-secret-value here")
    assert "AIzaSy" not in redact("GET https://googleapis.com/youtube/v3/videos?id=x&key=AIzaSyABCDEFGHIJKLMNOPQRSTUVWXYZ")
    assert redact("auth: sk-ant-api03-abcdefghijklmnop") == "auth: ***"
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger("pri.events")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    log_event("comment_relevance", video_id="abc", comments_processed=5000, relevant_comments=721, duration_ms=8230,
              url="https://x?key=my-super-secret-value")
    logger.removeHandler(handler)
    record = json.loads(stream.getvalue().strip().splitlines()[-1])
    assert record["stage"] == "comment_relevance" and record["relevant_comments"] == 721
    assert "my-super-secret-value" not in stream.getvalue()


def test_memory_vector_store(session):
    from app.models import Analysis, Evidence, Video

    session.add(Video(id="vecVideo001", title="t"))
    session.flush()
    session.add(Analysis(id="a1", video_id="vecVideo001", config_hash="x"))
    vecs = np.eye(3, dtype=np.float32)
    for i, k in enumerate(["T1", "C1", "C2"]):
        session.add(Evidence(analysis_id="a1", key=k, source="comment", text=k, embedding=vecs[i].tobytes()))
    session.commit()
    MemoryVectorStore.invalidate("a1")
    hits = MemoryVectorStore(session).search("a1", np.array([0, 1, 0], dtype=np.float32), 2)
    assert hits[0].key == "C1" and hits[0].score == pytest.approx(1.0)


def test_qdrant_store_request_shapes(session, settings):
    from app.models import Analysis, Evidence, Video

    session.add(Video(id="vecVideo002", title="t"))
    session.flush()
    session.add(Analysis(id="a2", video_id="vecVideo002", config_hash="x"))
    session.add(Evidence(analysis_id="a2", key="C1", source="comment", text="x", aspects=[
        {"aspect": "battery", "sentiment": "positive"}], embedding=np.ones(4, dtype=np.float32).tobytes()))
    session.commit()
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(404)
        if request.url.path.endswith("/points/search"):
            body = json.loads(request.content)
            assert body["filter"]["must"][0] == {"key": "analysis_id", "match": {"value": "a2"}}
            return httpx.Response(200, json={"result": [{"score": 0.9, "payload": {"key": "C1"}}]})
        if request.url.path.endswith("/points"):
            body = json.loads(request.content)
            assert body["points"][0]["payload"]["sentiments"] == ["battery:positive"]
        return httpx.Response(200, json={"result": True})

    store = QdrantVectorStore(settings, transport=httpx.MockTransport(handler))
    assert store.index_analysis(session, "a2") == 1
    assert store.search("a2", np.ones(4, dtype=np.float32), 5)[0].key == "C1"
    assert ("PUT", "/collections/pri_evidence_4") in seen


def test_core_comparison_video(seed, settings, embedder):
    video = next(v for v in seed["videos"] if v["video_key"].startswith("v6"))
    vid, segs, comments = core_inputs(video)
    result = run_core_analysis(vid, segs, comments, settings.pipeline, embedder)
    assert [p.key for p in result.products.products] == ["A", "B"]
    assert result.products.is_comparison
    keys = {(a.product_key, a.aspect) for a in result.aggregates}
    assert any(k[0] == "A" for k in keys) and any(k[0] == "B" for k in keys)
    # comments that name neither product are not silently assigned to one of them
    assert result.stats["unassigned_comments"] >= 1


def test_ablation_switches(seed, settings, embedder):
    video = seed["videos"][0]
    vid, segs, comments = core_inputs(video)
    cfg = settings.pipeline.with_overrides({"ablation": {"use_transcript": False, "use_clustering": False}})
    result = run_core_analysis(vid, segs, comments, cfg, embedder)
    assert not result.chunks and not result.stats["transcript_available"]
    assert all(len(c.members) == 1 for c in result.clusters)
    comments_only = run_core_analysis(vid, segs, [], settings.pipeline, embedder)
    assert comments_only.stats["comments_fetched"] == 0 and comments_only.chunks


def test_embedding_cache_hits(db, embedder):
    from app.core.metrics import RunMetrics
    from app.ml.embeddings import CachedEmbedder

    metrics = RunMetrics()
    cached = CachedEmbedder(embedder, db, metrics)
    a = cached.embed(["battery is great", "camera is bad"])
    b = cached.embed(["battery is great", "camera is bad", "new text"])
    assert np.allclose(a, b[:2]) and metrics.cache["hits"] == 2 and metrics.cache["misses"] == 3
