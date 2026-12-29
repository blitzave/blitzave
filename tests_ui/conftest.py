"""Fixtures for the pages and journeys (see README.md).

The engine runs in this process, in a throwaway folder, through host.start().
Each page's requests never leave the browser: a route hands every request for
http://blitzave.localhost to host.handle() and fulfils it with the answer, and
aborts anything else. No server, no port: the path the app's window uses."""

import json
import os
import tempfile

# No test may touch the real ~/BlitZave. Ever. Set before blitzave is
# imported, so even a default worked out at import time lands in a throwaway.
os.environ["BLITZAVE_HOME"] = tempfile.mkdtemp(prefix="blitzave-ui-tests-")

import keyring
import pytest

from blitzave import host, jobs, keychain

ORIGIN = "http://blitzave.localhost"
SERVICE = "io.example.blitzave-ui"

# Playwright adds these itself when it fulfils a request.
_LEFT_TO_PLAYWRIGHT = {"content-length", "transfer-encoding", "connection"}


class Engine:
    """One folder and the engine running on it. quit() and reopen() are what
    closing and opening the app do to the engine."""

    def __init__(self, folder):
        self.folder = folder

    def start(self):
        host.start(self.folder, SERVICE, keychain_in_folder=True)

    def quit(self):
        host.stop()

    def reopen(self):
        self.quit()
        self.start()


@pytest.fixture(autouse=True)
def as_it_was(monkeypatch):
    """host.start() changes the whole process: the keychain backend, the name
    secrets are filed under, the umask, BLITZAVE_HOME and which profile is
    showing. All put back, and the engine stopped, after each test."""
    monkeypatch.setenv("BLITZAVE_HOME", os.environ["BLITZAVE_HOME"])
    monkeypatch.setattr(keychain, "SERVICE", keychain.SERVICE)
    for name in ("PROFILE", "LIVE", "DEMO"):
        monkeypatch.setattr(jobs, name, getattr(jobs, name))
    ring = keyring.get_keyring()
    umask = os.umask(0o022)
    os.umask(umask)
    yield
    host.stop()
    keyring.set_keyring(ring)
    os.umask(umask)


@pytest.fixture
def new_engine(tmp_path_factory):
    """Starts the engine on a new folder, which opens on the made-up Demo
    household. Call it again for a second, fresh folder: the first engine is
    stopped first, since the process holds only one."""

    def make():
        host.stop()
        engine = Engine(tmp_path_factory.mktemp("app"))
        engine.start()
        return engine

    return make


@pytest.fixture
def engine(new_engine):
    return new_engine()


class Watch:
    """What went wrong in a page: console errors, script errors, requests
    that tried to leave the app, and API answers of 400 or more."""

    def __init__(self):
        self.problems = []
        self.api_errors_ok = False

    def allow_api_errors(self):
        """For a test that expects the engine to refuse something. The
        browser logs each refused fetch as a console error too, so those are
        let through along with the answer."""
        self.api_errors_ok = True

    def check(self):
        """Every test ends with this, so a problem fails the test itself."""
        assert not self.problems, "The page had problems:\n" + "\n".join(self.problems)


@pytest.fixture
def browser_context_args(browser_context_args, request):
    """A test (or its parametrize, indirectly) can add a viewport or a
    color_scheme to the context its page is made in."""
    return {**browser_context_args, **getattr(request, "param", {})}


@pytest.fixture
def watch():
    return Watch()


@pytest.fixture
def context(browser, browser_context_args, watch, engine):
    """A fresh browser context whose every request goes to host.handle().
    Needs the engine, so the engine is up before the first request."""
    context = browser.new_context(
        **browser_context_args, base_url=ORIGIN + "/", accept_downloads=True
    )
    context.route("**/*", lambda route: _answer(route, watch))
    context.on("page", lambda page: _watch_page(page, watch))
    yield context
    context.close()


@pytest.fixture
def page(context):
    page = context.new_page()
    page.set_default_timeout(10_000)  # nothing here waits on a network
    return page


def _answer(route, watch):
    request = route.request
    if not request.url.startswith(ORIGIN + "/"):
        watch.problems.append(f"left the app: {request.method} {request.url}")
        route.abort()
        return
    if request.url == ORIGIN + "/app/updates":
        # The shell's own answer (app/src/updates.rs), from a copy that can't
        # update itself. test_updates.py stands in for one that can.
        route.fulfill(status=200, content_type="application/json", body='{"works": false}')
        return
    headers = [(name, value) for name, value in request.headers.items()]
    status, out, body = host.handle(
        request.method, request.url, headers, request.post_data_buffer or b""
    )
    if status >= 400 and request.url.startswith(ORIGIN + "/api") and not watch.api_errors_ok:
        watch.problems.append(f"{request.method} {request.url} answered {status}")
    route.fulfill(
        status=status,
        headers={k: v for k, v in out if k.lower() not in _LEFT_TO_PLAYWRIGHT},
        body=body,
    )


def _watch_page(page, watch):
    def console(message):
        if message.type == "error" and not watch.api_errors_ok:
            watch.problems.append(f"console error: {message.text}")

    page.on("console", console)
    page.on("pageerror", lambda error: watch.problems.append(f"page error: {error}"))


def ask(path):
    """A GET straight to the engine, for what a test needs to know (an
    account's id) without going through the page."""
    status, _, body = host.handle("GET", f"{ORIGIN}{path}", [], b"")
    assert status == 200, f"{path} answered {status}"
    return json.loads(body)
