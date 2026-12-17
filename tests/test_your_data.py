"""Restore a safety copy, and delete all my data: the app's two jobs for files
the user can't see (DESIGN-app.md, "Hidden files mean the app has to do more").
Through host.start and host.handle, where the app matters, and through the CLI's
create_app() for the 409s. The keychain is in memory; nothing here reaches
~/BlitZave or the real keychain."""

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
from contextlib import closing
from importlib import metadata
from pathlib import Path

import keyring
import pytest
from fastapi.testclient import TestClient

from blitzave import backup, host, jobs, keychain
from blitzave.api.app import create_app
from blitzave.demo import MemoryKeyring
from blitzave.sources import models, simplefin
from blitzave.store import db, users

SERVICE = "io.example.blitzave"
JSON = [("content-type", "application/json")]
UPGRADES = Path(__file__).parent / "upgrades"


@pytest.fixture(autouse=True)
def fake_keyring(monkeypatch):
    """Replaces conftest's: here the keychain is a real backend in memory, so
    deleting an entry can be seen. Everything back after."""
    monkeypatch.setattr(keychain, "SERVICE", keychain.SERVICE)
    ring = keyring.get_keyring()
    umask = os.umask(0o022)
    os.umask(umask)
    memory: dict[tuple[str, str], str] = {}
    keyring.set_keyring(MemoryKeyring(memory))
    yield memory
    host.stop()
    keyring.set_keyring(ring)
    os.umask(umask)


def ask(method, path, body=None):
    data = b"" if body is None else json.dumps(body).encode()
    status, _, answer = host.handle(
        method, f"blitzave://localhost{path}", JSON if body is not None else [], data
    )
    return status, (json.loads(answer) if answer.startswith((b"{", b"[")) else answer)


def live_folder(tmp_path, monkeypatch, name="app"):
    """A folder that already holds a Live database made by the engine."""
    folder = tmp_path / name
    folder.mkdir()
    monkeypatch.setenv("BLITZAVE_HOME", str(folder))
    db.connect().close()
    return folder


def add_category(name):
    assert ask("POST", "/api/categories", {"name": name, "kind": "expense"})[0] == 201


def category_names():
    return sorted(c["name"] for c in ask("GET", "/api/categories")[1])


def whole_folder(folder):
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        if p.is_file()
        else None
        for p in sorted(folder.rglob("*"))
    }


def make_copy(folder, name, names=(), age=0):
    """A safety copy in backups/ holding these categories, `age` seconds old."""
    backups = folder / "backups"
    backups.mkdir(exist_ok=True)
    path = backups / name
    path.unlink(missing_ok=True)
    conn = db.connect(path)
    user_id = users.get_or_create_user(conn)
    for n in names:
        conn.execute(
            "INSERT INTO categories (user_id, name, kind) VALUES (?, ?, 'expense')", (user_id, n)
        )
    conn.commit()
    conn.close()
    plain = sqlite3.connect(path)
    plain.execute("PRAGMA journal_mode = DELETE")  # one whole file, as a safety copy is
    plain.close()
    os.utime(path, (1_700_000_000 - age, 1_700_000_000 - age))
    return path


def copy_names(folder, kind):
    return sorted(p.name for p in (folder / "backups").glob(f"blitzave-{kind}*.db"))


def newest():
    return db.newest_version()


# --- the list ---------------------------------------------------------------


