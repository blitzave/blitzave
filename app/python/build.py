"""Makes the spikes' payloads: Python 3.15, the engine and its locked packages.

Throwaway (DESIGN-app.md, Phase 0). The real build.py pins every download and
its SHA-256 in versions.toml; this one is handed what's already on disk.

The Mac (Spike A) copies a Python 3.15 that uv installed (python-build-standalone):

    uvx uv@latest python install 3.15.3 --no-bin
    uv run --no-project python/build.py --python "$(uvx uv@latest python find 3.15.3)"

It writes app/payload/ (never committed):

    payload/python/lib/python3.15/                the standard library, trimmed, precompiled
    payload/python/lib/python3.15/site-packages/  the engine, its locked packages, spike_host.py
    payload/Frameworks/                           libpython3.15.dylib, renamed to @rpath/...

The iPad (Spike B) starts from Python's own iOS framework and pydantic-core's
source (app/README.md says how to fetch and check both), and builds pydantic-core
for iOS, which PyPI has no wheel for:

    uv run --no-project python/build.py --python "$(uvx uv@latest python find 3.15.3)" \
        --ios target/downloads/python-ios/Python.xcframework \
        --pydantic-core target/downloads/pydantic-core-src/pydantic_core-2.50.1

It writes app/payload-ios/ (never committed), which the Xcode project reads:

    payload-ios/Python.xcframework/           Python's framework, its stdlib trimmed, precompiled
    payload-ios/app_packages.iphonesimulator/ the packages, with pydantic-core for the simulator
    payload-ios/app_packages.iphoneos/        the same, with pydantic-core for devices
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

# Compiled packages the app never imports: uvicorn's optional speed-ups, for
# a server the app doesn't run. PyPI has no iOS wheel for most of them.
# pydantic-core is built here instead.
SKIP_ON_IOS = {"httptools", "uvloop", "watchfiles", "websockets", "pyyaml", "pydantic-core"}

# Python's name for each iOS platform, and Rust's for the same one.
IOS_PLATFORMS = {"iphonesimulator": "aarch64-apple-ios-sim", "iphoneos": "aarch64-apple-ios"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", required=True, help="a Python 3.15 interpreter")
    parser.add_argument("--uv", default="uv")
    parser.add_argument("--ios", help="Python's Python.xcframework, unpacked")
    parser.add_argument("--pydantic-core", help="pydantic-core's source, unpacked")
    args = parser.parse_args()
    python = Path(args.python)

    prefix = Path(run([python, "-c", "import sys; print(sys.base_prefix)"]).strip())
    found = run([python, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"]).strip()
    if found != VERSION:
        sys.exit(f"{python} is Python {found}; the app embeds {VERSION}")

    if args.ios:
        if not args.pydantic_core:
            sys.exit("--ios needs --pydantic-core")
        build_ios(args.uv, python, Path(args.ios), Path(args.pydantic_core), APP / "payload-ios")
    else:
        build_mac(args.uv, python, prefix, APP / "payload")


def build_mac(uv: str, python: Path, prefix: Path, out: Path) -> None:
    fresh(out)
    stdlib = out / "python" / "lib" / f"python{VERSION}"
    shutil.copytree(prefix / "lib" / f"python{VERSION}", stdlib, ignore=trim)
    copy_libpython(prefix / "lib" / f"libpython{VERSION}.dylib", out / "Frameworks")
    packages = stdlib / "site-packages"
    install_packages(uv, python, packages)
    shutil.copy2(APP / "python" / "spike_host.py", packages)
    precompile(python, out / "python")
    print(run(["du", "-sh", str(out / "python"), str(out / "Frameworks"), str(packages)]))


def build_ios(uv: str, python: Path, xcframework: Path, pydantic_core: Path, out: Path) -> None:
    fresh(out)
    framework = out / "Python.xcframework"
    shutil.copytree(xcframework, framework, ignore=trim, symlinks=True)
    precompile(python, framework / "lib", *framework.glob("ios-*/lib-arm64"))

    pure = out / "pure-packages"
    install_packages(uv, python, pure, ios=True)
    for platform, rust_target in IOS_PLATFORMS.items():
        packages = out / f"app_packages.{platform}"
        shutil.copytree(pure, packages)
        shutil.copy2(APP / "python" / "spike_host.py", packages)
        add_pydantic_core(pydantic_core, framework, platform, rust_target, packages)
        precompile(python, packages)
    shutil.rmtree(pure)
    print(run(["du", "-sh", *map(str, sorted(out.iterdir()))]))


def fresh(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)


def trim(folder: str, names: list[str]) -> set[str]:
    """For copytree: the parts of the standard library to leave out."""
    skipped = {name for name in names if name in SKIP_STDLIB}
    if Path(folder).name == "lib-dynload":
        skipped |= {name for name in names if name.startswith(SKIP_DYNLOAD_PREFIXES)}
    return skipped


def precompile(python: Path, *folders: Path) -> None:
    """Precompiled by 3.15 itself, and checked by hash rather than file time,
    so nothing is written inside the signed app when it first runs. Bytecode
    is the same on every platform, so the Mac's 3.15 compiles iOS's too."""
    run([python, "-I", "-m", "compileall", "-q", "-j0",
         "--invalidation-mode", "unchecked-hash", *folders])


def copy_libpython(source: Path, folder: Path) -> None:
    """The app finds it in Contents/Frameworks, through @rpath. Renaming it
    breaks its signature, so it's signed again (ad hoc, for the spike)."""
    folder.mkdir(parents=True)
    target = folder / source.name
    shutil.copy2(source, target)
    os.chmod(target, 0o755)
    run(["install_name_tool", "-id", f"@rpath/{source.name}", str(target)])
    run(["codesign", "--force", "--sign", "-", str(target)])


