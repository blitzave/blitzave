"""host.py: the engine inside the app, answering blitzave:// requests with no
server and no port (DESIGN-app.md, engine change 1). The routes themselves
are tested through the CLI's app; these check what host.py adds: opening a
folder, carrying each request in and its answer out, and stopping."""

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import keyring
import keyring.errors
import pytest

from blitzave import host, jobs, keychain
from blitzave.api import app as api_app
from blitzave.demo import MemoryKeyring
from blitzave.sources import models, simplefin
from blitzave.store import db

SERVICE = "io.example.blitzave"


@pytest.fixture(autouse=True)
def as_it_was(monkeypatch):
    """start() changes the whole process: the keychain backend, the name
    secrets are filed under, and the umask (conftest puts back BLITZAVE_HOME
    and the profile). A keychain in memory, so no test reaches the real one,
    and everything back after."""
    monkeypatch.setattr(keychain, "SERVICE", keychain.SERVICE)
    ring = keyring.get_keyring()
    umask = os.umask(0o022)
    os.umask(umask)
    keyring.set_keyring(MemoryKeyring({}))
    yield
    host.stop()
    keyring.set_keyring(ring)
    os.umask(umask)


def ask(method, path, body=b"", headers=()):
    status, out, answer = host.handle(method, f"blitzave://localhost{path}", list(headers), body)
    return status, dict(out), answer


def test_a_new_folder_opens_on_the_made_up_household(tmp_path):
    host.start(tmp_path, SERVICE)
    status, _, answer = ask("GET", "/api/profile")
    assert status == 200
    assert json.loads(answer)["name"] == "demo"
    assert ask("GET", "/api/home")[0] == 200


def test_a_folder_with_data_opens_it_never_the_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    db.connect().close()  # an install that already has a database
    host.start(tmp_path, SERVICE)
    assert json.loads(ask("GET", "/api/profile")[2])["name"] == "live"
    assert jobs.PROFILE is jobs.LIVE


def test_pages_come_with_the_page_rules(tmp_path):
    host.start(tmp_path, SERVICE)
    status, headers, page = ask("GET", "/")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert "default-src 'self'" in headers["content-security-policy"]
    assert b"<html" in page


def test_a_query_string_reaches_the_api(tmp_path):
    host.start(tmp_path, SERVICE)
    answer = json.loads(ask("GET", "/api/transactions?limit=2&sort=amount")[2])
    assert answer["limit"] == 2
    assert len(answer["transactions"]) == 2


def test_a_write_and_its_body_arrive_whole(tmp_path):
    host.start(tmp_path, SERVICE)
    body = json.dumps({"name": "Tea and café", "kind": "expense"}).encode()
    status, _, answer = ask("POST", "/api/categories", body, [("content-type", "application/json")])
    assert status == 201
    assert json.loads(answer)["name"] == "Tea and café"
    names = [c["name"] for c in json.loads(ask("GET", "/api/categories")[2])]
    assert "Tea and café" in names


def test_an_export_downloads_and_imports_whole(tmp_path):
    # The two requests least like the rest: a download with its file name,
    # and a whole export sent back in one body, into a new folder.
    host.start(tmp_path / "old-laptop", SERVICE)
    status, headers, exported = ask("GET", "/api/export")
    assert status == 200
    assert headers["content-disposition"].startswith('attachment; filename="blitzave-export-')
    host.stop()

    host.start(tmp_path / "new-laptop", SERVICE)
    json_body = [("content-type", "application/json")]
    status, _, answer = ask("POST", "/api/import", exported, json_body)
    assert status == 200
    assert json.loads(answer)["imported"]["transactions"] > 0
    assert json.loads(ask("GET", "/api/export")[2]) == json.loads(exported)


def test_a_host_the_engine_doesnt_know_is_refused(tmp_path):
    host.start(tmp_path, SERVICE)
    assert ask("GET", "/api/health", headers=[("host", "evil.example")])[0] == 400