def test_the_list_has_the_four_kinds_newest_first_and_nothing_else(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    make_copy(folder, "blitzave-before-0.2.5.db", age=400)
    make_copy(folder, "blitzave-v007-2026-11-02.db", age=300)
    make_copy(folder, "blitzave-removal-2026-11-30.db", age=200)
    make_copy(folder, "blitzave-before-restore-2026-12-01-101500.db", age=100)
    backups = folder / "backups"
    for noise in (
        "blitzave.db",
        "blitzave-before-0.4.0.db.tmp",
        "blitzave-v7-2026-11-02.db",
        "blitzave-before-restore-2026-12-01.db",
        "blitzave-removal-yesterday.db",
        "notes.db",
        "credentials.json",
    ):
        (backups / noise).write_bytes(b"x")
    (backups / "blitzave-before-9.9.9.db").mkdir()  # a folder with a copy's name
    this = metadata.version("blitzave")
    host.start(folder, SERVICE)
    status, listed = ask("GET", "/api/data/backups")
    assert status == 200
    kinds = [(c["name"], c["kind"], c["version"]) for c in listed]
    # Starting the app made its own copy before this version: the newest.
    assert kinds == [
        (f"blitzave-before-{this}.db", "version", this),
        ("blitzave-before-restore-2026-12-01-101500.db", "restore", None),
        ("blitzave-removal-2026-11-30.db", "removal", None),
        ("blitzave-v007-2026-11-02.db", "layout", None),
        ("blitzave-before-0.2.5.db", "version", "0.2.5"),
    ]
    assert all(set(c) == {"name", "kind", "version", "made_at", "size_bytes"} for c in listed)
    assert all(c["size_bytes"] > 0 for c in listed)


# --- restore ----------------------------------------------------------------


def test_restore_brings_back_the_copy_and_keeps_todays_data_first(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, SERVICE)
    add_category("Tea")
    copy = make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])  # as it was
    add_category("Coffee")
    assert category_names() == ["Coffee", "Tea"]

    status, profile = ask("POST", "/api/data/restore", {"name": copy.name})

    assert status == 200
    assert profile["name"] == "live" and profile["in_app"] is True
    assert category_names() == ["Tea"]
    kept = copy_names(folder, "before-restore")
    assert len(kept) == 1
    with closing(sqlite3.connect(folder / "backups" / kept[0])) as before:
        names = {r[0] for r in before.execute("SELECT name FROM categories")}
    assert {"Tea", "Coffee"} <= names  # today's data, kept
    assert copy.exists()  # and the chosen copy is still there to go back to


def test_restore_from_demo_shows_live_again(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, SERVICE)
    copy = make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])
    assert ask("PUT", "/api/profile", {"name": "demo"})[1]["name"] == "demo"
    status, profile = ask("POST", "/api/data/restore", {"name": copy.name})
    assert status == 200 and profile["name"] == "live"
    assert category_names() == ["Tea"]


def test_a_copy_in_wal_mode_goes_in_beside_a_live_database_with_a_wal(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, SERVICE)
    copy = make_copy(folder, "blitzave-removal-2026-11-30.db", names=["From the copy"])
    conn = sqlite3.connect(copy)
    assert conn.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
    conn.close()
    # The live database has rows only in its -wal, held open by another connection.
    live = sqlite3.connect(folder / "blitzave.db")
    live.execute("PRAGMA wal_autocheckpoint = 0")
    live.execute(
        "INSERT INTO categories (user_id, name, kind) VALUES (1, 'Only in wal', 'expense')"
    )
    live.commit()
    assert (folder / "blitzave.db-wal").stat().st_size > 0
    try:
        assert ask("POST", "/api/data/restore", {"name": copy.name})[0] == 200
    finally:
        live.close()
    assert category_names() == ["From the copy"]
    kept = folder / "backups" / copy_names(folder, "before-restore")[0]
    with closing(sqlite3.connect(kept)) as before:  # the -wal's rows were kept too
        assert ("Only in wal",) in before.execute("SELECT name FROM categories").fetchall()


def test_an_old_layout_copy_is_migrated_forward_after_the_restore(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, SERVICE)
    old = folder / "backups" / "blitzave-v001-2026-11-02.db"
    old.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(old)
    conn.executescript((UPGRADES / "v0.1.0.sql").read_text())
    conn.close()
    with closing(sqlite3.connect(old)) as plain:
        old_version = plain.execute("PRAGMA user_version").fetchone()[0]
        old_accounts = plain.execute("SELECT count(*) FROM accounts").fetchone()[0]
    assert old_version < newest() and old_accounts > 0

    assert ask("POST", "/api/data/restore", {"name": old.name})[0] == 200

    with closing(sqlite3.connect(folder / "blitzave.db")) as live:
        assert live.execute("PRAGMA user_version").fetchone()[0] == newest()
        assert live.execute("SELECT count(*) FROM accounts").fetchone()[0] == old_accounts
    assert ask("GET", "/api/accounts")[0] == 200
    with closing(sqlite3.connect(old)) as plain:  # the copy itself stays as it was
        assert plain.execute("PRAGMA user_version").fetchone()[0] == old_version


