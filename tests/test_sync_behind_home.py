"""The startup sync runs behind Home: the app opens on what's stored, and
/api/profile says "syncing" until the bank has answered. One sync at a time.
All data is made up; a pretend bank waits on an Event the test sets."""

import threading
import time

import pytest
from fastapi.testclient import TestClient

from blitzave import jobs
from blitzave.__main__ import URL
from blitzave.api.app import create_app
from blitzave.sources.base import AccountRow, Fetched, TxRow


class SlowBank:
    """Answers only when the test lets it. The wait has a limit so a bug can
    make a test fail, never hang the suite."""

    def __init__(self):
        self.asked = threading.Event()  # a fetch has begun
        self.gate = threading.Event()  # the test lets the answer through

    def is_connected(self):
        return True

    def fetch(self, since, until=None):
        self.asked.set()
        self.gate.wait(timeout=3)
        return Fetched(
            accounts=[AccountRow(external_id="chk", account_type="asset", account_number="1234",
                                 bank_name="Made-up bank", asset_type="checking")],
            transactions=[TxRow(account_external_id="chk", external_id="t1", amount_cents=-4_50,
                                currency="USD", transaction_type="debit", purchased_on="2026-11-02",
                                description="MADE-UP COFFEE")],
            balances=[],
        )


def _sync_threads():
    return [t for t in threading.enumerate() if t.name == "startup-sync" and t.is_alive()]


@pytest.fixture
def live(tmp_path, monkeypatch):
    """Live with a slow bank; the app is open and the sync is in flight."""
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    bank = SlowBank()
    monkeypatch.setattr(jobs, "PROFILE", jobs.Profile("live", tmp_path, bank))
    started = time.monotonic()
    with TestClient(create_app(), base_url=URL) as client:
        client.opened_in = time.monotonic() - started
        assert bank.asked.wait(timeout=2), "the startup sync never began"
        try:
            yield client, bank
        finally:
            bank.gate.set()
            for thread in _sync_threads():
                thread.join(timeout=5)


def test_startup_returns_before_the_sync_ends(live):
    client, bank = live

    assert client.opened_in < 1.5  # inline, it would wait out the bank's 3 s
    assert not bank.gate.is_set()
    assert jobs.is_syncing()


def test_home_answers_during_the_sync(live):
    client, _ = live

    started = time.monotonic()
    answer = client.get("/api/home")

    assert answer.status_code == 200
    assert time.monotonic() - started < 1  # it never waited on the bank


def test_profile_says_syncing_then_not(live):
    client, bank = live
    assert client.get("/api/profile").json()["syncing"] is True
    assert client.get("/api/profile").json()["last_synced_at"] is None

    bank.gate.set()
    for thread in _sync_threads():
        thread.join(timeout=5)

    after = client.get("/api/profile").json()
    assert after["syncing"] is False
    assert after["last_synced_at"] is not None  # the sync finished and said so


def test_a_second_sync_during_the_sync_is_refused(live):
    client, _ = live

    first = client.post("/api/sync")
    month = client.post("/api/sync/month", json={"month": "2026-11"})

    assert first.status_code == 409
    assert first.json()["detail"] == "A sync is already running."
    assert month.status_code == 409


def test_a_category_save_during_the_sync_works_and_the_sync_finishes(live):
    client, bank = live

    started = time.monotonic()
    saved = client.post("/api/categories", json={"name": "Coffee", "kind": "expense"})
    waited = time.monotonic() - started
    bank.gate.set()
    for thread in _sync_threads():
        thread.join(timeout=5)

    assert saved.status_code == 201
    assert waited < 1  # it never queued behind the sync's own writes
    assert not jobs.is_syncing()
    assert client.get("/api/profile").json()["last_synced_at"] is not None


def test_demo_never_starts_a_sync(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    monkeypatch.setattr(jobs, "PROFILE", jobs.Profile("demo", tmp_path, None))
    tried = []
    monkeypatch.setattr(jobs, "sync", lambda: tried.append(1))

    with TestClient(create_app(), base_url=URL) as client:
        time.sleep(0.2)  # long enough for a thread that shouldn't exist to have run
        assert tried == []
        assert _sync_threads() == []
        assert client.get("/api/profile").json()["syncing"] is False
