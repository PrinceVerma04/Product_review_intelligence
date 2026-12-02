"""Run the API in-process on sample videos and write real example responses to
frontend/src/mocks/ (used for frontend development and documentation).

    python scripts/dump_api_examples.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
tmp = Path(tempfile.mkdtemp())
os.environ.update({"EMBEDDING_PROVIDER": os.getenv("EMBEDDING_PROVIDER", "hashing"), "LLM_PROVIDER": "none",
                   "WORKER_MODE": "external", "DATABASE_URL": f"sqlite:///{(tmp / 'ex.db').as_posix()}",
                   "DATA_DIR": str(tmp), "LOG_LEVEL": "WARNING", "YOUTUBE_API_KEY": ""})

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.workers.queue import Worker  # noqa: E402

OUT = ROOT / "frontend" / "src" / "mocks"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    app = create_app(settings, start_worker=False, migrate=False)
    with TestClient(app) as client:
        worker = Worker(settings, session_factory())
        examples: dict[str, object] = {}
        queued = client.post("/api/analyze", json={"url": "demoVideo01"}).json()
        examples["job_queued"] = queued
        while worker.run_once():
            pass
        examples["job_completed"] = client.get(f"/api/jobs/{queued['job_id']}").json()
        examples["summary_en"] = client.get("/api/videos/demoVideo01/summary").json()
        client.post("/api/videos/demoVideo01/summary", json={"language": "hi"})
        while worker.run_once():
            pass
        examples["summary_hi"] = client.get("/api/videos/demoVideo01/summary?language=hi").json()
        examples["chat"] = client.post("/api/videos/demoVideo01/chat",
                                       json={"question": "Does it heat during gaming?"}).json()
        examples["config"] = client.get("/api/config").json()
        examples["samples"] = client.get("/api/samples").json()
        examples["error"] = client.post("/api/analyze", json={"url": "https://vimeo.com/1"}).json()
        q2 = client.post("/api/analyze", json={"url": "demoVideo06"}).json()
        while worker.run_once():
            pass
        examples["summary_comparison"] = client.get("/api/videos/demoVideo06/summary").json()
        examples["comments_page"] = client.get("/api/videos/demoVideo01/comments?limit=3").json()
        _ = q2
    for name, payload in examples.items():
        (OUT / f"{name}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str),
                                          encoding="utf-8")
    print(f"wrote {len(examples)} examples to {OUT}")


if __name__ == "__main__":
    main()
