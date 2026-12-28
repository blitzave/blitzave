"""A dropped, revoked or unpaid SimpleFIN connection: BlitZave notices, says so
calmly, and a new token puts it right without touching anything else. All data
is made up, in the shape of the real fixture."""

import base64
import json
from pathlib import Path

import httpx
import keyring
import pytest
from fastapi.testclient import TestClient
from keyring.errors import KeyringLocked

from blitzave import assistant, jobs, keychain
from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.sources import simplefin
from blitzave.store import db
from blitzave.words import sync as words

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "simplefin_accounts.json").read_text()
)
TOKEN = base64.b64encode(b"https://bridge.simplefin.org/claim/abc").decode()
OLD_URL = "https://old:secret@bridge.simplefin.org/simplefin"
NEW_URL = "https://new:secret@bridge.simplefin.org/simplefin"
LOST = "BlitZave isn't linked to SimpleFIN right now. Everything you had is still here."


@pytest.fixture
def claims(monkeypatch):
    """SimpleFIN hands out OLD_URL for the first token and NEW_URL after that.
    The list holds every claim made, since a token works only once."""
    made = []

    def post(url, **_):
        made.append(url)
        return httpx.Response(200, text=OLD_URL if len(made) == 1 else NEW_URL)

    monkeypatch.setattr(httpx, "post", post)
    return made


@pytest.fixture
def client(tmp_path, monkeypatch, claims):
    """Connected and synced once, so there's something to lose."""
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as c:
        assert _connect(c).status_code == 200
        _bank_answers(monkeypatch, 200, FIXTURE)
        assert c.post("/api/sync").status_code == 200
        yield c


def _connect(client):
    return client.post("/api/connect", json={"setup_token": TOKEN})


def _bank_answers(monkeypatch, status, payload=None):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(status, json=payload or {}))


def _drop_token(fake_keyring):
    del fake_keyring[(keychain.SERVICE, simplefin.KEYRING_USERNAME)]


def _problem(client):
    """(what GET /connect says, what Home says)"""
    home = client.get("/api/home").json()
    return client.get("/api/connect").json()["problem"], home["connection_problem"]


def _rows():
    conn = db.connect()
    try:
        return [
            conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("accounts", "transactions", "balances")
        ]
    finally:
        conn.close()


def test_a_working_connection_has_no_problem(client):
    assert _problem(client) == (None, None)
    assert client.get("/api/home").json()["sync_note"] is None


@pytest.mark.parametrize(
    ("status", "problem", "reason", "line"),
    [
        (403, "revoked", "BlitZave isn't linked to SimpleFIN right now", LOST),
        (
            402,
            "payment",
            "SimpleFIN is waiting on a payment",
            (
                "SimpleFIN is waiting on a payment, so nothing new is coming in. "
                "Everything you had is still here."
            ),
        ),
    ],
)
def test_a_refused_sync_is_remembered_until_one_goes_through(
    client, monkeypatch, status, problem, reason, line
):
    _bank_answers(monkeypatch, status)
    refused = client.post("/api/sync")
    assert refused.status_code == 400
    assert refused.json() == {"detail": reason, "problem": problem}
    assert _problem(client) == (problem, problem)
    assert client.get("/api/home").json()["sync_note"] == line

    _bank_answers(monkeypatch, 200, FIXTURE)
    assert client.post("/api/sync").status_code == 200
    assert _problem(client) == (None, None)
    assert client.get("/api/home").json()["sync_note"] is None


def test_the_startup_sync_notices_with_nobody_pressing_sync(client, monkeypatch):
    _bank_answers(monkeypatch, 403)
    with TestClient(create_app(), base_url=URL) as reopened:
        assert _problem(reopened) == ("revoked", "revoked")


def test_being_offline_says_nothing_new_about_the_connection(client, monkeypatch):
    def offline(*a, **k):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(httpx, "get", offline)
    refused = client.post("/api/sync")
    assert (refused.status_code, refused.json()["problem"]) == (400, None)
    assert _problem(client) == (None, None)

    _bank_answers(monkeypatch, 403)
    client.post("/api/sync")
    monkeypatch.setattr(httpx, "get", offline)
    client.post("/api/sync")
    assert _problem(client) == ("revoked", "revoked")  # still what was last known


