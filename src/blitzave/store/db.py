import json
import os
import sqlite3
from pathlib import Path

from blitzave import backup
from blitzave.refine import splits

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def newest_version() -> int:
    """The layout version this engine's newest migration brings a database to."""
    return max(int(m.name.split("_", 1)[0]) for m in MIGRATIONS_DIR.glob("*.sql"))


def home_path() -> Path:
    """The data folder, without creating it."""
    override = os.environ.get("BLITZAVE_HOME")
    return Path(override) if override else Path.home() / "BlitZave"


def home_dir() -> Path:
    path = home_path()
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def db_path() -> Path:
    return home_dir() / "blitzave.db"


def database_exists() -> bool:
    """Whether BlitZave has a database yet. Only looks: never creates the folder."""
    return (home_path() / "blitzave.db").exists()


def connect(path: Path | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or db_path())
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    # A big sort or temporary index stays in memory, never in the system's temp folder.
    conn.execute("PRAGMA temp_store = MEMORY")
    migrate(conn, backups_dir=home_dir() / "backups")
    conn.set_authorizer(deny_schema_changes)
    return conn


# Statements the app's connection may never run once migrations are done
# (maintainer call, 2026-11-01). Schema changes belong to migrations only, so
# a bug in a route or a job can read and write rows but never alter tables,
# attach another file, or switch off foreign keys.
SCHEMA_ACTIONS = {
    sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_INDEX,
    sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER,
    sqlite3.SQLITE_CREATE_VTABLE,
    sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_INDEX,
    sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_INDEX,
    sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER,
    sqlite3.SQLITE_DROP_VTABLE,
    sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_INDEX,
    sqlite3.SQLITE_DROP_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER,
    sqlite3.SQLITE_ALTER_TABLE,
    sqlite3.SQLITE_ATTACH,
    sqlite3.SQLITE_DETACH,
}


def deny_schema_changes(action, arg1, arg2, db_name, trigger):
    if action in SCHEMA_ACTIONS:
        return sqlite3.SQLITE_DENY
    # Reading a pragma (PRAGMA foreign_keys) is fine; setting one is not.
    if action == sqlite3.SQLITE_PRAGMA and arg2 is not None:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _old_split_in_cents(amount_cents: int, categories: str) -> str:
    """Migration 012, for each transaction: an old split ({category_id:
    fraction}, as JSON text) in cents, by refine/splits.py's rule with the
    old fractions as shares. Anything that isn't a split raises, and the
    migration stops with nothing changed."""
    fractions = json.loads(categories)
    if not fractions:
        return "{}"
    shares = splits.whole_shares({int(k): v for k, v in fractions.items()})
    cents = splits.split_cents(amount_cents, shares)
    return json.dumps({str(k): v for k, v in cents.items()})


def migrate(conn: sqlite3.Connection, backups_dir: Path | None = None) -> None:
    """Apply pending migrations. Up to date (every normal start) runs no DDL.

    With backups_dir, a database that already holds data is snapshotted
    before the first pending migration. If the snapshot fails, nothing is
    migrated: an update never touches the only copy.

    Each file runs in one transaction with its version bump, so one that
    fails part way changes nothing and runs again, whole, next time."""
    current_version = conn.execute("PRAGMA user_version").fetchone()[0]
    pending = [(int(m.name.split("_", 1)[0]), m) for m in sorted(MIGRATIONS_DIR.glob("*.sql"))]
    pending = [(v, m) for v, m in pending if v > current_version]
    if pending and current_version > 0 and backups_dir is not None:
        backup.snapshot_before_migration(conn, current_version, backups_dir)
    # Migration 012 turns each old split into cents with the engine's own
    # rule, which SQL can't do exactly on floats.
    conn.create_function("old_split_in_cents", 2, _old_split_in_cents, deterministic=True)
    for version, migration in pending:
        try:
            conn.executescript(
                f"BEGIN;\n{migration.read_text()}\nPRAGMA user_version = {version};\nCOMMIT;"
            )
        except sqlite3.Error:
            conn.rollback()
            raise
