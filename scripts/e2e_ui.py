"""Browser end-to-end check of the real UI (Playwright driving the installed Edge/Chrome).

Starts the API (serving the built frontend from frontend/dist) on a temporary database with offline
settings, then clicks through: sample video -> progress -> report -> evidence drawer -> Hindi report ->
chat -> 360 px layout. Screenshots go to evaluation/results/e2e/.

    pip install playwright           # no browser download needed when Edge or Chrome is installed
    cd frontend && npm run build && cd ..
    python scripts/e2e_ui.py [--browser msedge|chrome]
"""

from __future__ import annotations

import argparse
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "evaluation" / "results" / "e2e"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_api(port: int) -> subprocess.Popen:
    tmp = Path(tempfile.mkdtemp(prefix="pri_e2e_"))
    env = {**os.environ, "PRI_DISABLE_DOTENV": "1", "EMBEDDING_PROVIDER": "hashing", "LLM_PROVIDER": "none",
           "WORKER_MODE": "embedded", "DATABASE_URL": f"sqlite:///{(tmp / 'e2e.db').as_posix()}",
           "DATA_DIR": str(tmp), "LOG_LEVEL": "WARNING", "SERVE_FRONTEND": "true", "YOUTUBE_API_KEY": ""}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                            cwd=ROOT / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1).status_code == 200:
                return proc
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    proc.kill()
    raise SystemExit("API did not start")


def main() -> int:
    from playwright.sync_api import expect, sync_playwright

    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", default="msedge", help="installed browser channel: msedge or chrome")
    args = parser.parse_args()
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        raise SystemExit("Build the frontend first: cd frontend && npm run build")
    SHOTS.mkdir(parents=True, exist_ok=True)
    port = free_port()
    api = start_api(port)
    base = f"http://127.0.0.1:{port}"
    checks: list[tuple[str, bool]] = []
    errors: list[str] = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=args.browser, headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            # GET summary?language=X answers 404 until that language is generated; the UI then POSTs it.
            # The browser logs that expected 404 as a failed resource, so it is not counted as an error.
            page.on("console", lambda m: errors.append(m.text)
                    if m.type == "error" and "status of 404" not in m.text else None)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + "/")
            expect(page.get_by_role("heading", name="YouTube Product Review Intelligence")).to_be_visible()

            # 1. analyse a sample video through the real queue + pipeline
            page.get_by_role("button", name="Zenvo X5 Pro Review").first.click()
            expect(page.get_by_role("heading", name="Quick summary")).to_be_visible(timeout=120_000)
            checks.append(("report rendered after analysis", True))
            checks.append(("URL keeps video id", "v=demoVideo01" in page.url))
            page.screenshot(path=str(SHOTS / "1_report_desktop.png"), full_page=True)

            # 2. evidence drawer from a claim
            claim = page.get_by_role("button", name="Battery:").first
            claim.click()
            dialog = page.get_by_role("dialog")
            expect(dialog).to_be_visible()
            checks.append(("evidence drawer lists comments", dialog.get_by_text("likes").count() > 0))
            checks.append(("comment links point to YouTube",
                           all((a.get_attribute("href") or "").startswith("https://www.youtube.com/")
                               for a in dialog.get_by_role("link").all())))
            page.screenshot(path=str(SHOTS / "2_evidence_drawer.png"))
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            checks.append(("Esc closes drawer", True))

            # 3. switch the report to Hindi (generates a new summary through the API)
            page.get_by_role("button", name="Hindi", exact=True).first.click()
            page.wait_for_url(re.compile(r"lang=hi"), timeout=180_000)  # switch finished (summary generated)
            expect(page.get_by_text("सबूत-आधारित सारांश").first).to_be_visible(timeout=60_000)
            checks.append(("Hindi report generated and shown", True))

            # 4. chat: the answer carries its evidence
            page.get_by_role("button", name="How is the battery?").first.click()
            log = page.get_by_role("log")
            evidence_button = log.get_by_role("button", name=re.compile(r"View evidence"))
            expect(evidence_button.first).to_be_visible(timeout=90_000)
            evidence_button.first.click()
            expect(page.get_by_role("dialog")).to_be_visible()
            checks.append(("chat answered with evidence (drawer opens)", True))
            page.keyboard.press("Escape")
            page.screenshot(path=str(SHOTS / "3_chat.png"), full_page=True)

            # 5. phone width: no horizontal scrolling
            mobile = browser.new_page(viewport={"width": 360, "height": 800})
            mobile.goto(base + "/?v=demoVideo01&lang=en")
            expect(mobile.get_by_role("heading", name="Quick summary")).to_be_visible(timeout=60_000)
            overflow = mobile.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
            checks.append((f"no horizontal scroll at 360 px (overflow {overflow}px)", overflow <= 0))
            mobile.screenshot(path=str(SHOTS / "4_mobile_360.png"), full_page=True)
            browser.close()
    finally:
        api.terminate()
    checks.append((f"no console errors ({len(errors)})", not errors))
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}")
    for e in errors[:5]:
        print("  console:", e[:200])
    print(f"screenshots: {SHOTS}")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
