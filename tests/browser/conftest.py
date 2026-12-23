"""Browser tests: a real server and a real Chromium. They skip when Chromium is not
installed (run `playwright install chromium`), unless REQUIRE_BROWSER=1, as in CI."""
import os
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AXE = Path(__file__).parent / "vendor" / "axe.min.js"
PASSWORD = "password123"


@pytest.fixture(scope="session")
def base_url(tmp_path_factory):
    db = tmp_path_factory.mktemp("ui") / "ui.db"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db}"}
    env.pop("VERCEL", None)
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "index:app", "--port", str(port)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(f"{url}/healthz", timeout=1)
            break
        except OSError:
            time.sleep(0.2)
    else:
        server.kill()
        raise RuntimeError("The test server did not start")
    yield url
    server.terminate()
    server.wait(10)


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            chromium = p.chromium.launch()
        except Exception as error:  # not installed
            if os.environ.get("REQUIRE_BROWSER"):
                raise
            pytest.skip(f"Chromium is not available: {error}")
        yield chromium
        chromium.close()


@pytest.fixture
def make_page(browser):
    """Returns a function that opens a page in its own browser context (own cookies)."""
    contexts = []

    def make(width=1100, height=800, **options):
        context = browser.new_context(viewport={"width": width, "height": height}, **options)
        context.set_default_timeout(8000)
        contexts.append(context)
        page = context.new_page()
        page.script_errors = []
        page.on("pageerror", lambda error: page.script_errors.append(str(error)))
        return page

    yield make
    for context in contexts:
        context.close()


def new_name(prefix="user"):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@pytest.fixture
def signup(base_url):
    from playwright.sync_api import expect

    def do(page, name=None):
        name = name or new_name()
        page.goto(f"{base_url}/signup")
        page.fill("#identifier", name)
        page.fill("#password", PASSWORD)
        page.click("#submit")
        expect(page.locator("#who")).to_have_text(name.lower())  # accounts are not case sensitive
        return name.lower()

    return do
