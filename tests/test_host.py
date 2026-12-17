"""host.py: the engine inside the app, answering blitzave:// requests with no
server and no port (DESIGN-app.md, engine change 1). The routes themselves
are tested through the CLI's app; these check what host.py adds: opening a
folder, carrying each request in and its answer out, and stopping."""

import json
import logging
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import keyring
import pytest

from blitzave import host, jobs
from blitzave.demo import MemoryKeyring
from blitzave.store import db


@pytest.fixture(autouse=True)
def as_it_was():
    """start() changes the whole process: the keychain backend and the
    umask (conftest puts back BLITZAVE_HOME and the profile). A keychain in
    memory, so no test reaches the real one, and everything back after."""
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
    host.start(tmp_path)
    status, _, answer = ask("GET", "/api/profile")
    assert status == 200
    assert json.loads(answer)["name"] == "demo"
    assert ask("GET", "/api/home")[0] == 200


def test_a_folder_with_data_opens_it_never_the_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    db.connect().close()  # an install that already has a database
    host.start(tmp_path)
    assert json.loads(ask("GET", "/api/profile")[2])["name"] == "live"
    assert jobs.PROFILE is jobs.LIVE


def test_pages_come_with_the_page_rules(tmp_path):
    host.start(tmp_path)
    status, headers, page = ask("GET", "/")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert "default-src 'self'" in headers["content-security-policy"]
    assert b"<html" in page


def test_a_query_string_reaches_the_api(tmp_path):
    host.start(tmp_path)
    answer = json.loads(ask("GET", "/api/transactions?limit=2&sort=amount")[2])
    assert answer["limit"] == 2
    assert len(answer["transactions"]) == 2


def test_a_write_and_its_body_arrive_whole(tmp_path):
    host.start(tmp_path)
    body = json.dumps({"name": "Tea and café", "kind": "expense"}).encode()
    status, _, answer = ask("POST", "/api/categories", body, [("content-type", "application/json")])
    assert status == 201
    assert json.loads(answer)["name"] == "Tea and café"
    names = [c["name"] for c in json.loads(ask("GET", "/api/categories")[2])]
    assert "Tea and café" in names


def test_an_export_downloads_and_imports_whole(tmp_path):
    # The two requests least like the rest: a download with its file name,
    # and a whole export sent back in one body, into a new folder.
    host.start(tmp_path / "old-laptop")
    status, headers, exported = ask("GET", "/api/export")
    assert status == 200
    assert headers["content-disposition"].startswith('attachment; filename="blitzave-export-')
    host.stop()

    host.start(tmp_path / "new-laptop")
    json_body = [("content-type", "application/json")]
    status, _, answer = ask("POST", "/api/import", exported, json_body)
    assert status == 200
    assert json.loads(answer)["imported"]["transactions"] > 0
    assert json.loads(ask("GET", "/api/export")[2]) == json.loads(exported)


def test_a_host_the_engine_doesnt_know_is_refused(tmp_path):
    host.start(tmp_path)
    assert ask("GET", "/api/health", headers=[("host", "evil.example")])[0] == 400


def test_an_error_in_a_route_is_a_500_and_the_engine_keeps_going(tmp_path, monkeypatch, caplog):
    host.start(tmp_path)

    def broken():
        raise RuntimeError("a bug")

    monkeypatch.setattr(jobs, "update_status", broken)
    with caplog.at_level(logging.ERROR, logger="blitzave.host"):
        assert ask("GET", "/api/updates")[0] == 500
    assert "GET /api/updates failed" in caplog.text
    assert ask("GET", "/api/health")[0] == 200


def test_many_requests_at_once_from_many_threads(tmp_path):
    host.start(tmp_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        answers = list(pool.map(lambda _: ask("GET", "/api/home")[0], range(32)))
    assert answers == [200] * 32


def test_stop_ends_the_engine_and_nothing_answers_after(tmp_path):
    host.start(tmp_path)
    host.stop()
    assert "blitzave-engine" not in [t.name for t in threading.enumerate()]
    with pytest.raises(RuntimeError, match="isn't started"):
        ask("GET", "/api/health")


def test_the_app_loads_no_web_server():
    # In a new Python: this one has uvicorn already, from the CLI's tests.
    code = "import sys, blitzave.host; sys.exit('uvicorn' in sys.modules)"
    subprocess.run([sys.executable, "-c", code], check=True)
