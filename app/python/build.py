"""Makes Spike A's payload: Python 3.15, the engine and its locked packages.

Throwaway (DESIGN-app.md, Phase 0). The real build.py pins the interpreter
download and its SHA-256 in versions.toml; this one copies a Python 3.15
that uv already installed (python-build-standalone, the same builds).

    uvx uv@latest python install 3.15.3 --no-bin
    uv run --no-project python/build.py --python "$(uvx uv@latest python find 3.15.3)"

It writes app/payload/ (never committed):

    payload/python/lib/python3.15/   the standard library, trimmed, precompiled
    payload/Frameworks/              libpython3.15.dylib, renamed to @rpath/...
    payload/site-packages/           the engine, its locked packages, spike_host.py
    payload/pyo3-config.txt          tells PyO3 to link against the dylib above
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]  # blitzave/app
REPO = APP.parent  # blitzave
VERSION = "3.15"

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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", required=True, help="a Python 3.15 interpreter")
    parser.add_argument("--out", default=str(APP / "payload"))
    parser.add_argument("--uv", default="uv")
    args = parser.parse_args()
    python = Path(args.python)
    out = Path(args.out)

    prefix = Path(run([python, "-c", "import sys; print(sys.base_prefix)"]).strip())
    found = run([python, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"]).strip()
    if found != VERSION:
        sys.exit(f"{python} is Python {found}; the app embeds {VERSION}")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    copy_stdlib(prefix / "lib" / f"python{VERSION}", out / "python" / "lib" / f"python{VERSION}")
    dylib = copy_libpython(prefix / "lib" / f"libpython{VERSION}.dylib", out / "Frameworks")
    install_packages(args.uv, python, out / "site-packages")
    shutil.copy2(APP / "python" / "spike_host.py", out / "site-packages")

    # Precompiled by 3.15 itself, and checked by hash rather than file time,
    # so nothing is written inside the signed app when it first runs.
    run([python, "-m", "compileall", "-q", "-j0", "--invalidation-mode", "unchecked-hash",
         out / "python", out / "site-packages"])

    write_pyo3_config(out / "pyo3-config.txt", dylib.parent, python)
    print(run(["du", "-sh", str(out / "python"), str(out / "Frameworks"), str(out / "site-packages")]))


def copy_stdlib(source: Path, target: Path) -> None:
    def ignore(folder: str, names: list[str]) -> set[str]:
        skipped = {name for name in names if name in SKIP_STDLIB}
        if Path(folder).name == "lib-dynload":
            skipped |= {name for name in names if name.startswith(SKIP_DYNLOAD_PREFIXES)}
        return skipped

    shutil.copytree(source, target, ignore=ignore)


def copy_libpython(source: Path, folder: Path) -> Path:
    """The app finds it in Contents/Frameworks, through @rpath. Renaming it
    breaks its signature, so it's signed again (ad hoc, for the spike)."""
    folder.mkdir(parents=True)
    target = folder / source.name
    shutil.copy2(source, target)
    os.chmod(target, 0o755)
    run(["install_name_tool", "-id", f"@rpath/{source.name}", str(target)])
    run(["codesign", "--force", "--sign", "-", str(target)])
    return target


def install_packages(uv: str, python: Path, target: Path) -> None:
    """Exactly the versions in uv.lock, minus the dev tools, then the engine."""
    requirements = target.parent / "requirements.txt"
    run([uv, "export", "--locked", "--no-dev", "--no-emit-project", "--no-hashes",
         "--output-file", str(requirements)], cwd=REPO)
    run([uv, "pip", "install", "--quiet", "--python", str(python), "--target", str(target),
         "--no-deps", "-r", str(requirements)])
    run([uv, "pip", "install", "--quiet", "--python", str(python), "--target", str(target),
         "--no-deps", str(REPO)])


def write_pyo3_config(path: Path, lib_dir: Path, python: Path) -> None:
    path.write_text(
        "implementation=CPython\n"
        f"version={VERSION}\n"
        "shared=true\n"
        "abi3=false\n"
        f"lib_name=python{VERSION}\n"
        f"lib_dir={lib_dir}\n"
        f"executable={python}\n"
        "pointer_width=64\n"
        "build_flags=\n"
        "suppress_build_script_link_lines=false\n"
    )


def run(command: list, cwd: Path | None = None) -> str:
    return subprocess.run(
        [str(c) for c in command], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


if __name__ == "__main__":
    main()
