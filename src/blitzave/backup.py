import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

# Snapshots are taken only right before something rewrites the user's only
# database: an update's migrations (maintainer call, 2026-11-01), and a sync
# removing accounts SimpleFIN no longer returns (2026-11-30). A normal start
# or sync takes none.
KEEP = 3


def snapshot_before_migration(
    conn: sqlite3.Connection, version: int, backups_dir: Path, today: date | None = None
) -> Path:
    """Copy the database, as it is at `version`, into backups_dir.

    If a snapshot for this version and day already exists (a migration failed
    and the app was started again), keep it: it's the copy taken before the
    failed attempt touched anything."""
    backups_dir.mkdir(mode=0o700, exist_ok=True)
    day = (today or date.today()).isoformat()
    target = backups_dir / f"blitzave-v{version:03d}-{day}.db"
    if not target.exists():
        conn.execute("VACUUM INTO ?", (str(target),))
    prune(backups_dir)
    return target


def snapshot_before_removal(
    conn: sqlite3.Connection, backups_dir: Path, today: date | None = None
) -> Path:
    """Copy the database into backups_dir before accounts are removed.

    One a day: if a removal already ran today, its snapshot is older than
    this one would be, so it already holds everything. Uses SQLite's backup
    API, since the app's connection may not run VACUUM INTO (db.py)."""
    backups_dir.mkdir(mode=0o700, exist_ok=True)
    day = (today or date.today()).isoformat()
    target = backups_dir / f"blitzave-removal-{day}.db"
    if not target.exists():
        copy = sqlite3.connect(target)
        try:
            conn.backup(copy)
        finally:
            copy.close()
    prune(backups_dir, pattern="blitzave-removal-*.db")
    return target


def prune(backups_dir: Path, keep: int = KEEP, pattern: str = "blitzave-v*.db") -> None:
    # Zero-padded version (or none), then ISO date: name order is age order.
    snapshots = sorted(backups_dir.glob(pattern))
    for old in snapshots[:-keep]:
        old.unlink()


def safety_copy_before_version(database: Path, version: str, backups_dir: Path) -> Path | None:
    """The app's copy of the data from before a new version of BlitZave first
    opens it, so an update that goes wrong never costs the only copy
    (DESIGN-app.md, engine change 8). Returns the copy, or None when this
    version already made one.

    "Opened before" is just that the copy exists. The copy is written under a
    temporary name and renamed once it's whole, so a half-written one never
    counts. It's read with a plain connection that doesn't migrate, so it's the
    data exactly as the older version left it, anything in a leftover -wal
    included. If it fails, nothing is left behind and the error goes up: the
    new version must not open data it couldn't copy.

    Keeps the last three, ordered by when each was made, not by name: version
    strings don't sort as text ("0.10.0" < "0.9.0"). The one just made is never
    pruned. The CLI's snapshots are other files and are left alone."""
    target = backups_dir / f"blitzave-before-{version}.db"
    if target.exists():
        return None
    backups_dir.mkdir(mode=0o700, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.unlink(missing_ok=True)  # left by a crash during an earlier try
    try:
        with (
            closing(sqlite3.connect(database)) as source,
            closing(sqlite3.connect(temporary)) as copy,
        ):
            source.backup(copy)
        temporary.rename(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    # This copy stays, with the newest KEEP - 1 made before it.
    older = [p for p in backups_dir.glob("blitzave-before-*.db") if p != target]
    older.sort(key=lambda p: p.stat().st_mtime_ns)  # oldest first
    for old in older[: max(0, len(older) - (KEEP - 1))]:
        old.unlink()
    return target
