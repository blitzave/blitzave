"""Opens the development app and keeps it in step with the code.

From the app/ folder:

    uvx uv@latest run --no-project python/dev.py

The app itself watches the engine and the pages (src/dev.rs). This script does what a
running program can't do for itself: open it again when it asks, and rebuild it when the
shell (Rust) changes. Closing the window ends it, and so does Ctrl+C.

It leaves target/dev/BlitZave Dev.app behind. Opened by itself (a double-click, or from the
Dock), that shows page and engine changes too; only the shell needs this script.

It runs on made-up data in target/dev/, and never touches a real BlitZave's data or the
keychain. Don't connect a real bank in it: its secrets sit in a file there.
"""

import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]  # <repo>/app
BUNDLE = APP / "target" / "dev" / "BlitZave Dev.app" / "Contents"
PROGRAM = BUNDLE / "MacOS" / "blitzave-app"
RESTART = 75  # the exit code that means "open me again" (src/dev.rs)
SHELL = ["src", "icons", "Cargo.toml", "Cargo.lock", "build.rs", "tauri.conf.json"]


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so `finally` runs
    make_payload()
    seen = shell_files()
    app = open_app() if build() else None
    try:
        while True:
            time.sleep(0.5)
            code = app.poll() if app else None
            if code is not None:
                app = open_app() if code == RESTART else None
                if code == 0:
                    return  # someone closed it
                if app is None:
                    print(f"The app stopped by itself ({code}). Waiting for a change.", flush=True)
            now = shell_files()
            if now != seen:
                seen = now
                # An app that is open sees its new program and asks to be opened again.
                if build() and app is None:
                    app = open_app()
    except KeyboardInterrupt:
        pass
    finally:
        if app:
            app.terminate()


def make_payload() -> None:
    """Python and the engine's packages, made again only when uv.lock has changed since."""
    lock = (APP.parent / "uv.lock").read_bytes()
    made_from = APP / "target" / "dev" / "payload.lock"
    if (APP / "payload").exists() and made_from.exists() and made_from.read_bytes() == lock:
        return
    print("Making the app's Python and packages.", flush=True)
    subprocess.run([sys.executable, APP / "python" / "build.py"], cwd=APP, check=True)
    made_from.parent.mkdir(parents=True, exist_ok=True)
    made_from.write_bytes(lock)


def build() -> bool:
    """The shell, as a debug build. If it doesn't compile, the app that is open stays."""
    if subprocess.run(["cargo", "build", "--locked"], cwd=APP, check=False).returncode != 0:
        return False
    make_bundle()
    return True


def make_bundle() -> None:
    """A Mac app around the program, so the Dock and the menu bar show its name and icon."""
    about = {
        "CFBundleName": "BlitZave Dev",
        "CFBundleIdentifier": "io.github.blitzave.blitzave.dev",
        "CFBundleExecutable": PROGRAM.name,
        "CFBundleIconFile": "dev.icns",
        "CFBundlePackageType": "APPL",
        "NSHighResolutionCapable": True,
    }
    for folder in (PROGRAM.parent, BUNDLE / "Resources"):
        folder.mkdir(parents=True, exist_ok=True)
    (BUNDLE / "Info.plist").write_bytes(plistlib.dumps(about))
    shutil.copy(APP / "icons" / "dev.icns", BUNDLE / "Resources")
    # Put in place in one step: macOS kills a program whose file is written over while it runs.
    new = PROGRAM.with_name("new")
    shutil.copy2(APP / "target" / "debug" / PROGRAM.name, new)
    new.replace(PROGRAM)


def open_app() -> subprocess.Popen:
    return subprocess.Popen([PROGRAM], cwd=APP, env={**os.environ, "BLITZAVE_DEV_PY": "1"})


def shell_files() -> dict[Path, int]:
    """When each of the shell's files was last changed."""
    tops = [APP / name for name in SHELL]
    files = [file for top in tops for file in ([top] if top.is_file() else top.rglob("*"))]
    return {file: file.stat().st_mtime_ns for file in files if file.is_file()}


if __name__ == "__main__":
    main()
