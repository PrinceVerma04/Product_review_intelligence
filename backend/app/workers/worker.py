"""Standalone worker process: ``python -m app.workers.worker`` (used by docker-compose)."""

from __future__ import annotations

import signal

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import run_migrations, session_factory
from app.workers.queue import Worker


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json, settings.secret_values())
    if settings.auto_migrate:
        run_migrations()
    worker = Worker(settings, session_factory())
    log = get_logger("worker")

    def _shutdown(*_args) -> None:
        log.info("worker stopping")
        worker.stop()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    log.info("worker started", extra={"fields": {"mode": settings.app_mode, "db": settings.database_url.split(":")[0]}})
    worker.loop()


if __name__ == "__main__":
    main()
