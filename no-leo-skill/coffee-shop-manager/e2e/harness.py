"""Starts the real server on a throwaway database and opens separate browsers against it."""
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
# Set E2E_EVIDENCE to rerun a check without replacing the saved screenshots.
EVIDENCE = Path(os.environ.get("E2E_EVIDENCE", ROOT / "evidence"))
EVIDENCE.mkdir(parents=True, exist_ok=True)
PORT = int(os.environ.get("E2E_PORT", "8123"))
BASE = f"http://127.0.0.1:{PORT}"
PHONE = {"width": 390, "height": 844}
DESK = {"width": 1280, "height": 860}


class Server:
    def __init__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = Path(self.dir.name) / "shop.db"
        self.process = None

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "warning"],
            cwd=ROOT / "backend", env={**os.environ, "COFFEE_DB": str(self.db)})
        for _ in range(100):
            if self.process.poll() is not None:
                raise SystemExit(f"The server did not start. Is port {PORT} in use?")
            try:
                urllib.request.urlopen(f"{BASE}/api/menu", timeout=1)
                return
            except OSError:
                time.sleep(0.1)
        raise SystemExit("The server did not answer within 10 seconds.")

    def kill(self):
        """SIGKILL: no chance to flush or tidy up, as in a crash."""
        self.process.send_signal(signal.SIGKILL)
        self.process.wait()


class Checks:
    def __init__(self):
        self.count = 0
        self.problems = []

    def __call__(self, name, passed):
        print(("PASS  " if passed else "FAIL  ") + name, flush=True)
        self.count += 1
        if not passed:
            self.problems.append(name)


@contextmanager
def shop():
    """Yields (server, open_page, check). open_page() is a new browser profile with its own cookies."""
    server, check, console = Server(), Checks(), []
    server.start()
    try:
        with sync_playwright() as p:
            # Uses installed Chrome; set E2E_CHANNEL= to use Playwright's own Chromium.
            browser = p.chromium.launch(channel=os.environ.get("E2E_CHANNEL", "chrome") or None)

            def open_page(viewport=DESK):
                page = browser.new_context(viewport=viewport, reduced_motion="reduce").new_page()
                page.set_default_timeout(8000)
                page.on("pageerror", lambda e: console.append(str(e)))
                # Chrome logs every 4xx and lost connection; the checks provoke those on purpose.
                page.on("console", lambda m: console.append(m.text)
                        if m.type == "error" and "Failed to load resource" not in m.text else None)
                return page

            yield server, open_page, check
            check("no script errors in any browser", not console)
            for line in console:
                print("      ", line)
            browser.close()
    finally:
        server.kill()
        server.dir.cleanup()
    print(f"\n{check.count - len(check.problems)}/{check.count} passed")
    if check.problems:
        raise SystemExit(1)


def overflow(page):
    return page.evaluate("document.documentElement.scrollWidth > innerWidth")


def sign_in(page, role):
    page.goto(f"{BASE}/login")
    page.get_by_label("Email").fill(f"{role}@example.com")
    page.get_by_label("Password").fill("coffee-demo")
    page.locator("form").get_by_role("button", name="Sign in").click()


def register(page, name):
    page.get_by_label("Name").fill(name)
    page.get_by_label("Email").fill(f"{name.lower()}@example.com")
    page.get_by_label("Password").fill("long-enough")
    page.get_by_role("button", name="Create account").click()
