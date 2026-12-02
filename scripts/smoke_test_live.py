"""Live end-to-end smoke test against the real YouTube API.

Requires YOUTUBE_API_KEY and YOUTUBE_TEST_URL in .env (or the environment). Uses a small comment
limit to keep quota use low (about 1 unit per 100 comments + 1 for metadata). Nothing in the test
suite depends on a specific video.

    python scripts/smoke_test_live.py
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("MAX_COMMENTS", "200")

from app.core.config import get_settings  # noqa: E402
from app.db.session import configure_engine, run_migrations, session_factory  # noqa: E402
from app.models import Job, Summary  # noqa: E402
from app.pipelines.analysis import AnalysisRunner  # noqa: E402
from app.services.youtube.url import parse_youtube_url  # noqa: E402
from app.workers.queue import enqueue  # noqa: E402


def main() -> int:
    settings = get_settings()
    if not settings.youtube_api_key or not settings.youtube_api_key.get_secret_value():
        print("SKIP: YOUTUBE_API_KEY is not set")
        return 0
    if not settings.youtube_test_url:
        print("SKIP: YOUTUBE_TEST_URL is not set")
        return 0
    video_id = parse_youtube_url(settings.youtube_test_url).video_id
    configure_engine(settings.database_url)
    run_migrations(settings.database_url)
    factory = session_factory()
    session = factory()
    job = enqueue(session, video_id, "analyze", {"language": "auto", "refresh": True})
    session.close()
    started = time.time()
    AnalysisRunner(settings, factory).run_job(job.id)
    session = factory()
    job = session.get(Job, job.id)
    print(f"status={job.status} in {time.time() - started:.1f}s")
    if job.status != "completed":
        print(f"FAIL [{job.error_code}] {job.error_message}")
        return 1
    summary = session.query(Summary).filter(Summary.analysis_id == job.analysis_id).first()
    report = summary.report
    stats = report["statistics"]
    checks = {
        "metadata": bool(report["video"]["title"]),
        "comments_fetched": stats["comments_fetched"] > 0,
        "transcript_or_reported_unavailable": stats["transcript_available"] or any(
            lim["code"] == "transcript_unavailable" for lim in report["limitations"]),
        "product_detected": bool(report["products"]),
        "citations_resolve": all(k in report["evidence"] for sec in ("quick_summary", "key_positives",
                                                                    "key_negatives") for c in report[sec]
                                 for k in c["evidence_ids"]),
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'} {name}")
    print(f"product: {[p['name'] for p in report['products']]} | comments: {stats['comments_fetched']} | "
          f"relevant: {stats['relevant_comments']} | languages: {stats['languages']} | "
          f"transcript: {stats['transcript_available']} ({stats.get('transcript_provider')})")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
