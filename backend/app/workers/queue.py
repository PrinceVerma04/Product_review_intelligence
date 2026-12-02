"""Database-backed job queue.

Why not Celery/RQ: jobs are few (one per analysis), long-running and must survive restarts and be
visible to the API for progress polling. A ``jobs`` table gives all of that with no extra
infrastructure and works on SQLite (dev) and PostgreSQL (docker/prod). Workers claim jobs with
an atomic conditional UPDATE, so several workers can run safely. Redis is still used, when
configured, for shared rate limiting.
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger, log_event
from app.models import Job

log = get_logger("worker")


def enqueue(session: Session, video_id: str, job_type: str, params: dict) -> Job:
    job = Job(id=str(uuid.uuid4()), video_id=video_id, job_type=job_type, status="queued", stage="queued",
              stage_index=0, progress=0.0, params=params)
    session.add(job)
    session.commit()
    log_event("job_enqueued", job_id=job.id, video_id=video_id, job_type=job_type)
    return job


def claim_next(session_factory) -> str | None:
    session: Session = session_factory()
    try:
        candidates = session.scalars(select(Job.id).where(Job.status == "queued").order_by(Job.created_at).limit(5))
        for job_id in list(candidates):
            now = datetime.now(timezone.utc)
            result = session.execute(update(Job).where(Job.id == job_id, Job.status == "queued").values(
                status="running", started_at=now, heartbeat_at=now, attempts=Job.attempts + 1))
            session.commit()
            if result.rowcount == 1:
                return job_id
        return None
    finally:
        session.close()


def recover_stale(session_factory, stale_minutes: float) -> int:
    """Jobs whose worker died (no heartbeat) are failed with a retryable message."""
    session: Session = session_factory()
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=stale_minutes)
        stale = list(session.scalars(select(Job).where(Job.status == "running")))
        n = 0
        for job in stale:
            hb = job.heartbeat_at or job.started_at
            if hb is not None and hb.tzinfo is None:
                hb = hb.replace(tzinfo=timezone.utc)
            if hb is not None and hb < cutoff:
                if job.attempts < 2:
                    job.status = "queued"
                else:
                    job.status = "failed"
                    job.error_code = "worker_lost"
                    job.error_message = "The analysis worker stopped unexpectedly. Please try again."
                    job.finished_at = datetime.now(timezone.utc)
                n += 1
        session.commit()
        return n
    finally:
        session.close()


class Worker:
    def __init__(self, settings: Settings, session_factory, runner=None) -> None:
        from app.pipelines.analysis import AnalysisRunner

        self.settings = settings
        self.session_factory = session_factory
        self.runner = runner or AnalysisRunner(settings, session_factory)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def run_once(self) -> bool:
        job_id = claim_next(self.session_factory)
        if job_id is None:
            return False
        log_event("job_started", job_id=job_id)
        self.runner.run_job(job_id)
        return True

    def loop(self) -> None:
        last_recovery = 0.0
        import time

        while not self._stop.is_set():
            try:
                if time.monotonic() - last_recovery > 60:
                    recover_stale(self.session_factory, self.settings.job_stale_minutes)
                    last_recovery = time.monotonic()
                worked = self.run_once()
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                log.error("worker loop error", extra={"fields": {"error": type(exc).__name__}})
                worked = False
            if not worked:
                self._stop.wait(self.settings.worker_poll_seconds)

    def start_background(self) -> None:
        self._thread = threading.Thread(target=self.loop, name="pri-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
