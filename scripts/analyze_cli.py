"""Analyse one video from the command line and print the Markdown report.

    python scripts/analyze_cli.py demoVideo01
    python scripts/analyze_cli.py "https://www.youtube.com/watch?v=VIDEO_ID" --language hinglish
    python scripts/analyze_cli.py VIDEO_ID --product "Apple MacBook Air M4" --refresh --json report.json

Uses the same settings as the API (.env / environment) and the same database.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402
from app.db.session import configure_engine, run_migrations, session_factory  # noqa: E402
from app.models import Job, Summary  # noqa: E402
from app.pipelines.analysis import AnalysisRunner  # noqa: E402
from app.services.youtube.url import parse_youtube_url  # noqa: E402
from app.workers.queue import enqueue  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", help="YouTube URL, video id, or a sample id (demoVideo01..06)")
    parser.add_argument("--language", default="auto", choices=["auto", "en", "hi", "hinglish"])
    parser.add_argument("--product", default=None, help="confirm/override the product name")
    parser.add_argument("--refresh", action="store_true", help="ignore cached raw data")
    parser.add_argument("--json", default=None, help="also write the report JSON to this path")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level, json_output=False, secrets=settings.secret_values())
    configure_engine(settings.database_url)
    run_migrations(settings.database_url)
    try:
        video_id = parse_youtube_url(args.url).video_id
    except AppError as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return 2
    factory = session_factory()
    session = factory()
    job = enqueue(session, video_id, "analyze", {"language": args.language, "refresh": args.refresh,
                                                  "product_hint": args.product})
    session.close()
    AnalysisRunner(settings, factory).run_job(job.id)
    session = factory()
    job = session.get(Job, job.id)
    if job.status != "completed":
        print(f"analysis failed: [{job.error_code}] {job.error_message}", file=sys.stderr)
        return 1
    summary = session.query(Summary).filter(Summary.analysis_id == job.analysis_id).order_by(
        Summary.created_at.desc()).first()
    print(summary.markdown)
    if args.json:
        Path(args.json).write_text(json.dumps(summary.report, ensure_ascii=False, indent=1, default=str),
                                   encoding="utf-8")
        print(f"\nreport JSON written to {args.json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