def test_a_dropped_token_is_a_problem_and_not_a_first_run(client, fake_keyring):
    _drop_token(fake_keyring)
    # Before any sync has met it: the page asks this first, to choose Home or setup.
    status = client.get("/api/connect").json()
    assert (status["connected"], status["problem"]) == (False, "missing")

    assert client.post("/api/sync").status_code == 400
    assert _problem(client) == ("missing", "missing")
    assert client.get("/api/home").json()["sync_note"] == LOST


def test_a_token_that_comes_back_is_no_longer_missing(client, fake_keyring):
    _drop_token(fake_keyring)
    client.post("/api/sync")
    simplefin.store_access_url(OLD_URL)
    assert client.get("/api/connect").json()["problem"] is None


def test_someone_who_never_connected_has_not_lost_anything(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    with TestClient(create_app(), base_url=URL) as client:
        assert client.post("/api/sync").status_code == 400
        assert _problem(client) == (None, None)
        assert client.get("/api/home").json()["sync_note"] is None


def test_home_never_asks_the_keychain(client, monkeypatch):
    # macOS can prompt on every read, and Home is opened all day.
    def asked(*_):
        raise AssertionError("Home read the keychain")

    monkeypatch.setattr(keyring, "get_password", asked)
    assert client.get("/api/home").status_code == 200


def test_reconnecting_replaces_the_token_and_keeps_everything_else(client, monkeypatch):
    before = _rows()
    _bank_answers(monkeypatch, 403)
    client.post("/api/sync")

    assert _connect(client).status_code == 200
    assert simplefin.load_access_url() == NEW_URL
    assert _problem(client) == (None, None)  # at once, before the next sync

    _bank_answers(monkeypatch, 200, FIXTURE)
    assert client.post("/api/sync").status_code == 200
    assert _rows() == before


def test_a_refused_token_leaves_the_old_connection_working(client, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(403, text="forbidden"))
    assert _connect(client).status_code == 400
    assert simplefin.load_access_url() == OLD_URL
    assert client.post("/api/sync").status_code == 200


def test_a_token_is_not_spent_while_a_sync_runs(client, claims):
    with jobs.no_sync_meanwhile():
        assert _connect(client).status_code == 409
    assert len(claims) == 1  # only the fixture's own
    assert _connect(client).status_code == 200  # the same token still works


def test_no_sync_starts_while_a_token_is_claimed(client, monkeypatch):
    # One on the old connection would fail late and record a problem already fixed.
    running = []

    def post(*a, **k):
        running.append(jobs.is_syncing())
        return httpx.Response(200, text=NEW_URL)

    monkeypatch.setattr(httpx, "post", post)
    assert _connect(client).status_code == 200
    assert running == [True]
    assert not jobs.is_syncing()


@pytest.mark.parametrize("error", [KeyringLocked("store: login"), OSError("/Users/me full")])
def test_a_keychain_that_will_not_save_says_so_plainly(client, monkeypatch, error):
    def refuse(*_):
        raise error

    monkeypatch.setattr(keyring, "set_password", refuse)
    response = _connect(client)
    assert response.status_code == 400
    assert "make a new one at SimpleFIN" in response.json()["detail"]
    assert str(error) not in response.text
    assert "secret" not in response.text
    assert not jobs.is_syncing()  # the next try isn't locked out


def test_an_import_does_not_bring_another_devices_problem(client, monkeypatch, tmp_path):
    _bank_answers(monkeypatch, 403)
    client.post("/api/sync")
    document = client.get("/api/export").json()

    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path / "new-laptop"))
    with TestClient(create_app(), base_url=URL) as fresh:
        assert fresh.post("/api/import", json=document).status_code == 200
        assert fresh.get("/api/home").json()["connection_problem"] is None


@pytest.mark.parametrize("problem", ["missing", "revoked", "payment"])
def test_the_words_are_an_allys(problem):
    said = f"{words.connection_line(problem)} {words.connection_reason(problem)}"
    assert not assistant.NOT_ALLY.search(said)
    assert "!" not in said and "error" not in said.lower() and "failed" not in said.lower()