def test_an_error_in_a_route_is_a_500_and_the_engine_keeps_going(tmp_path, monkeypatch, caplog):
    host.start(tmp_path, SERVICE)

    def broken():
        raise RuntimeError("a bug")

    monkeypatch.setattr(jobs, "update_status", broken)
    with caplog.at_level(logging.ERROR, logger="blitzave.host"):
        assert ask("GET", "/api/updates")[0] == 500
    assert "GET /api/updates failed" in caplog.text
    assert ask("GET", "/api/health")[0] == 200


def test_many_requests_at_once_from_many_threads(tmp_path):
    host.start(tmp_path, SERVICE)
    with ThreadPoolExecutor(max_workers=8) as pool:
        answers = list(pool.map(lambda _: ask("GET", "/api/home")[0], range(32)))
    assert answers == [200] * 32


def test_stop_ends_the_engine_and_nothing_answers_after(tmp_path):
    host.start(tmp_path, SERVICE)
    host.stop()
    assert "blitzave-engine" not in [t.name for t in threading.enumerate()]
    with pytest.raises(RuntimeError, match="isn't started"):
        ask("GET", "/api/health")


def test_the_app_loads_no_web_server():
    # In a new Python: this one has uvicorn already, from the CLI's tests.
    code = "import sys, blitzave.host; sys.exit('uvicorn' in sys.modules)"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_secrets_are_filed_under_the_name_start_was_given(tmp_path, fake_keyring):
    host.start(tmp_path, SERVICE)
    models.save_api_key("sk-test")  # the engine's own path to a secret
    assert fake_keyring == {(SERVICE, models.KEYRING_USERNAME): "sk-test"}
    assert not any(service == "blitzave" for service, _ in fake_keyring)


def test_keychain_in_folder_keeps_secrets_in_the_folders_file(tmp_path):
    ring = keyring.get_keyring()  # the test's own, in memory
    host.start(tmp_path, SERVICE, keychain_in_folder=True)
    backend = keyring.get_keyring()
    assert backend is not ring
    backend.set_password(SERVICE, "user", "secret")
    assert json.loads((tmp_path / keychain.FILE_NAME).read_text()) == {SERVICE: {"user": "secret"}}
    assert ring.get_password(SERVICE, "user") is None


def test_secrets_are_every_one_the_app_saved_and_nobody_elses(tmp_path, fake_keyring):
    host.start(tmp_path, SERVICE)
    assert host.secrets() == []
    fake_keyring[("blitzave", simplefin.KEYRING_USERNAME)] = "the command line's"
    fake_keyring[(SERVICE, simplefin.KEYRING_USERNAME)] = "https://made-up"
    models.save_api_key("sk-test")
    assert host.secrets() == [
        (simplefin.KEYRING_USERNAME, "https://made-up"),
        (models.KEYRING_USERNAME, "sk-test"),
    ]


def test_a_secret_that_cant_be_read_is_left_out(tmp_path, fake_keyring, monkeypatch):
    host.start(tmp_path, SERVICE)
    models.save_api_key("sk-test")
    read = keyring.get_password

    def refuses_the_bank(service, name):
        if name == simplefin.KEYRING_USERNAME:
            raise keyring.errors.KeyringLocked("not without asking")
        return read(service, name)

    monkeypatch.setattr(keyring, "get_password", refuses_the_bank)
    assert host.secrets() == [(models.KEYRING_USERNAME, "sk-test")]


def test_secrets_in_the_folders_file_need_no_passing_on(tmp_path):
    host.start(tmp_path, SERVICE, keychain_in_folder=True)
    models.save_api_key("sk-test")
    assert host.secrets() == []


def test_the_app_has_its_own_update_rule(tmp_path):
    host.start(tmp_path, SERVICE)
    assert json.loads(ask("GET", "/api/updates")[2])["handled_by_app"] is True
    body = json.dumps({"enabled": True}).encode()
    status, _, _ = ask("PUT", "/api/updates", body, [("content-type", "application/json")])
    assert status == 409


