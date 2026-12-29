"""The engine inside the BlitZave app, with no web server and no port.

The CLI (__main__.py) serves the API with uvicorn on 127.0.0.1. The app has
no server at all: its window asks for blitzave://localhost/..., the app's
shell hands each request here, and handle() runs it through the same FastAPI
app as the CLI's (api/app.py), as a direct call. Nothing listens on a port,
so no other program and no web page can reach the user's data.

The shell calls four functions (DESIGN-app.md, engine change 1):

    start(folder, service)                         once, as the app opens
    handle(method, url, headers, body)             each request from the window
        -> (status, headers, body)
    secrets()                                      before an update goes in
    stop()                                         once, as the app quits
"""

import asyncio
import logging
import os
import shutil
import sqlite3
import tempfile
import threading
from importlib import metadata
from pathlib import Path
from urllib.parse import unquote, urlsplit

import keyring
from keyring.errors import KeyringError

from blitzave import backup, errorlog, jobs, keychain
from blitzave.api.app import create_app
from blitzave.store import db
from blitzave.your_data import KEYCHAIN_USERNAMES

logger = logging.getLogger(__name__)

# One event loop, in a thread of its own, from start() to stop(). The app's
# startup (the sync) and every request run on it, as they would on uvicorn's.
_loop: asyncio.AbstractEventLoop | None = None
_thread: threading.Thread | None = None
_app = None
_lifespan = None


class NewerData(Exception):
    """The data in the folder was last opened by a newer BlitZave than this
    engine. Opening it here could damage it, so start() refuses and leaves
    every file as it was."""

    def __init__(self, data_version: int, engine_version: int):
        self.data_version = data_version
        self.engine_version = engine_version
        super().__init__(
            f"This data was last opened by a newer BlitZave (its layout is version "
            f"{data_version}; this one knows up to {engine_version}). It is untouched."
        )


def _data_version(database: Path) -> int:
    """The layout version a database was left at, read without changing any
    file. SQLite can't open a WAL-mode database read-only without creating
    its -wal and -shm files, so a clean one is read as immutable. A -wal
    left behind (the app crashed) may hold the newest version, and immutable
    ignores it, so then a copy of both files is read in a scratch folder. The
    scratch folder is inside the data folder, never the system's temp folder,
    so no copy of the money ever lands outside it; it's gone once read."""
    wal = database.with_name(database.name + "-wal")
    if not wal.exists():
        conn = sqlite3.connect(f"{database.as_uri()}?immutable=1", uri=True)
        try:
            return conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
    with tempfile.TemporaryDirectory(dir=database.parent) as scratch:
        copy = Path(scratch) / database.name
        shutil.copy(database, copy)
        shutil.copy(wal, copy.with_name(copy.name + "-wal"))
        conn = sqlite3.connect(f"{copy.as_uri()}?mode=ro", uri=True)
        try:
            return conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()


def start(folder: Path, service: str, *, keychain_in_folder: bool = False) -> None:
    """Open the data in `folder` the way `blitzave` opens ~/BlitZave: every
    file private to the user, the system keychain (or a file, where there's
    none), Live when there's a bank or data and Demo otherwise, then the
    app's startup, which syncs.

    `service` is the name the app's secrets are filed under (its app ID), so
    they never mix with the CLI's. keychain_in_folder keeps them in a file in
    `folder` and never asks the system keychain: for the self-check, which
    runs in a throwaway folder. If startup fails, nothing is left running, so
    the shell can say so and start again.

    Data left by a newer BlitZave is refused with NewerData before anything
    is written (DESIGN-app.md, engine change 7). Only Live's database counts:
    Demo holds made-up data and is made again, never migrated.

    The first time this version of BlitZave opens Live's data, a copy of it
    goes in backups/ first (engine change 8). If the copy can't be made,
    start() raises and the database is untouched.

    From the umask on, warnings and errors also go to logs/blitzave.log
    (errorlog.py: never an amount or a name)."""
    if _loop is not None:
        raise RuntimeError("the engine is already started")
    database = folder / "blitzave.db"
    if database.exists():
        newest = db.newest_version()
        if (found := _data_version(database)) > newest:
            raise NewerData(found, newest)
    os.umask(0o077)  # before the copy below, so it is private too
    errorlog.start(folder)
    try:
        _open(folder, service, keychain_in_folder)
    except BaseException:
        errorlog.stop()
        raise