@pytest.mark.parametrize(
    "name",
    [
        "../blitzave.db",
        "blitzave.db",
        "../../etc/passwd",
        "/etc/passwd",
        "backups/blitzave-removal-2026-11-30.db",
        "./blitzave-removal-2026-11-30.db",
        "blitzave-removal-2026-12-31.db",  # well-formed, but not there
        "",
    ],
)
def test_restore_refuses_any_name_that_isnt_a_listed_copy(tmp_path, monkeypatch, name):
    folder = live_folder(tmp_path, monkeypatch)
    make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])
    shutil.copy(folder / "blitzave.db", tmp_path / "outside.db")
    host.start(folder, SERVICE)
    before = whole_folder(folder)
    status, answer = ask("POST", "/api/data/restore", {"name": name})
    assert status == 404
    assert answer["detail"] == "There's no safety copy by that name."
    assert whole_folder(folder) == before


def test_a_damaged_copy_is_refused_and_nothing_changes(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    garbage = folder / "backups" / "blitzave-removal-2026-11-30.db"
    garbage.parent.mkdir()
    garbage.write_bytes(b"this is not a database" * 500)
    truncated = make_copy(folder, "blitzave-removal-2026-11-29.db", names=["Tea"] * 1)
    truncated.write_bytes(truncated.read_bytes()[: truncated.stat().st_size // 2])
    host.start(folder, SERVICE)
    before = whole_folder(folder)
    for name in (garbage.name, truncated.name):
        status, answer = ask("POST", "/api/data/restore", {"name": name})
        assert status == 409
        assert "damaged" in answer["detail"] and "Nothing was changed" in answer["detail"]
    assert whole_folder(folder) == before  # not even a safety copy of today's data


def test_a_copy_from_a_newer_blitzave_is_refused_and_nothing_changes(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    copy = make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])
    conn = sqlite3.connect(copy)
    conn.execute(f"PRAGMA user_version = {newest() + 1}")
    conn.close()
    host.start(folder, SERVICE)
    before = whole_folder(folder)
    status, answer = ask("POST", "/api/data/restore", {"name": copy.name})
    assert status == 409
    assert "newer BlitZave" in answer["detail"]
    assert whole_folder(folder) == before


def test_restore_and_delete_are_refused_while_a_sync_runs(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    copy = make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])
    host.start(folder, SERVICE)
    before = whole_folder(folder)
    assert jobs._sync_lock.acquire(blocking=False)
    try:
        status, answer = ask("POST", "/api/data/restore", {"name": copy.name})
        assert status == 409 and "sync is running" in answer["detail"]
        assert ask("POST", "/api/data/delete-all")[0] == 409
    finally:
        jobs._sync_lock.release()
    assert whole_folder(folder) == before
    assert not jobs.is_syncing()  # and the lock is free again after a refusal or a success
    assert ask("POST", "/api/data/restore", {"name": copy.name})[0] == 200
    assert not jobs.is_syncing()


def test_pruning_never_deletes_the_copy_being_restored(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    oldest = make_copy(
        folder, "blitzave-before-restore-2026-12-01-100000.db", names=["Oldest"], age=30
    )
    make_copy(folder, "blitzave-before-restore-2026-12-02-100000.db", names=["Middle"], age=20)
    make_copy(folder, "blitzave-before-restore-2026-12-03-100000.db", names=["Newest"], age=10)
    host.start(folder, SERVICE)
    assert ask("POST", "/api/data/restore", {"name": oldest.name})[0] == 200
    assert category_names() == ["Oldest"]
    kept = copy_names(folder, "before-restore")
    assert oldest.name in kept  # the one restored is still there
    assert len(kept) == 3  # three kept, as ever
    assert "blitzave-before-restore-2026-12-03-100000.db" in kept
    assert "blitzave-before-restore-2026-12-02-100000.db" not in kept  # the middle one made way


def test_restore_copies_are_pruned_to_the_last_three(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    for day in (1, 2, 3):
        make_copy(folder, f"blitzave-before-restore-2026-12-0{day}-100000.db", age=40 - day)
    other = make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])
    host.start(folder, SERVICE)
    assert ask("POST", "/api/data/restore", {"name": other.name})[0] == 200
    kept = copy_names(folder, "before-restore")
    assert len(kept) == 3
    assert "blitzave-before-restore-2026-12-01-100000.db" not in kept  # the oldest went
    assert other.exists()  # other kinds are left alone


def test_the_copies_before_a_new_version_and_before_a_restore_prune_apart(tmp_path):
    database = tmp_path / "blitzave.db"
    sqlite3.connect(database).close()
    backups = tmp_path / "backups"
    for day in (1, 2, 3):
        make_copy(tmp_path, f"blitzave-before-restore-2026-12-0{day}-100000.db", age=10 * day)
    for version in ("0.1.0", "0.2.0", "0.3.0"):
        make_copy(tmp_path, f"blitzave-before-{version}.db", age=500)
    backup.safety_copy_before_version(database, "0.4.0", backups)
    assert len(copy_names(tmp_path, "before-restore")) == 3  # untouched
    assert len([n for n in copy_names(tmp_path, "before-") if "restore" not in n]) == 3


# --- delete all -------------------------------------------------------------


def plant_cli_and_app_secrets(memory):
    for service in ("blitzave", SERVICE):
        memory[(service, simplefin.KEYRING_USERNAME)] = f"{service}-access-url"
        memory[(service, models.KEYRING_USERNAME)] = f"{service}-key"


@pytest.mark.parametrize("keychain_in_folder", [False, True])
def test_delete_all_empties_the_folder_and_the_apps_keychain_entries_only(
    tmp_path, monkeypatch, fake_keyring, keychain_in_folder
):
    folder = live_folder(tmp_path, monkeypatch)
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("not BlitZave's")
    make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])
    (folder / "settings.json").write_text('{"model": "x"}')
    (folder / ".window-state.json").write_text("{}")
    (folder / "traces").mkdir()
    (folder / "traces" / "today.jsonl").write_text("{}")
    host.start(folder, SERVICE, keychain_in_folder=keychain_in_folder)
    add_category("Tea")
    logging.getLogger("blitzave.test").warning("before the delete")
    assert (folder / "logs" / "blitzave.log").exists()
    assert (folder / "blitzave.db").exists() and (folder / "backups").is_dir()
    ring = keyring.get_keyring()
    for service in ("blitzave", SERVICE):
        ring.set_password(service, simplefin.KEYRING_USERNAME, f"{service}-access-url")
        ring.set_password(service, models.KEYRING_USERNAME, f"{service}-key")
    if keychain_in_folder:
        assert (folder / keychain.FILE_NAME).exists()
    cli_entries = {
        (s, u): v for (s, u), v in fake_keyring.items() if s == "blitzave"
    }  # in memory beside the file

    status, profile = ask("POST", "/api/data/delete-all")

    assert status == 200
    assert profile["name"] == "demo" and profile["live_available"] is False
    assert profile["in_app"] is True
    assert folder.is_dir()
    left = {p.name for p in folder.iterdir()}
    assert left <= {"demo", "logs"}  # the new first run's own files
    assert not (folder / "blitzave.db").exists()
    for gone in ("backups", "settings.json", ".window-state.json", "traces", keychain.FILE_NAME):
        assert not (folder / gone).exists()
    assert not list(folder.glob("blitzave.db-*"))
    assert simplefin.load_access_url() is None and not models.has_api_key()
    assert outside.read_text() == "not BlitZave's"
    if keychain_in_folder:
        # The CLI's entries were never in the folder's file; those in memory are untouched.
        assert {k: v for k, v in fake_keyring.items() if k[0] == "blitzave"} == cli_entries
    else:
        assert fake_keyring[("blitzave", simplefin.KEYRING_USERNAME)] == "blitzave-access-url"
        assert fake_keyring[("blitzave", models.KEYRING_USERNAME)] == "blitzave-key"
        assert not [k for k in fake_keyring if k[0] == SERVICE]
    assert ask("GET", "/api/home")[0] == 200  # the engine goes on, in the same folder


