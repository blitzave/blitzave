import ipaddress
import os
import socket
import tempfile

# No test may touch the real ~/BlitZave. Ever. Set before any test module
# imports blitzave, so even a default worked out at import time (jobs.LIVE)
# lands in a throwaway folder; each test then names its own.
os.environ["BLITZAVE_HOME"] = tempfile.mkdtemp(prefix="blitzave-tests-")

import keyring
import pytest

from blitzave import jobs


@pytest.fixture(autouse=True)
def fake_keyring(monkeypatch):
    """No test may touch the real OS keychain. Ever."""
    store: dict[tuple[str, str], str] = {}

    def fake_set_password(service: str, username: str, password: str) -> None:
        store[(service, username)] = password

    def fake_get_password(service: str, username: str) -> str | None:
        return store.get((service, username))

    monkeypatch.setattr(keyring, "set_password", fake_set_password)
    monkeypatch.setattr(keyring, "get_password", fake_get_password)
    return store


@pytest.fixture(autouse=True)
def profile_as_it_was(monkeypatch):
    """Opening a profile changes process-wide state (BLITZAVE_HOME and which
    profile is showing). Registered here first, so every test leaves both as
    it found them."""
    monkeypatch.setenv("BLITZAVE_HOME", os.environ["BLITZAVE_HOME"])
    for name in ("PROFILE", "LIVE", "DEMO"):
        monkeypatch.setattr(jobs, name, getattr(jobs, name))


@pytest.fixture(autouse=True)
def startup_sync_finishes_before_the_app_opens(request, monkeypatch):
    """The app starts its sync on a thread (behind Home). Most tests want what
    they always had: it's over before the app is open, so a test's own sync,
    or the token it stores right after startup, never meets it half-way.
    test_sync_behind_home.py is about the thread itself and keeps the real one."""
    if request.module.__name__.endswith("test_sync_behind_home"):
        return
    from blitzave.api import app

    monkeypatch.setattr(app, "_sync_behind_home", app._startup_sync)


def _is_this_machine(host) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def only_this_machine(monkeypatch):
    """Tests may only reach this machine. (A test once sent a real request to
    api.anthropic.com.) The error is an AssertionError, not an OSError, so code
    that treats network errors as "offline" can't hide it. This guards this
    process only: a subprocess, like the Demo test's `blitzave --demo`, is not
    covered."""
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def refuse(host, port):
        raise AssertionError(
            f"A test tried to reach {host}:{port}. Tests may only connect to this machine."
        )

    def check(sock, address):
        # AF_UNIX addresses are paths, not (host, port) tuples.
        internet_family = sock.family in (socket.AF_INET, socket.AF_INET6)
        if internet_family and not _is_this_machine(address[0]):
            refuse(address[0], address[1])

    def connect(self, address):
        check(self, address)
        return real_connect(self, address)

    def connect_ex(self, address):
        check(self, address)
        return real_connect_ex(self, address)

    def getaddrinfo(host, port, *args, **kwargs):
        if host is not None and not _is_this_machine(host):
            refuse(host, port)
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
