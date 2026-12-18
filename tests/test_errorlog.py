"""errorlog.py: the app's error log keeps no money in it, because the format
can't carry any: a message's template, never its arguments; an exception's
type and frames, never its message (DESIGN-app.md, "Every file BlitZave makes")."""

import logging
import os
import stat
import sys

import keyring
import pytest

from blitzave import errorlog, host, jobs, keychain
from blitzave.api.app import create_app
from blitzave.demo import MemoryKeyring

SERVICE = "io.example.blitzave"
log = logging.getLogger("blitzave.test")


@pytest.fixture(autouse=True)
def private_and_put_back(monkeypatch):
    """The root logger's handlers and level, the umask and the keychain, as
    they were, so the rest of the suite (and its caplog) is unaffected."""
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    umask = os.umask(0o077)  # as host.start() leaves it
    ring = keyring.get_keyring()
    monkeypatch.setattr(keychain, "SERVICE", keychain.SERVICE)
    keyring.set_keyring(MemoryKeyring({}))
    yield
    host.stop()
    errorlog.stop()
    root.handlers[:] = handlers
    root.setLevel(level)
    os.umask(umask)
    keyring.set_keyring(ring)


def text(folder):
    return (folder / "logs" / "blitzave.log").read_text()


def test_a_warning_is_written_as_its_template_with_none_of_its_data(tmp_path):
    errorlog.start(tmp_path)
    log.warning("transaction description=%s amount_cents=%s", "MADE-UP COFFEE", 1234)
    written = text(tmp_path)
    assert "WARNING blitzave.test transaction description=%s amount_cents=%s" in written
    assert "MADE-UP COFFEE" not in written
    assert "1234" not in written


def test_an_exception_is_its_type_and_frames_never_its_message(tmp_path):
    errorlog.start(tmp_path)

    def parse():
        raise ValueError("bad input MADE-UP COFFEE 1234")

    try:
        parse()
    except ValueError:
        log.exception("could not read")
    written = text(tmp_path)
    assert "could not read" in written
    assert "ValueError" in written
    assert "test_errorlog.py:" in written and "in parse" in written
    assert "MADE-UP" not in written
    assert "1234" not in written.replace("test_errorlog.py", "")  # not a line number's digits


def test_describe_has_the_type_and_a_frame_but_never_the_message():
    def read():
        raise OSError("/Users/someone/Documents/budget.db: paid $4,213.55")

    try:
        read()
    except OSError as e:
        described = errorlog.describe(e)
    assert "OSError" in described
    assert "test_errorlog.py:" in described and "in read" in described
    assert "someone" not in described and "4,213" not in described


def test_a_chained_exceptions_message_is_left_out_too(tmp_path):
    errorlog.start(tmp_path)
    try:
        try:
            raise KeyError("MADE-UP COFFEE")
        except KeyError as inner:
            raise RuntimeError("MADE-UP LUNCH") from inner
    except RuntimeError:
        log.exception("failed")
    written = text(tmp_path)
    assert "RuntimeError" in written and "KeyError" in written
    assert "MADE-UP" not in written


def test_a_message_that_is_not_text_is_written_as_its_type(tmp_path):
    errorlog.start(tmp_path)
    log.warning({"description": "MADE-UP COFFEE"})
    written = text(tmp_path)
    assert "blitzave.test dict" in written
    assert "MADE-UP" not in written


def test_warnings_and_up_from_any_logger_are_written_and_info_is_not(tmp_path):
    logging.getLogger().setLevel(logging.INFO)  # so INFO reaches the handler to be refused
    errorlog.start(tmp_path)
    log.info("INFO-LINE")
    log.warning("WARNING-LINE")
    log.error("ERROR-LINE")
    logging.getLogger("some.library").warning("LIBRARY-LINE")
    try:
        raise OSError("x")
    except OSError:
        log.exception("EXCEPTION-LINE")
    written = text(tmp_path)
    assert "INFO-LINE" not in written
    for line in ("WARNING-LINE", "ERROR-LINE", "LIBRARY-LINE", "EXCEPTION-LINE"):
        assert line in written
    assert "some.library" in written


def test_no_logs_folder_until_the_first_warning_then_it_is_private(tmp_path):
    errorlog.start(tmp_path)
    log.info("nothing yet")
    assert not (tmp_path / "logs").exists()
    log.warning("first")
    assert (tmp_path / "logs" / "blitzave.log").exists()
    if sys.platform != "win32":  # Windows has no mode bits
        assert stat.S_IMODE((tmp_path / "logs").stat().st_mode) == 0o700
        assert stat.S_IMODE((tmp_path / "logs" / "blitzave.log").stat().st_mode) == 0o600


def test_writing_far_past_the_cap_keeps_two_files_under_a_megabyte(tmp_path):
    errorlog.start(tmp_path)
    for i in range(30000):
        log.warning("line %s of a long, long run of warnings to fill the log", i)
    names = sorted(p.name for p in (tmp_path / "logs").iterdir())
    assert names == ["blitzave.log", "blitzave.log.1"]
    total = sum(p.stat().st_size for p in (tmp_path / "logs").iterdir())
    assert total < 1024 * 1024 + 1024


def test_stop_removes_the_handler_and_a_second_start_adds_none(tmp_path):
    root = logging.getLogger()
    before = len(root.handlers)
    errorlog.start(tmp_path)
    errorlog.start(tmp_path)
    assert len(root.handlers) == before + 1
    log.warning("ONCE")
    assert text(tmp_path).count("ONCE") == 1
    errorlog.stop()
    assert len(root.handlers) == before
    log.warning("AFTER STOP")
    assert "AFTER STOP" not in text(tmp_path)


def test_a_crashing_route_through_the_host_is_logged_as_type_and_frames_only(tmp_path, monkeypatch):
    host.start(tmp_path, SERVICE)

    def broken(**_):
        raise RuntimeError("MADE-UP COFFEE 1234")

    monkeypatch.setattr(jobs, "update_status", broken)
    status, _, _ = host.handle("GET", "blitzave://localhost/api/updates", [], b"")
    assert status == 500
    written = text(tmp_path)
    assert "blitzave.host %s %s failed" in written
    assert "RuntimeError" in written and "in broken" in written
    assert "MADE-UP" not in written
    assert "/api/updates" not in written
    host.stop()
    assert errorlog._handler is None


def test_a_start_that_fails_after_the_log_began_stops_the_log(tmp_path, monkeypatch):
    def fail():
        raise RuntimeError("no")

    monkeypatch.setattr(jobs, "start", fail)
    with pytest.raises(RuntimeError):
        host.start(tmp_path, SERVICE)
    assert errorlog._handler is None


def test_the_cli_app_alone_writes_no_log_file(tmp_path, monkeypatch):
    monkeypatch.setenv("BLITZAVE_HOME", str(tmp_path))
    create_app()
    logging.getLogger("blitzave.test").warning("to the console only")
    assert not (tmp_path / "logs").exists()