@pytest.mark.parametrize(
    ("url", "origin", "status"),
    [
        ("blitzave://localhost/api/categories", "blitzave://localhost", 201),
        ("http://blitzave.localhost/api/categories", "http://blitzave.localhost", 201),
        ("blitzave://localhost/api/categories", "https://evil.example", 403),
    ],
)
def test_a_write_from_the_apps_window_goes_through_and_no_other(tmp_path, url, origin, status):
    host.start(tmp_path, SERVICE)
    body = json.dumps({"name": "Tea", "kind": "expense"}).encode()
    headers = [("content-type", "application/json"), ("origin", origin)]
    assert host.handle("POST", url, headers, body)[0] == status


def test_a_second_start_is_refused_and_the_first_engine_goes_on(tmp_path):
    host.start(tmp_path / "first", SERVICE)
    with pytest.raises(RuntimeError, match="already started"):
        host.start(tmp_path / "second", SERVICE)
    assert ask("GET", "/api/health")[0] == 200


def test_a_failed_startup_leaves_nothing_running_and_a_later_start_works(tmp_path, monkeypatch):
    real = api_app.users.get_or_create_user
    failed = []

    def fails_once_in_the_apps_startup(*args, **kwargs):
        # Only on the engine's own thread: jobs.start() calls it too, before.
        if threading.current_thread().name == "blitzave-engine" and not failed:
            failed.append(1)
            raise RuntimeError("no startup today")
        return real(*args, **kwargs)

    monkeypatch.setattr(api_app.users, "get_or_create_user", fails_once_in_the_apps_startup)
    with pytest.raises(RuntimeError, match="no startup today"):
        host.start(tmp_path, SERVICE)
    assert "blitzave-engine" not in [t.name for t in threading.enumerate()]
    with pytest.raises(RuntimeError, match="isn't started"):
        ask("GET", "/api/health")
    host.start(tmp_path, SERVICE)
    assert ask("GET", "/api/health")[0] == 200


def newest_version():
    return max(int(m.name.split("_", 1)[0]) for m in db.MIGRATIONS_DIR.glob("*.sql"))


def whole_folder(folder):
    """Every file and folder under `folder`, with a hash of each file."""
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        if p.is_file()
        else None
        for p in sorted(folder.rglob("*"))
    }


def live_database(folder, monkeypatch):
    """A real Live database made by the engine, closed cleanly."""
    monkeypatch.setenv("BLITZAVE_HOME", str(folder))
    db.connect().close()
    return folder / "blitzave.db"


def set_version(database, version):
    conn = sqlite3.connect(database)
    conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
    conn.close()


def test_newer_data_is_refused_and_not_one_byte_changes(tmp_path, monkeypatch):
    database = live_database(tmp_path, monkeypatch)
    set_version(database, newest_version() + 1)
    assert not (tmp_path / "blitzave.db-wal").exists()  # closed cleanly
    before = whole_folder(tmp_path)
    with pytest.raises(host.NewerData) as refused:
        host.start(tmp_path, SERVICE, keychain_in_folder=True)
    assert refused.value.data_version == newest_version() + 1
    assert refused.value.engine_version == newest_version()
    assert str(newest_version() + 1) in str(refused.value)
    assert whole_folder(tmp_path) == before
    with pytest.raises(RuntimeError, match="isn't started"):
        ask("GET", "/api/health")


def test_newer_data_left_in_a_wal_is_still_refused_and_untouched(tmp_path, monkeypatch):
    # The newer app migrated, then crashed: its version is in the -wal only.
    database = live_database(tmp_path, monkeypatch)
    conn = sqlite3.connect(database)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA wal_autocheckpoint = 0")
    conn.execute(f"PRAGMA user_version = {newest_version() + 1}")
    conn.commit()
    crashed = tmp_path.parent / (tmp_path.name + "-crashed")
    crashed.mkdir()
    for name in ("blitzave.db", "blitzave.db-wal", "blitzave.db-shm"):
        if (tmp_path / name).exists():
            shutil.copy(tmp_path / name, crashed / name)
    conn.close()
    shutil.rmtree(tmp_path)
    crashed.rename(tmp_path)
    assert (tmp_path / "blitzave.db-wal").stat().st_size > 0
    with sqlite3.connect(f"file:{tmp_path / 'blitzave.db'}?immutable=1", uri=True) as plain:
        assert plain.execute("PRAGMA user_version").fetchone()[0] <= newest_version()
    before = whole_folder(tmp_path)
    copied_to = []
    real_copy = shutil.copy
    monkeypatch.setattr(
        shutil, "copy", lambda src, dst: copied_to.append(dst) or real_copy(src, dst)
    )
    with pytest.raises(host.NewerData) as refused:
        host.start(tmp_path, SERVICE, keychain_in_folder=True)
    assert refused.value.data_version == newest_version() + 1
    assert whole_folder(tmp_path) == before
    # The copy it reads is made inside the data folder, never the system's temp folder.
    assert copied_to and all(Path(dst).is_relative_to(tmp_path) for dst in copied_to)


