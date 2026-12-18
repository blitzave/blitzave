"""The app's error log: warnings and errors in logs/blitzave.log, and nothing
of the user's money in it (DESIGN-app.md, "Every file BlitZave makes").

The rule is kept by the format, not by care at each call site. A record is
written as its time, level, the logger's name and its message's template, as
the code wrote it, never filled in with the record's arguments: "amount_cents=%s"
is written with %s. An exception is written as its type and its frames
(file:line in function), never its message, which can hold what was typed or
read. A message that isn't text (an object was logged) is written as its type.
(An f-string in a log call is already filled in before logging sees it, so
don't write those.)

Only the app starts it (host.start()); the CLI keeps logging to its console.
"""

import logging
import os
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

MAX_BYTES = 512 * 1024  # blitzave.log, and one old one: about 1 MB in all


def describe(exc: BaseException) -> str:
    """The exception chain as each one's type and its frames (file:line in
    function), never its message. The log writes it, and so does the app's
    "couldn't open" screen, so what a person is asked to copy into an issue
    carries no more than the log does."""
    lines, seen = [], set()
    while exc is not None and id(exc) not in seen:  # the chain, once round
        seen.add(id(exc))
        lines.append(f"  {type(exc).__name__}")
        for frame in traceback.extract_tb(exc.__traceback__):
            lines.append(f"    {os.path.basename(frame.filename)}:{frame.lineno} in {frame.name}")
        exc = exc.__cause__ or exc.__context__
    return "\n".join(lines)


class _TemplateFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        template = record.msg if isinstance(record.msg, str) else type(record.msg).__name__
        line = f"{self.formatTime(record)} {record.levelname} {record.name} {template}"
        if record.exc_info and record.exc_info[1] is not None:
            line += "\n" + describe(record.exc_info[1])
        return line


class _LazyFolderHandler(RotatingFileHandler):
    """No file, and no logs/ folder, until the first line is written."""

    def _open(self):
        Path(self.baseFilename).parent.mkdir(mode=0o700, exist_ok=True)
        return super()._open()


_handler: logging.Handler | None = None


def start(folder: Path) -> None:
    """Send warnings and errors, from every logger, to folder/logs/blitzave.log.
    A second call does nothing. Files are private through the umask the app set."""
    global _handler
    if _handler is not None:
        return
    _handler = _LazyFolderHandler(
        folder / "logs" / "blitzave.log",
        maxBytes=MAX_BYTES,
        backupCount=1,
        encoding="utf-8",
        delay=True,
    )
    _handler.setLevel(logging.WARNING)
    _handler.setFormatter(_TemplateFormatter())
    logging.getLogger().addHandler(_handler)


def stop() -> None:
    global _handler
    if _handler is None:
        return
    logging.getLogger().removeHandler(_handler)
    _handler.close()
    _handler = None
