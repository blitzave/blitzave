"""Upgrading from every release (check 3 in DESIGN-app-release.md). Each
database in tests/upgrades/ was written by a released BlitZave, through its
own sync and its own API (tests/upgrades/make.py makes them). Today's code
brings each one forward the way the app does, on its first connect, and
everything the person saw must be as it was: each account's balance,
transaction count and total, each category's budget or goal, each split and
each pair. Every name and amount is made up."""

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from blitzave.api.routes import router

UPGRADES = Path(__file__).parent / "upgrades"
_spec = importlib.util.spec_from_file_location("upgrades_make", UPGRADES / "make.py")
make = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make)  # for facts(), which read the release's API too


@pytest.mark.parametrize("release", sorted(p.stem for p in UPGRADES.glob("v*.sql")))
def test_an_upgrade_keeps_everything_the_person_saw(release, tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    old = sqlite3.connect(tmp_path / "blitzave.db")
    old.executescript((UPGRADES / f"{release}.sql").read_text())
    old.close()
    saw = json.loads((UPGRADES / f"{release}.json").read_text())

    app = FastAPI()  # just the routes, as make.py has them
    app.include_router(router)
    with TestClient(app) as client:
        sees = make.facts(client)

    assert sees == {k: v for k, v in saw.items() if k not in ("release", "schema_version")}
    assert [p.name for p in (tmp_path / "backups").iterdir()], "no copy from before the upgrade"
