import argparse
import atexit
import os
import shutil
import signal
import sys
import webbrowser
from pathlib import Path

import uvicorn

from blitzave import demo, jobs, keychain
from blitzave.api.app import create_app
from blitzave.store import db

HOST = "127.0.0.1"
PORT = 8742
URL = f"http://{HOST}:{PORT}"

app = create_app()


class BrowserOpeningServer(uvicorn.Server):
    """Opens the UI in a browser tab once the server is listening. uvicorn
    runs the lifespan (and so the startup sync) before it binds the socket,
    so opening from the lifespan could beat the server to it. A failed start
    exits inside startup(), so a tab only opens on a server that's up."""

    async def startup(self, sockets=None):
        await super().startup(sockets)
        webbrowser.open(f"http://{HOST}:{self.config.port}")


def _remove_on_exit(folder: Path) -> None:
    """`blitzave --demo` keeps nothing, however the process ends: Ctrl+C
    arrives as a KeyboardInterrupt and kill as SIGTERM, which uvicorn raises
    again after shutting down. Both end in atexit."""
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))


def main() -> None:
    parser = argparse.ArgumentParser(prog="blitzave", description="BlitZave, on your own machine.")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="try it on a made-up household beside your real one; nothing is kept, "
        "and your real setup is never touched",
    )
    args = parser.parse_args()
    # Every file BlitZave makes from here on (the database, its backups, a dev
    # trace) is readable by this user alone, not only the folder it sits in.
    os.umask(0o077)
    if not args.demo:
        # Before anything reads a secret (jobs.start checks for a token): the
        # OS keychain, or a file only the user can read when this machine has
        # no keychain (keychain.py). Not for --demo, which has its own
        # keychain and must never touch the real home folder.
        keychain.use_file_if_needed(db.home_dir())
    try:
        jobs.start(demo_only=args.demo)
        if args.demo:
            _remove_on_exit(jobs.DEMO.home)
            print(
                "BlitZave is showing a made-up household. Nothing here is yours, and it's "
                "deleted when you stop. Stop it (Ctrl+C) and run `blitzave` when you're ready.",
                file=sys.stderr,
            )
        elif jobs.PROFILE is jobs.DEMO:
            print(
                "BlitZave is showing a made-up household. Nothing here is yours, and it "
                "starts over each time you open it. Connect your bank in the app when you're ready.",
                file=sys.stderr,
            )
        port = demo.PORT if args.demo else PORT
        BrowserOpeningServer(uvicorn.Config(app, host=HOST, port=port)).run()
    except KeyboardInterrupt:
        pass  # Ctrl+C: uvicorn has already shut down; this hides the traceback.


if __name__ == "__main__":
    main()

