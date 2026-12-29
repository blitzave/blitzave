"""Makes the Mac app's payload: Python 3.15, the engine and its locked packages.

From the app/ folder:

    uv run --no-project python/build.py

uv must be new enough to know the pinned Python (`uvx uv@latest run --no-project ...` works).

It writes app/payload/ (never committed):

    payload/python/lib/python3.15/                the standard library, trimmed, precompiled
    payload/python/lib/python3.15/site-packages/  the engine and its locked packages
    payload/Frameworks/                           libpython3.15.dylib, renamed to @rpath/...

The interpreter is python-build-standalone's 3.15.3, fetched by uv. (Later, versions.toml
will pin each download's SHA-256, DESIGN-app-release.md.) The packages are exactly the
versions in uv.lock. The web server (uvicorn and its compiled extras) is left out, and the
build stops if any of it ends up in the payload: the app never runs a server.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]  # <repo>/app
REPO = APP.parent
VERSION = "3.15"
PYTHON = "3.15.3"
UV = os.environ.get("UV", "uv")  # `uv run` sets UV to itself

# Parts of the standard library an app never uses: tests, the IDE, Tk,
# installers, demos, and the static library (only for linking, and big).
SKIP_STDLIB = {
    "test",
    "idlelib",
    "tkinter",
    "turtledemo",
    "ensurepip",
    "site-packages",
    "__pycache__",
    f"config-{VERSION}-darwin",
}
SKIP_DYNLOAD_PREFIXES = ("_tkinter", "_test", "xx")

# Everything that is only there for uvicorn (`uvicorn[standard]` in pyproject.toml, and
# click, which only uvicorn needs). The app has no server and opens no port, so none of
# it goes in, and the check at the end fails the build if any of it does.
NO_SERVER = {
    "uvicorn",
    "click",
    "httptools",
    "python-dotenv",
    "pyyaml",
    "uvloop",
    "watchfiles",
    "websockets",
}


def main() -> None:
    run([UV, "python", "install", PYTHON, "--no-bin"])
    python = Path(run([UV, "python", "find", PYTHON]).strip())
    prefix = Path(run([python, "-c", "import sys; print(sys.base_prefix)"]).strip())

    out = APP / "payload"
    if out.exists():
        shutil.rmtree(out)
    stdlib = out / "python" / "lib" / f"python{VERSION}"
    shutil.copytree(prefix / "lib" / f"python{VERSION}", stdlib, ignore=trim)
    copy_libpython(prefix / "lib" / f"libpython{VERSION}.dylib", out / "Frameworks")
    packages = stdlib / "site-packages"
    install_packages(python, packages)
    check_no_server(packages)
    # Precompiled by 3.15 itself, and checked by hash rather than file time, so
    # nothing is written inside the signed app when it first runs.
    run(
        [
            python,
            "-I",
            "-m",
            "compileall",
            "-q",
            "-j0",
            "--invalidation-mode",
            "unchecked-hash",
            out / "python",
        ]
    )
    print(run(["du", "-sh", out / "python", out / "Frameworks", packages]))


def trim(folder: str, names: list[str]) -> set[str]:
    """For copytree: the parts of the standard library to leave out."""
    skipped = {name for name in names if name in SKIP_STDLIB}
    if Path(folder).name == "lib-dynload":
        skipped |= {name for name in names if name.startswith(SKIP_DYNLOAD_PREFIXES)}
    return skipped


def copy_libpython(source: Path, folder: Path) -> None:
    """The app finds it in Contents/Frameworks, through @rpath. Renaming it
    breaks its signature, so it's signed again (ad hoc here; a release signs
    it with the real identity, like every other library in the app)."""
    folder.mkdir(parents=True)
    target = folder / source.name
    shutil.copy2(source, target)
    os.chmod(target, 0o755)
    run(["install_name_tool", "-id", f"@rpath/{source.name}", target])
    run(["codesign", "--force", "--sign", "-", target])


def install_packages(python: Path, target: Path) -> None:
    """Exactly the versions in uv.lock, minus the dev tools and the web server,
    then the engine itself."""
    requirements = target.parent / "requirements.txt"
    skip = [arg for name in sorted(NO_SERVER) for arg in ("--no-emit-package", name)]
    run(
        [
            UV,
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            *skip,
            "--output-file",
            requirements,
        ],
        cwd=REPO,
    )
    run(
        [
            UV,
            "pip",
            "install",
            "--quiet",
            "--python",
            python,
            "--target",
            target,
            "--no-deps",
            "--require-hashes",  # the files uv.lock names, not only the versions
            "-r",
            requirements,
        ]
    )
    run(
        [
            UV,
            "pip",
            "install",
            "--quiet",
            "--python",
            python,
            "--target",
            target,
            "--no-deps",
            REPO,
        ]
    )
    requirements.unlink()
    # Command-line scripts for the packages' own tools (blitzave, fastapi, ...). The app
    # runs none of them, and `blitzave` starts the server.
    shutil.rmtree(target / "bin")


def check_no_server(packages: Path) -> None:
    """Stops the build if any package that serves HTTP is in the payload."""
    found = []
    for info in packages.glob("*.dist-info"):
        # "uvicorn-0.58.0.dist-info" is the package "uvicorn".
        name = re.sub(r"[-_.]+", "-", info.stem.split("-")[0]).lower()
        if name in NO_SERVER:
            found.append(name)
    if found:
        sys.exit(
            f"the payload has the web server's packages, and the app runs none: {found}"
        )


def run(command: list, cwd: Path | None = None) -> str:
    done = subprocess.run(
        [str(c) for c in command], check=False, cwd=cwd, capture_output=True, text=True
    )
    if done.returncode:
        sys.exit(f"{' '.join(map(str, command))}\n{done.stderr}")
    return done.stdout


if __name__ == "__main__":
    main()