def _open(folder: Path, service: str, keychain_in_folder: bool) -> None:
    global _loop, _thread, _app, _lifespan
    database = folder / "blitzave.db"
    if database.exists():
        # Before jobs.start() migrates it. If this fails, start() raises and
        # nothing has opened the database.
        backup.safety_copy_before_version(
            database, metadata.version("blitzave"), folder / "backups"
        )
    os.environ["BLITZAVE_HOME"] = str(folder)  # db reads it on every connect
    keychain.SERVICE = service  # before anything reads or saves a secret
    if keychain_in_folder:
        keyring.set_keyring(keychain.FileKeyring(folder / keychain.FILE_NAME))
    else:
        keychain.use_file_if_needed(folder)
    jobs.start()
    _app = create_app(in_app=True)
    _loop = asyncio.new_event_loop()
    _thread = threading.Thread(target=_loop.run_forever, name="blitzave-engine", daemon=True)
    _thread.start()
    _lifespan = _app.router.lifespan_context(_app)
    try:
        _run(_lifespan.__aenter__())
    except BaseException:
        _loop.call_soon_threadsafe(_loop.stop)
        _thread.join()
        _loop.close()
        _loop = _thread = _app = _lifespan = None
        raise


def handle(
    method: str, url: str, headers: list[tuple[str, str]], body: bytes
) -> tuple[int, list[tuple[str, str]], bytes]:
    """One request from the window, answered by the API or the UI's files.
    Any thread may call it, and several at once."""
    if _loop is None:
        raise RuntimeError("the engine isn't started: call host.start() first")
    return _run(_answer(method, url, headers, body))


def secrets() -> list[tuple[str, str]]:
    """Every secret this app has in the system keychain, as (name, secret).
    Only for the shell, which passes them to a new version as it takes over
    (app/src/handover.rs); no API route returns them. Empty where they're
    kept in a file: any version can read that. One that can't be read is
    left out, and macOS asks about it later."""
    if isinstance(keyring.get_keyring(), keychain.FileKeyring):
        return []
    found = []
    for name in KEYCHAIN_USERNAMES:
        try:
            secret = keyring.get_password(keychain.SERVICE, name)
        except KeyringError:
            continue
        if secret is not None:
            found.append((name, secret))
    return found


def stop() -> None:
    """The app's shutdown, then the loop's. Nothing is waiting to be saved:
    each write is in the database when its request returns."""
    global _loop, _thread, _app, _lifespan
    if _loop is None:
        return
    _run(_lifespan.__aexit__(None, None, None))
    _loop.call_soon_threadsafe(_loop.stop)
    _thread.join()
    _loop.close()
    _loop = _thread = _app = _lifespan = None
    errorlog.stop()


def _run(coroutine):
    """Run on the engine's loop, and wait for the result."""
    return asyncio.run_coroutine_threadsafe(coroutine, _loop).result()


async def _answer(method, url, headers, body):
    """The request as an ASGI call to the FastAPI app, and its answer
    collected whole. This is what uvicorn does with a request that arrived
    on a socket."""
    parts = urlsplit(url)  # blitzave://localhost/api/home?x=1
    if "host" not in {name.lower() for name, _ in headers}:
        # The window sends none for blitzave://, and the trusted-host rule
        # needs one. It's the name in the URL.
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
    body_sent = False

    async def receive():
        nonlocal body_sent
        if not body_sent:
            body_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        # Nobody hangs up on a direct call. Starlette waits for that beside
        # a streamed answer, and cancels the wait once the answer is sent.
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
        # Starlette has already sent its 500 page, and raises again for the
        # server's log. There's no server, so this is the log.
        logger.exception("%s %s failed", method, parts.path)
        if status is None:
            raise
    return status, out_headers, b"".join(chunks)
