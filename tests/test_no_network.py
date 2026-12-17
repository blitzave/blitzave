"""The network guard in conftest.py: tests may only reach this machine."""

import socket

import httpx
import pytest

GUARD = "Tests may only connect to this machine"


def test_connect_to_another_machine_is_refused():
    with socket.socket() as s:
        s.settimeout(0.5)  # a missing guard fails fast instead of hanging
        with pytest.raises(AssertionError, match=GUARD):
            s.connect(("192.0.2.1", 80))  # documentation-only address


def test_connect_ex_to_another_machine_is_refused():
    with socket.socket() as s:
        s.settimeout(0.5)
        with pytest.raises(AssertionError, match=GUARD):
            s.connect_ex(("192.0.2.1", 80))


def test_httpx_does_not_hide_the_refusal():
    # httpx turns OSError into its own errors; this one is not an OSError,
    # so it comes through as it is.
    with pytest.raises(AssertionError, match="api.anthropic.com:443"):
        httpx.get("https://api.anthropic.com", timeout=0.5)


def test_name_lookup_for_a_public_name_is_refused():
    with pytest.raises(AssertionError, match="example.com"):
        socket.getaddrinfo("example.com", 443)


def test_this_machine_is_still_allowed():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        for host in ("127.0.0.1", "localhost"):
            with socket.create_connection((host, port), timeout=1):
                server.accept()[0].close()
