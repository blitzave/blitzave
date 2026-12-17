"""The FastAPI app and the page rules around it: which hosts may ask, which
pages may write, the headers every answer carries, and the UI's files.

It lives here, not in __main__.py, so the app can run the engine without
loading a web server: __main__.py serves it with uvicorn for the CLI, and
host.py will answer the app's requests with it directly (DESIGN-app.md,
engine change 1)."""

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from blitzave import jobs
from blitzave.api.routes import router
from blitzave.store import db, users

logger = logging.getLogger(__name__)

# dev/ — a throwaway debug page, not the product UI. See AGENTS.md
# ("Two zones"). Mounted same-origin so it needs no CORS.
DEV_DIR = Path(__file__).resolve().parents[3] / "dev"

# blitzave/web/ — the vibecoded UI, served same-origin at / so the localhost
# API never needs CORS. See AGENTS.md ("The vibecoded zone"). It lives inside
# the package so `uv tool install` ships it; dev/ above is left out on purpose.
WEB_DIR = Path(__file__).resolve().parents[1] / "web"

# DNS rebinding: a page on evil.example can point its own name at 127.0.0.1,
# and the browser then lets it read this server as if it were its own site.
# The request's Host header still says evil.example, so any name but ours
# gets a 400. Only the name is checked: a page can't make the browser send
# 127.0.0.1 or localhost unless it really was opened there. The app's window
# on Windows asks as blitzave.localhost (see APP_ORIGINS).
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "blitzave.localhost"]

# The app's own window (DESIGN-app.md, engine change 3). It loads the UI
# from blitzave://localhost on Apple and Linux, and on Windows, where
# WebView2 serves the app's pages as if from a website, from
# http://blitzave.localhost. No website can have either origin, so a write
# from one is the user's own. Whether the Windows shell hands requests over
# as blitzave.localhost or as localhost isn't known until the Windows app is
# built, so its origin is listed here and its name in ALLOWED_HOSTS: either
# way works. They count only inside the app (see same_origin_writes).
APP_ORIGINS = {"blitzave://localhost", "http://blitzave.localhost"}

# Methods that only read. Everything else is a write, and gets checked below.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# FastAPI's API docs load their script from a CDN, so they're left out of
# the page rules below (which would block it).
DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc"}

# Sent with every page and answer. The page runs only its own files, no
# other site may show it inside a frame (where it could be clicked by
# trickery), and the sites it links to aren't told where it was opened.
# Inline styles stay allowed: the UI writes style="" attributes in markup.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

# Money data: no browser or web view keeps a copy of an /api answer, errors
# included. Pages and static files hold none, so they keep no-cache (below)
# and revalidate.
NO_STORE = "no-store"


async def same_origin_writes(request: Request, call_next):
    """Cross-site writes: any website the user visits can make their browser
    send a request here. It can't read the answer (there's no CORS), but a
    write would still land. A browser always says which page a write came
    from, in Origin, so a write from any page but this one, or the app's own
    window, gets a 403. A request with no Origin didn't come from a web page
    (curl, the tests).

    The app's origins count only inside the app. The CLI's rule stays the one
    that was audited (only its own page); only the app's own window may use
    those addresses."""
    origin = request.headers.get("origin")
    ours = f"http://{request.headers.get('host')}"
    app_origins = APP_ORIGINS if request.app.state.in_app else set()
    if (
        request.method not in SAFE_METHODS
        and origin is not None
        and origin != ours
        and origin not in app_origins
    ):
        return PlainTextResponse("Cross-origin request refused", status_code=403)
    response = await call_next(request)
    if request.url.path not in DOCS_PATHS:
        response.headers.update(SECURITY_HEADERS)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = NO_STORE
    return response


async def answer_a_bug(request: Request, exc: Exception):
    """A route that crashed. Starlette answers that outside the middleware
    above, so the 500 gets its headers here. Starlette raises the error
    again after this answer, so it's logged as before."""
    headers = dict(SECURITY_HEADERS)
    if request.url.path.startswith("/api/"):
        headers["Cache-Control"] = NO_STORE
    return PlainTextResponse("Internal Server Error", status_code=500, headers=headers)


class RevalidatingStaticFiles(StaticFiles):
    """The UI is plain ES modules with no build step and no hashed filenames,
    so after an update the browser must re-check every file or it can run a
    mix of old and new modules. no-cache still allows cached copies; it only
    forces a revalidation, which on localhost is an instant 304."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _startup_sync() -> None:
    try:
        jobs.sync()
    except jobs.SyncError as e:
        logger.info("startup sync skipped: %s", e)
    except Exception:
        # A bug in sync must not keep the app from opening on what it has.
        logger.exception("startup sync failed")


def _sync_behind_home() -> None:
    """Starts the startup sync on its own thread and returns at once. Tests
    that want it finished before the app opens swap this for _startup_sync."""
    threading.Thread(target=_startup_sync, name="startup-sync", daemon=True).start()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    conn = db.connect()
    try:
        users.get_or_create_user(conn)
    finally:
        conn.close()

    # "The ally shows up when you open it" — sync on startup so there's
    # something to see with no button to press. Behind Home, on its own
    # thread: Home must never wait on the bank (the app's launch budget is
    # 1.5 s; SimpleFIN can take many seconds), so it opens on what's stored
    # and /api/profile says "syncing" until this ends. A failed/skipped sync
    # must never take the API down (AGENTS.md: "the API reports an honest
    # 'last synced'"), so this only logs. It only ever syncs Live: a saved
    # token always opens Live, and Demo has no bank. A daemon thread is fine
    # at exit: SQLite rolls back a write that wasn't finished.
    if jobs.PROFILE.source is not None:
        _sync_behind_home()

    # Opt-in and at most once a day (see jobs.check_for_update). Offline or
    # no release yet just means there's nothing new to show. Never in Demo:
    # it would touch the network for nothing. Never in the app, which updates
    # itself (DESIGN-app.md, engine change 5).
    if jobs.PROFILE is jobs.LIVE and not app.state.in_app:
        try:
            jobs.check_for_update(date.today())
        except jobs.UpdateCheckError as e:
            logger.info("update check skipped: %s", e)

    yield


def create_app(in_app: bool = False) -> FastAPI:
    """The engine's API and pages. in_app is True inside the BlitZave app
    (host.py), which updates itself, so the engine's own update check is off
    there; the CLI leaves it False."""
    app = FastAPI(title="BlitZave", lifespan=lifespan)
    app.state.in_app = in_app
    app.middleware("http")(same_origin_writes)
    app.add_exception_handler(Exception, answer_a_bug)
    # Added last, so it runs first and wraps everything below: the API,
    # /docs, /dev and the UI.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    app.include_router(router)
    if DEV_DIR.is_dir():
        app.mount("/dev", RevalidatingStaticFiles(directory=DEV_DIR, html=True), name="dev")
    if WEB_DIR.is_dir():
        # Mounted last: API routes and /docs are matched first, everything
        # else falls through to the UI's static files.
        app.mount("/", RevalidatingStaticFiles(directory=WEB_DIR, html=True), name="web")
    return app