def test_the_clis_keychain_entries_are_never_touched(tmp_path, monkeypatch, fake_keyring):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, SERVICE)
    plant_cli_and_app_secrets(fake_keyring)
    assert ask("POST", "/api/data/delete-all")[0] == 200
    assert {k for k in fake_keyring if k[0] == SERVICE} == set()
    assert fake_keyring == {
        ("blitzave", simplefin.KEYRING_USERNAME): "blitzave-access-url",
        ("blitzave", models.KEYRING_USERNAME): "blitzave-key",
    }


def test_delete_all_refuses_under_the_clis_own_keychain_name(tmp_path, monkeypatch, fake_keyring):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, "blitzave")
    plant_cli_and_app_secrets(fake_keyring)
    before = whole_folder(folder)
    assert ask("POST", "/api/data/delete-all")[0] == 409
    assert whole_folder(folder) == before
    assert ("blitzave", models.KEYRING_USERNAME) in fake_keyring


@pytest.mark.parametrize("where", ["home", "home/BlitZave", "home/BlitZave/demo", "."])
def test_delete_all_never_empties_the_home_folder_or_the_clis(
    tmp_path, monkeypatch, fake_keyring, where
):
    # "Home" is a throwaway folder here, so a broken guard could only empty that.
    fake_home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    folder = tmp_path / where
    folder.mkdir(parents=True, exist_ok=True)
    fake_home.mkdir(exist_ok=True)
    (fake_home / "notes.txt").write_text("not BlitZave's")
    monkeypatch.setenv("BLITZAVE_HOME", str(folder))
    db.connect().close()
    host.start(folder, SERVICE)
    plant_cli_and_app_secrets(fake_keyring)
    before = whole_folder(tmp_path)
    assert ask("POST", "/api/data/delete-all")[0] == 409
    assert whole_folder(tmp_path) == before
    assert (SERVICE, simplefin.KEYRING_USERNAME) in fake_keyring