def test_a_refused_start_can_be_tried_again_once_the_data_is_fine(tmp_path, monkeypatch):
    database = live_database(tmp_path, monkeypatch)
    set_version(database, newest_version() + 1)
    with pytest.raises(host.NewerData):
        host.start(tmp_path, SERVICE)
    set_version(database, newest_version())
    host.start(tmp_path, SERVICE)
    assert ask("GET", "/api/health")[0] == 200


def test_data_at_this_engines_own_version_opens_normally(tmp_path, monkeypatch):
    database = live_database(tmp_path, monkeypatch)
    set_version(database, newest_version())
    host.start(tmp_path, SERVICE)
    assert json.loads(ask("GET", "/api/profile")[2])["name"] == "live"


def test_a_folder_with_no_database_is_a_first_run(tmp_path):
    host.start(tmp_path / "not-made-yet", SERVICE)
    assert ask("GET", "/api/health")[0] == 200


# The app's safety copy before a new version first opens the data
# (DESIGN-app.md, engine change 8).

UPGRADES = Path(__file__).parent / "upgrades"


def as_version(monkeypatch, version):
    monkeypatch.setattr(host.metadata, "version", lambda name: version)


def old_database(folder, release="v0.1.0"):
    """A database as that release left it, in `folder`."""
    folder.mkdir(exist_ok=True)
    old = sqlite3.connect(folder / "blitzave.db")
    old.executescript((UPGRADES / f"{release}.sql").read_text())
    old.close()
    return folder / "blitzave.db"


def facts(database):
    conn = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY 1")
            if not r[0].startswith("sqlite_")
        ]
        return conn.execute("PRAGMA user_version").fetchone()[0], {
            t: conn.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in tables
        }
    finally:
        conn.close()


def copies(folder):
    return sorted(p.name for p in (folder / "backups").glob("blitzave-before-*"))


def test_an_older_database_is_copied_as_it_was_before_it_is_migrated(tmp_path, monkeypatch):
    as_version(monkeypatch, "1.0.0")
    database = old_database(tmp_path)
    before = facts(database)
    host.start(tmp_path, SERVICE)
    copy = tmp_path / "backups" / "blitzave-before-1.0.0.db"
    assert facts(copy) == before
    assert facts(database)[0] > before[0]  # and the live one moved on


def test_a_copy_includes_what_a_leftover_wal_holds(tmp_path, monkeypatch):
    as_version(monkeypatch, "1.0.0")
    database = old_database(tmp_path)
    conn = sqlite3.connect(database)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("CREATE TABLE only_in_wal (x)")
    conn.execute("INSERT INTO only_in_wal VALUES (42)")
    conn.commit()
    keep_open = conn  # no checkpoint: the row is in the -wal alone
    assert database.with_name("blitzave.db-wal").stat().st_size > 0
    host.start(tmp_path, SERVICE)
    keep_open.close()
    copy = tmp_path / "backups" / "blitzave-before-1.0.0.db"
    assert facts(copy)[1]["only_in_wal"] == [(42,)]


def test_a_second_start_by_the_same_version_makes_no_new_copy(tmp_path, monkeypatch):
    as_version(monkeypatch, "1.0.0")
    old_database(tmp_path)
    host.start(tmp_path, SERVICE)
    copy = tmp_path / "backups" / "blitzave-before-1.0.0.db"
    first = (copy.read_bytes(), copy.stat().st_mtime_ns)
    host.stop()
    host.start(tmp_path, SERVICE)
    assert (copy.read_bytes(), copy.stat().st_mtime_ns) == first
    assert copies(tmp_path) == ["blitzave-before-1.0.0.db"]


