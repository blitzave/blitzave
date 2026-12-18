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
import pytest

from blitzave import host, jobs, keychain
from blitzave.api import app as api_app
from blitzave.demo import MemoryKeyring
from blitzave.sources import models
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
