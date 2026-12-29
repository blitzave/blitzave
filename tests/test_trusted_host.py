"""DNS rebinding: a page on evil.example can point its own name at 127.0.0.1,
and the browser then treats this server as part of that page's site. The
request still carries Host: evil.example, so the engine refuses any name but
its own. See ALLOWED_HOSTS in api/app.py."""

import pytest
from fastapi.testclient import TestClient

from blitzave.__main__ import URL
from blitzave.api.app import create_app

FOREIGN_HOST = "evil.example:8742"
# The CLI's two names, and the name the app's window asks with on Windows.
LOCAL_HOSTS = ["127.0.0.1:8742", "localhost:8742", "blitzave.localhost"]

# One of each kind of thing the server answers: the API, its description, the
# debug page and the UI. The check wraps the whole app, mounts included.
SERVED_PATHS = ["/api/health", "/api/transactions", "/openapi.json", "/dev/", "/"]


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))


@pytest.fixture
def client():
    with TestClient(create_app(), base_url=URL) as c:
        yield c


@pytest.mark.parametrize("path", SERVED_PATHS)
def test_a_foreign_host_is_refused_everywhere(client, path):
    response = client.get(path, headers={"Host": FOREIGN_HOST})
    assert response.status_code == 400
    assert response.text == "Invalid host header"


def test_a_foreign_host_cannot_write(client):
    response = client.post(
        "/api/categories",
        json={"name": "Coffee", "kind": "expense"},
        headers={"Host": FOREIGN_HOST},
    )
    assert response.status_code == 400
    assert client.get("/api/categories").json() == []


@pytest.mark.parametrize("host", LOCAL_HOSTS)
@pytest.mark.parametrize("path", SERVED_PATHS)
def test_every_local_name_is_served(client, host, path):
    response = client.get(path, headers={"Host": host})
    assert response.status_code == 200


@pytest.mark.parametrize("host", ["evil.blitzave.localhost", "blitzave.localhost.evil.example"])
def test_a_name_that_only_looks_like_the_apps_is_refused(client, host):
    assert client.get("/api/health", headers={"Host": host}).status_code == 400


def test_a_request_with_no_host_header_is_refused(client):
    # HTTP/1.1 requires Host, and a browser always sends one.
    response = client.get("/api/health", headers={"Host": ""})
    assert response.status_code == 400


def test_no_page_runs_another_sites_script(client):
    """FastAPI's own /docs and /redoc do, right beside the money data."""
    for path in ("/docs", "/redoc", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 404