def test_a_different_version_makes_another_copy(tmp_path, monkeypatch):
    old_database(tmp_path)
    as_version(monkeypatch, "1.0.0")
    host.start(tmp_path, SERVICE)
    host.stop()
    as_version(monkeypatch, "1.1.0")
    host.start(tmp_path, SERVICE)
    assert copies(tmp_path) == ["blitzave-before-1.0.0.db", "blitzave-before-1.1.0.db"]
    assert (
        facts(tmp_path / "backups" / "blitzave-before-1.1.0.db")[0]
        == facts(tmp_path / "blitzave.db")[0]
    )  # the newer copy holds the layout the first version left


def test_only_the_last_three_copies_are_kept_in_the_order_they_were_made(tmp_path, monkeypatch):
    old_database(tmp_path)
    backups = tmp_path / "backups"
    backups.mkdir()
    snapshots = ["blitzave-v001-2026-01-01.db", "blitzave-removal-2026-01-01.db"]
    for name in snapshots:
        (backups / name).write_bytes(b"cli")
    # As text 0.10.0 sorts before 0.9.0, so a prune by name goes wrong here.
    for version in ["0.9.0", "0.10.0", "0.11.0", "0.12.0"]:
        as_version(monkeypatch, version)
        host.start(tmp_path, SERVICE)
        host.stop()
        assert (backups / f"blitzave-before-{version}.db").exists()  # the newest stays
    assert copies(tmp_path) == [f"blitzave-before-0.{n}.0.db" for n in (10, 11, 12)]
    for name in snapshots:
        assert (backups / name).read_bytes() == b"cli"


def test_a_failed_copy_means_the_data_is_not_opened(tmp_path, monkeypatch):
    as_version(monkeypatch, "1.0.0")
    database = old_database(tmp_path)
    before = database.read_bytes()

    def breaks(self, target):  # the copy is written whole, then can't be put in place
        raise OSError("disk full")

    rename = Path.rename
    monkeypatch.setattr(Path, "rename", breaks)
    with pytest.raises(OSError, match="disk full"):
        host.start(tmp_path, SERVICE)
    assert database.read_bytes() == before
    assert not database.with_name("blitzave.db-wal").exists()
    assert list((tmp_path / "backups").iterdir()) == []
    with pytest.raises(RuntimeError):
        host.handle("GET", "blitzave://localhost/api/home", [], b"")
    monkeypatch.setattr(Path, "rename", rename)  # not undo(): it would also undo the fixture's
    host.start(tmp_path, SERVICE)  # and it can be tried again
    assert copies(tmp_path) == ["blitzave-before-1.0.0.db"]


def test_a_backups_folder_that_cannot_be_written_means_the_data_is_not_opened(
    tmp_path, monkeypatch
):
    as_version(monkeypatch, "1.0.0")
    database = old_database(tmp_path)
    before = database.read_bytes()
    backups = tmp_path / "backups"
    backups.mkdir()
    backups.chmod(0o500)
    try:
        if os.access(backups, os.W_OK):
            pytest.skip("this account can write anywhere")
        with pytest.raises(sqlite3.OperationalError):
            host.start(tmp_path, SERVICE)
    finally:
        backups.chmod(0o700)
    assert database.read_bytes() == before
    assert list(backups.iterdir()) == []
    with pytest.raises(RuntimeError):
        host.handle("GET", "blitzave://localhost/api/home", [], b"")


def test_a_first_run_and_a_folder_with_only_demo_make_no_copy(tmp_path, monkeypatch):
    as_version(monkeypatch, "1.0.0")
    host.start(tmp_path, SERVICE)
    assert not (tmp_path / "backups").exists()
    host.stop()
    assert (tmp_path / "demo").exists() and not (tmp_path / "blitzave.db").exists()
    host.start(tmp_path, SERVICE)  # Demo again, now with its folder in place
    assert not (tmp_path / "backups").exists()
