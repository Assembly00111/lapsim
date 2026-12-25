"""Builds the site, serves it under /lapsim/ like GitHub Pages, and opens it in a real browser.

LAPSIM_BROWSER chooses chrome (installed Google Chrome, the default), chromium, firefox or webkit.
"""

import functools
import os
import subprocess
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent.parent
SHOTS = ROOT / "test-results"
BROWSER = os.environ.get("LAPSIM_BROWSER", "chrome")
DESKTOP, PHONE = (1280, 900), (390, 844)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    """Address of a server that has the site at / and at /lapsim/."""
    root = tmp_path_factory.mktemp("pages")
    subprocess.run([sys.executable, ROOT / "web/build.py", root / "lapsim"], check=True, capture_output=True)
    for item in (root / "lapsim").iterdir():
        (root / item.name).symlink_to(item)
    handler = functools.partial(QuietHandler, directory=str(root))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(scope="session")
def browser():
    with sync_api.sync_playwright() as p:
        if BROWSER == "chrome":
            running = p.chromium.launch(channel="chrome")
        else:
            running = getattr(p, BROWSER).launch(executable_path=os.environ.get("LAPSIM_BROWSER_PATH"))
        yield running
        running.close()


class Site:
    """One browser window on the site, with everything it did wrong."""

    def __init__(self, browser, address, size):
        options = {"viewport": {"width": size[0], "height": size[1]}, "accept_downloads": True}
        if size == PHONE and BROWSER != "firefox":
            options |= {"has_touch": True, "is_mobile": True, "device_scale_factor": 2}
        self.context = browser.new_context(**options)
        self.page = self.context.new_page()
        self.page.set_default_timeout(20_000)
        self.address = address
        self.size = "phone" if size == PHONE else "desktop"
        self.problems, self.requests = [], []
        self.outside = ()  # other servers that this test expects the page to ask
        self.page.on("console", self.hear)
        self.page.on("pageerror", lambda e: self.problems.append(str(e)))
        self.context.on("request", lambda r: self.requests.append(r))

    def hear(self, message):
        if message.type == "error":
            self.problems.append(message.text)

    def open(self, screen="", ready=True):
        self.page.goto(f"{self.address}#{screen}")
        if ready:
            self.wait_ready()
        return self.page

    def wait_ready(self):
        self.page.wait_for_selector("html[data-engine=ready]", state="attached", timeout=60_000)

    def go(self, screen):
        self.page.click(f"#nav-{screen}")
        self.page.wait_for_selector(f"#screen-{screen}")

    def settled(self, screen):
        """Wait until the results of a screen are up to date."""
        self.page.wait_for_selector(f"#screen-{screen} .results:not([hidden]):not(.is-stale)", timeout=60_000)

    def value(self, name, screen="lap"):
        """A result at full precision."""
        return float(self.page.get_attribute(f"#screen-{screen} [data-name='{name}']", "data-value"))

    def upload(self, selector, name, text):
        self.page.set_input_files(selector, {"name": name, "mimeType": "text/plain", "buffer": text.encode()})

    def shot(self, name):
        SHOTS.mkdir(exist_ok=True)
        self.page.evaluate("scrollTo(0, 0)")
        self.page.wait_for_timeout(300)
        self.page.screenshot(path=SHOTS / f"{name}-{self.size}-{BROWSER}.png", full_page=True)

    def check(self):
        """Nothing went wrong, nothing left the site, no car values in any address."""
        assert self.problems == []
        for request in self.requests:
            if request.url.startswith(self.outside or ("no other server",)):
                continue
            assert request.url.startswith((self.address, "data:", "blob:")), f"contacted {request.url}"
            assert request.method == "GET" and "?" not in request.url, request.url
        assert self.page.evaluate("location.search") == ""
        wide = self.page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert wide <= 0, f"page is {wide}px too wide"


@pytest.fixture
def open_site(browser, server):
    """open_site(size) gives a Site under /lapsim/; everything is closed afterwards."""
    opened = []

    def make(size=DESKTOP, path="lapsim/"):
        opened.append(Site(browser, server + path, size))
        return opened[-1]

    yield make
    for site in opened:
        site.context.close()


@pytest.fixture
def site(open_site):
    return open_site()


@pytest.fixture(params=[DESKTOP, PHONE], ids=["desktop", "phone"])
def sized_site(request, open_site):
    return open_site(request.param)