def install_packages(uv: str, python: Path, target: Path, ios: bool = False) -> None:
    """Exactly the versions in uv.lock, minus the dev tools, then the engine.
    For iOS, only wheels that fit any platform, chosen as iOS would choose."""
    requirements = target.parent / "requirements.txt"
    run([uv, "export", "--locked", "--no-dev", "--no-emit-project", "--no-hashes",
         "--output-file", str(requirements)], cwd=REPO)
    platform = []
    if ios:
        locked = requirements.read_text().splitlines()
        requirements.write_text("\n".join(
            line for line in locked if line.split("==")[0].strip() not in SKIP_ON_IOS
        ) + "\n")
        platform = ["--python-platform", "arm64-apple-ios", "--only-binary", ":all:"]
    run([uv, "pip", "install", "--quiet", "--python", str(python), "--target", str(target),
         "--no-deps", *platform, "-r", str(requirements)])
    run([uv, "pip", "install", "--quiet", "--python", str(python), "--target", str(target),
         "--no-deps", str(REPO)])
    requirements.unlink()


def add_pydantic_core(source: Path, framework: Path, platform: str, rust_target: str,
                      packages: Path) -> None:
    """Builds pydantic-core's Rust half for one iOS platform, linked against
    Python's own framework, then installs it beside its Python half. Xcode's
    build step (Python's utils.sh) moves it into a framework of its own."""
    slice_ = "ios-arm64_x86_64-simulator" if platform == "iphonesimulator" else "ios-arm64"
    env = dict(
        os.environ,
        IPHONEOS_DEPLOYMENT_TARGET="13.0",
        PYO3_CONFIG_FILE=str(APP / "pyo3-config.txt"),
        RUSTFLAGS=f"-C link-arg=-F{framework / slice_} -C link-arg=-framework -C link-arg=Python",
    )
    subprocess.run(["cargo", "build", "--release", "--lib", "--target", rust_target],
                   cwd=source, env=env, check=True)
    module = packages / "pydantic_core"
    shutil.copytree(source / "python" / "pydantic_core", module)
    name = f"_pydantic_core.cpython-{VERSION.replace('.', '')}-{platform}.so"
    shutil.copy2(source / "target" / rust_target / "release" / "lib_pydantic_core.dylib",
                 module / name)
    # Its id was a path on this machine. Python's own modules use their name.
    run(["install_name_tool", "-id", name, str(module / name)])


def run(command: list, cwd: Path | None = None) -> str:
    return subprocess.run(
        [str(c) for c in command], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


if __name__ == "__main__":
    main()
