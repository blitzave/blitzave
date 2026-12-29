"""Check the installed Mac package the way a person would meet it (Check 7 in
DESIGN-app-release.md). Standard library only; run it on a Mac with a built .dmg:

    uv run tests_app/check.py --dmg BlitZave.dmg [--dest /Applications]

It proves, in order:
  1. Install:  the .dmg opens, and BlitZave.app copies out of it into --dest.
  2. It opens: `blitzave-app --self-check` exits 0, and every check in its report (each
     true-or-false field, at least home, save, storage and certs) is true. So do
     `--self-check=newer` and `--self-check=broken`, which plant data the engine can't open and
     check the calm screen (screen, untouched, private).
  3. No port:  while any of the three runs, the app has no network socket open (lsof, every 0.2 s).
  4. Nothing loose: of the files the run created or changed, (a) those named after the app
     are all on a short list of files WebKit itself keeps for it, and (b) none holds the
     planted data. Rule (b) is the one that catches a stray copy anywhere: on CI it reads
     every changed file; locally only ours and the temp folders, never other apps' files.
  5. No development parts: the program holds none of app/src/dev.rs, which runs the engine from
     a source folder. Only debug builds have it.
  6. Hardened: macOS keeps other programs' code out of the app (the hardened runtime), with
     only the one exception in app/entitlements.plist.
Run it against a throwaway --dest, never your own /Applications. Never prints file contents.
"""

import argparse
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BUNDLE_ID = "io.github.blitzave.blitzave"

# What the development app prints when it sees a change (app/src/dev.rs), so it's in every
# program built with that file.
DEV_MARK = b"development build:"

# The data the run plants, which must be found nowhere on the disk afterwards:
# the category the self-check saves ("self-check " and Date.now(), 13 digits), and
# made-up shops from the Demo household (src/blitzave/demo.py) that no clean machine has.
PLANTED = [
    rb"self-check [0-9]{13}",
    rb"GREENLEAF MARKET",
    rb"IRONLEAF GYM",
    rb"OAKSHIELD RENTERS",
]

# New or changed files whose path mentions the bundle id or "blitzave" must match one of
# these, and nothing else. They are WebKit's own files for the app's identifier, not ours.
ALLOWED = [
    # The web view's storage (localStorage, salts, its small databases) for this app.
    rf"/Library/WebKit/{re.escape(BUNDLE_ID)}/",
    # The web view's HTTP cache and its bookkeeping (empty caches, a cache database).
    rf"/Library/Caches/{re.escape(BUNDLE_ID)}/",
]
# Not allowed, on purpose: the self-check's throwaway data folder (blitzave-self-check-<pid>)
# must be gone when it ends. WebKit's empty folders under $TMPDIR hold no files, so never show.

# The self-check's report must have these, and every true-or-false field in it must be true
# (newer checks, such as links and export, are covered without changing this file).
# The runs: the plain self-check, then the two where the engine can't start.
RUNS = {
    "--self-check": ["home", "save", "storage", "certs"],
    "--self-check=newer": ["screen", "untouched", "private"],
    "--self-check=broken": ["screen", "untouched", "private"],
}

OPEN_SECONDS = 60  # the self-check gives up by itself after 20 s; this only catches a hang
SAMPLE_SECONDS = 0.2


def run(*command):
    done = subprocess.run(command, check=False, capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"FAILED: {' '.join(command)}\n{done.stderr.strip()}")
    return done


def install(dmg, dest):
    """Open the .dmg, copy BlitZave.app out, close it. Returns the installed app."""
    mount = tempfile.mkdtemp(prefix="blitzave-dmg-")
    run("hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", mount, dmg)
    try:
        Path(dest).mkdir(parents=True, exist_ok=True)
        app = Path(dest) / "BlitZave.app"
        if app.exists():
            shutil.rmtree(app)
        run("ditto", f"{mount}/BlitZave.app", str(app))
        # The window that says to drag it: 0.4.0 shipped without its layout.
        for part in (".DS_Store", ".background.tiff", "Applications"):
            if not os.path.lexists(f"{mount}/{part}"):
                sys.exit(f"FAILED: the .dmg has no {part}, so its install window is plain")
    finally:
        run("hdiutil", "detach", mount)
        os.rmdir(mount)
    return app


def hardened(app):
    """What's wrong with the app's hardened runtime, or None."""
    signature = run("codesign", "-dv", str(app)).stderr
    if not re.search(r"flags=\S*\bruntime\b", signature):
        return "the hardened runtime is off"
    asked = run("codesign", "-d", "--entitlements", "-", "--xml", str(app)).stdout
    allowed = {"com.apple.security.cs.disable-library-validation": True}
    found = plistlib.loads(asked.encode()) if asked else {}
    return None if found == allowed else f"its exceptions are {found}"