def test_delete_all_works_while_demo_is_showing_and_still_clears_lives_folder(
    tmp_path, monkeypatch
):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, SERVICE)
    assert ask("PUT", "/api/profile", {"name": "demo"})[1]["name"] == "demo"
    assert ask("POST", "/api/data/delete-all")[1]["name"] == "demo"
    assert not (folder / "blitzave.db").exists()
    assert os.environ["BLITZAVE_HOME"] == str(folder / "demo")  # Demo is showing, in its folder
    assert jobs.LIVE.home == folder


def test_the_error_log_works_after_delete_all(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    host.start(folder, SERVICE)
    logging.getLogger("blitzave.test").warning("before the delete")
    assert ask("POST", "/api/data/delete-all")[0] == 200
    logging.getLogger("blitzave.test").warning("after the delete")
    text = (folder / "logs" / "blitzave.log").read_text()
    assert "after the delete" in text and "before the delete" not in text
    host.stop()
    logging.getLogger("blitzave.test").warning("after stop")
    assert "after stop" not in (folder / "logs" / "blitzave.log").read_text()


def test_every_secret_the_code_keeps_is_in_the_delete_list():
    src = Path(__file__).parents[1] / "src" / "blitzave"
    named = {
        m.group(1)
        for path in src.rglob("*.py")
        for m in re.finditer(r'^KEYRING_USERNAME = "([^"]+)"', path.read_text(), re.MULTILINE)
    }
    from blitzave import your_data

    assert named and named == set(your_data.KEYCHAIN_USERNAMES)


# --- the profile, and the command line --------------------------------------


def test_the_profile_says_whether_it_is_the_app(tmp_path):
    host.start(tmp_path / "app", SERVICE)
    assert ask("GET", "/api/profile")[1]["in_app"] is True
    host.stop()
    with TestClient(create_app(), base_url="http://127.0.0.1:8742") as cli:
        assert cli.get("/api/profile").json()["in_app"] is False


def test_on_the_command_line_the_routes_answer_409_and_change_nothing(tmp_path, monkeypatch):
    folder = live_folder(tmp_path, monkeypatch)
    copy = make_copy(folder, "blitzave-removal-2026-11-30.db", names=["Tea"])
    before = whole_folder(folder)
    cli = TestClient(create_app(), base_url="http://127.0.0.1:8742")
    assert cli.get("/api/data/backups").status_code == 409
    assert cli.post("/api/data/restore", json={"name": copy.name}).status_code == 409
    assert cli.post("/api/data/delete-all").status_code == 409
    assert whole_folder(folder) == before
