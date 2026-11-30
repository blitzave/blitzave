import sqlite3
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
    """Copy the database into backups_dir before a sync removes accounts.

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
