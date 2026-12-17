"""Spike A's host: the engine inside the app, with no server and no port.

Throwaway (DESIGN-app.md, Phase 0). The real one is the engine's own host.py
(engine change 1), reviewed like the rest of the engine. This one only proves
the path: the shell hands it one request from blitzave://, and it runs that
request through the same FastAPI app the CLI serves, as an ASGI call, on one
event loop that lives as long as the app. Nothing opens a socket.

It always shows the Demo household, the way `blitzave --demo` does: a
temporary folder and a keychain in memory, so it can never reach real data.
"""

import asyncio
import logging
import os
import shutil
import threading
import time
from contextlib import AsyncExitStack
from urllib.parse import unquote, urlsplit

logger = logging.getLogger("spike_host")

_loop: asyncio.AbstractEventLoop | None = None
_app = None
_stack: AsyncExitStack | None = None
_folder = None


def start() -> dict:
    """Open Demo, build the app, run its startup. Returns how long each part
    took, in milliseconds, for the spike's report."""
    global _loop, _app, _stack, _folder
    logging.basicConfig(level=logging.INFO, format="python: %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # Demo's set-up calls
    os.umask(0o077)  # every file it makes is private, as in the CLI's main()
    took = {}

    t = time.perf_counter()
    from blitzave import jobs

    # The CLI's create_app() still lives in __main__.py, which imports uvicorn.
    # Importing uvicorn opens nothing; api/app.py (engine change 1) moves
    # create_app() out so the app can leave uvicorn out entirely.
    from blitzave.__main__ import create_app

    took["import"] = _ms(t)

    t = time.perf_counter()
    jobs.start(demo_only=True)  # temporary folder, keychain in memory
    _folder = jobs.DEMO.home
    took["demo"] = _ms(t)

    t = time.perf_counter()
    _app = create_app()
    _loop = asyncio.new_event_loop()
    threading.Thread(target=_loop.run_forever, name="engine", daemon=True).start()
    _stack = AsyncExitStack()
    _run(_stack.enter_async_context(_app.router.lifespan_context(_app)))
    took["startup"] = _ms(t)
    return took


def handle(
    method: str, url: str, headers: list[tuple[str, str]], body: bytes
) -> tuple[int, list[tuple[str, str]], bytes]:
    """One request from the web view, answered by the FastAPI app."""
    return _run(_call(method, url, headers, body))


def stop() -> None:
    """Run the app's shutdown, then delete the Demo folder: nothing is kept."""
    if _loop is None:
        return
    _run(_stack.aclose())
    _loop.call_soon_threadsafe(_loop.stop)
    shutil.rmtree(_folder, ignore_errors=True)


def _run(coro):
    return asyncio.run_coroutine_threadsafe(coro, _loop).result()


def _ms(since: float) -> int:
    return round((time.perf_counter() - since) * 1000)


async def _call(method, url, headers, body):
    parts = urlsplit(url)  # blitzave://localhost/api/home?x=1
    names = {name.lower() for name, _ in headers}
    if "host" not in names:  # TrustedHostMiddleware reads it; WebKit sends none here
        headers = [*headers, ("host", parts.netloc)]
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method,
        "scheme": parts.scheme,
        "path": unquote(parts.path) or "/",
        "raw_path": (parts.path or "/").encode(),
        "query_string": parts.query.encode(),
        "root_path": "",
        "headers": [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers],
        "client": None,
        "server": None,
    }
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        # Nobody hangs up on an in-process call. Starlette listens for a
        # disconnect beside a streamed answer and cancels this when it's done.
        await asyncio.Future()

    status = None
    out_headers: list[tuple[str, str]] = []
    chunks: list[bytes] = []

    async def send(message):
        nonlocal status, out_headers
        if message["type"] == "http.response.start":
            status = message["status"]
            out_headers = [
                (k.decode("latin-1"), v.decode("latin-1")) for k, v in message.get("headers", [])
            ]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    try:
        await _app(scope, receive, send)
    except Exception:
        # Starlette has already sent its 500 page, then raises again for the
        # server's log. There's no server, so this is the log.
        logger.exception("%s %s failed", method, parts.path)
        if status is None:
            raise
    return status, out_headers, b"".join(chunks)