def open_ports(pid):
    """Lines lsof prints for the process's network sockets: none is the answer we want."""
    out = subprocess.run(
        ["lsof", "-nP", "-a", "-p", str(pid), "-i"], check=False, capture_output=True, text=True
    )
    return [line for line in out.stdout.splitlines() if line.strip()]


def self_check(app, mode):
    """Run the app with `mode` (`--self-check` or a variant), watching for sockets.
    Returns (exit code, report, socket lines)."""
    process = subprocess.Popen(
        [str(app / "Contents/MacOS/blitzave-app"), mode],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    sockets = []
    deadline = time.monotonic() + OPEN_SECONDS
    while process.poll() is None and time.monotonic() < deadline:
        sockets += open_ports(process.pid)
        time.sleep(SAMPLE_SECONDS)
    if process.poll() is None:
        process.kill()
    out = process.stdout.read()
    code = process.wait()
    try:
        report = json.loads(out.strip().splitlines()[-1])
    except (IndexError, ValueError):
        report = {}
    return code, report, sorted(set(sockets))


def snapshot(roots):
    """{path: (mtime, size)} of every readable file under the roots."""
    files = {}
    for root in roots:
        for folder, _, names in os.walk(root, onerror=lambda error: None):
            for name in names:
                path = os.path.join(folder, name)
                try:
                    info = os.lstat(path)
                except OSError:
                    continue
                files[path] = (info.st_mtime_ns, info.st_size)
    return files


def mentions_us(path):
    return BUNDLE_ID in path or "blitzave" in path.lower()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dmg", required=True, help="the built .dmg")
    parser.add_argument(
        "--dest", default="/Applications", help="where to install (use a throwaway folder locally)"
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="REGEX",
        help="skip changed files whose path matches (for a busy dev machine; CI needs none)",
    )
    args = parser.parse_args()
    on_ci = os.environ.get("CI") == "true"

    failures = []
    app = install(args.dmg, args.dest)
    print(f"installed {app}")

    if DEV_MARK in (app / "Contents/MacOS/blitzave-app").read_bytes():
        failures.append("Development parts: this is a debug build (app/src/dev.rs is in it)")
    else:
        print("no development parts: ok")
    if wrong := hardened(app):
        failures.append(f"Hardened: {wrong}")
    else:
        print("hardened: ok")

    home = Path.home()
    temp = os.environ.get("TMPDIR", "/private/tmp")
    roots = [str(home / "Library"), temp, "/private/tmp"]
    before = snapshot(roots)
    sockets = []
    for mode, required in RUNS.items():
        code, report, found = self_check(app, mode)
        sockets += found

        # It opens (or, when the engine can't start, shows its calm screen).
        missing = [name for name in required if name not in report]
        wrong = missing + [name for name, value in report.items() if value is False]
        if code != 0 or wrong:
            failures.append(f"{mode}: exit {code}, not true: {wrong or 'no report'} ({report})")
        else:
            print(f"{mode}: ok, version {report.get('version')}")
    after = snapshot(roots)

    # No open port, in any of the runs.
    if sockets:
        failures.append("No open port: " + "; ".join(sorted(set(sockets))))
    else:
        print("no open port: ok")

    # No loose files.
    changed = [path for path, stat in after.items() if before.get(path) != stat]
    changed = [path for path in changed if not any(re.search(i, path) for i in args.ignore)]
    print(f"{len(changed)} files new or changed on the machine during the run")
    for path in changed:
        if not mentions_us(path):
            continue
        if any(re.search(pattern, path) for pattern in ALLOWED):
            print(f"  allowed: {path}")
        else:
            failures.append(f"Loose file (not on the allowed list): {path}")
    # Contents are read on CI only, where the machine is ours. Locally: our own files and temp folders.
    to_read = (
        changed
        if on_ci
        else [p for p in changed if mentions_us(p) or p.startswith((temp, "/private/tmp"))]
    )
    for path in to_read:
        try:
            data = Path(path).read_bytes()
        except OSError:
            continue
        found = [p.decode() for p in PLANTED if re.search(p, data, re.IGNORECASE)]
        if found:
            failures.append(f"Planted data {found} found in: {path}")
    print(f"planted data: searched {len(to_read)} files")

    if failures:
        print("\nFAILED")
        for failure in failures:
            print(" -", failure)
        sys.exit(1)
    print("\nAll checks passed.")


if __name__ == "__main__":
    main()
