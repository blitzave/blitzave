"""Restore a safety copy, and delete all the data: the two things the app does
for the user that, on the command line, mean touching files by hand
(DESIGN-app.md, "Hidden files mean the app has to do more"). Only inside the
app: the routes answer 409 anywhere else (api/routes.py).

Both work on the one folder the app was started in, jobs.LIVE.home, and
nothing outside it. Neither runs while a sync does."""

import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from blitzave import backup, errorlog, jobs, keychain
from blitzave.sources import models, simplefin
from blitzave.store import db

# Every secret BlitZave keeps, filed under keychain.SERVICE (the app's own
# name, never the CLI's "blitzave").
KEYCHAIN_USERNAMES = (simplefin.KEYRING_USERNAME, models.KEYRING_USERNAME)
CLI_SERVICE = "blitzave"


class UnknownCopy(Exception):
    """The name isn't one of the listed safety copies."""


class CantDo(Exception):
    """Refused, with a calm reason for the user. Nothing was changed."""


def folder() -> Path:
    """The app's data folder: Live's, whichever profile is showing."""
    return jobs.LIVE.home


def copies() -> list[dict]:
    return backup.list_copies(folder() / "backups")


def _check_readable(copy: Path) -> None:
    """Refuses a copy that is damaged or from a newer BlitZave. Read as
    immutable, so no file appears beside it (a copy is whole: it has no -wal)."""
    try:
        with closing(sqlite3.connect(f"{copy.as_uri()}?immutable=1", uri=True)) as conn:
            sound = conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            version = conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError:
        sound, version = False, 0
    if not sound:
        raise CantDo("This safety copy is damaged, so it can't be restored. Nothing was changed.")
    if version > db.newest_version():
        raise CantDo(
            "This copy was made by a newer BlitZave than this one, so it can't be opened here. "
            "Nothing was changed."
        )


def restore(name: str) -> None:
    """Replace the data with the safety copy `name`. Today's data is kept as a
    new safety copy first. The copy goes into the live database through
    SQLite's backup API, in one transaction: a database in WAL mode, with its
    -wal and -shm, is handled by SQLite, and a failure leaves the data as it
    was. Then the normal open migrates it forward, and Live shows."""
    if name not in {c["name"] for c in copies()}:
        raise UnknownCopy(name)
    backups = folder() / "backups"
    chosen = backups / name
    with jobs.no_sync_meanwhile():
        _check_readable(chosen)
        database = folder() / "blitzave.db"
        try:
            backup.safety_copy_before_restore(database, backups, keep_also=chosen)
        except FileExistsError as e:
            raise CantDo("Another restore just ran. Wait a moment and try again.") from e
        with (
            closing(sqlite3.connect(f"{chosen.as_uri()}?immutable=1", uri=True)) as source,
            closing(sqlite3.connect(database)) as live,
        ):
            source.backup(live)
        jobs.open_live()  # Live shows, even if Demo was
        db.connect().close()  # the normal open: migrates it forward


def _is_never_ours(where: Path) -> bool:
    """True for a folder delete_all must never empty, should the app ever be
    started on the wrong one: the home folder, anything above it, and the
    command line's ~/BlitZave with everything in it."""
    home = Path.home().resolve()
    where = where.resolve()
    return home.is_relative_to(where) or where.is_relative_to(home / "BlitZave")


def delete_all() -> None:
    """Everything BlitZave keeps on this device: the app's keychain entries,
    then every file in its folder (the folder itself stays, the engine is
    running in it). The engine is then at its first run, showing Demo."""
    where = folder()
    if keychain.SERVICE == CLI_SERVICE or _is_never_ours(where):
        raise CantDo("This isn't the app's own folder, so nothing was deleted.")
    with jobs.no_sync_meanwhile():
        for username in KEYCHAIN_USERNAMES:
            try:
                keyring.delete_password(keychain.SERVICE, username)
            except PasswordDeleteError:
                pass  # none saved
            except KeyringError as e:
                raise CantDo("BlitZave couldn't reach the keychain, so nothing was deleted.") from e
        errorlog.stop()  # its file is about to go
        try:
            for item in where.iterdir():
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item)
                else:
                    item.unlink()
        finally:
            errorlog.start(where)
        os.environ["BLITZAVE_HOME"] = str(where)  # Demo may have been showing
        jobs.start()  # a new folder: nothing saved, so Demo
