"""Money stays off the rest of the disk (DESIGN-app.md, engine change 9):
SQLite's scratch space stays in memory, no browser or web view keeps an API
answer, and every file BlitZave makes in its folder is the user's alone."""

import json
import os
import sqlite3
import stat
import sys
from datetime import date

import keyring
import pytest
from fastapi.testclient import TestClient

from blitzave import backup, host, jobs, keychain
from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.demo import MemoryKeyring
from blitzave.store import db, settings

SERVICE = "io.example.blitzave"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as c:
        yield c


def test_every_api_answer_is_no_store(client, monkeypatch):
    def broken():
        raise RuntimeError("a bug")

    monkeypatch.setattr(jobs, "update_status", broken)
    quiet = TestClient(client.app, base_url=URL, raise_server_exceptions=False)
    answers = [
        client.get("/api/profile"),
        client.get("/api/home"),
        client.post("/api/categories", json={"name": "Coffee", "kind": "expense"}),
        client.get("/api/no-such-thing"),  # 404
        client.post("/api/categories", json={}),  # 422
        client.get("/api/export"),  # the download
        quiet.get("/api/updates"),  # 500
    ]
    assert [a.status_code for a in answers] == [200, 200, 201, 404, 422, 200, 500]
    for answer in answers:
        assert answer.headers["cache-control"] == "no-store", answer.request.url


def test_pages_and_files_keep_revalidating_instead(client):
    for path in ("/", "/js/main.js"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "no-cache", path


def test_sqlite_keeps_its_scratch_in_memory(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    conn = db.connect()
    try:
        assert conn.execute("PRAGMA temp_store").fetchone()[0] == 2  # MEMORY
    finally:
        conn.close()


@pytest.fixture
def as_it_was(monkeypatch):
    monkeypatch.setattr(keychain, "SERVICE", keychain.SERVICE)
    ring = keyring.get_keyring()
    umask = os.umask(0o022)
    keyring.set_keyring(MemoryKeyring({}))
    yield
    host.stop()
    keyring.set_keyring(ring)
    os.umask(umask)


@pytest.mark.skipif(sys.platform == "win32", reason="no mode bits on Windows")
def test_every_file_the_engine_makes_is_the_users_alone(tmp_path, as_it_was):
    # The process's umask was permissive (0o022, set by the fixture) before start.
    folder = tmp_path / "BlitZave"
    host.start(folder, SERVICE, keychain_in_folder=True)
    body = json.dumps({"name": "Tea", "kind": "expense"}).encode()
    answer = host.handle(
        "POST", "blitzave://localhost/api/categories", [("content-type", "application/json")], body
    )
    assert answer[0] == 201
    conn = db.connect()  # live copies: the snapshots every kind of change takes
    try:
        before = sqlite3.connect(folder / "blitzave.db")  # as migrate() does, before it locks down
        backup.snapshot_before_migration(before, 1, folder / "backups", date(2026, 1, 1))
        before.close()
        backup.snapshot_before_removal(conn, folder / "backups", date(2026, 1, 1))
    finally:
        conn.close()
    settings.update(folder, {"goose": {"model": "x"}})
    keyring.get_keyring().set_password(SERVICE, "user", "secret")

    found = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*")}
    # The test is only worth something if the engine made all these.
    assert {"blitzave.db", "backups", "settings.json", keychain.FILE_NAME} <= set(found)
    assert any(name.startswith("backups/") for name in found)
    modes = {name: stat.S_IMODE(path.stat().st_mode) for name, path in found.items()}
    modes["."] = stat.S_IMODE(folder.stat().st_mode)
    wrong = {
        name: oct(mode)
        for name, mode in modes.items()
        if mode != (0o700 if (folder / name).is_dir() else 0o600)
    }
    assert not wrong
