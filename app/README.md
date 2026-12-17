# BlitZave as an app: the Mac shell

A window that shows BlitZave, with the engine running inside it. No server and no open
port: the page asks for `blitzave://localhost/...`, the shell hands each request to
`blitzave.host` (the engine's own `host.py`), and the answer goes back to the page.
The shell holds no money logic; it only passes bytes (DESIGN-app-release.md).

```
BlitZave.app
├── Contents/MacOS/blitzave-app            the shell: Tauri 2 and a little Rust
├── Contents/Frameworks/libpython3.15.dylib
└── Contents/Resources/python/lib/python3.15/
    ├── …                                  Python 3.15.3's standard library, trimmed
    └── site-packages/                     the engine and its locked packages, no web server
```

- `src/main.rs` starts it. `src/lib.rs` opens the window, answers `blitzave://`, and starts
  Python on its own thread while the window opens. Requests wait until the engine is ready.
- `src/python.rs` starts Python inside the process with PEP 741's settings (isolated: no
  `PYTHONPATH`, no user folders, no `.pyc` written inside the app), imports `blitzave.host`
  once, and passes each request to `host.handle()`. If Python raises, the answer is a plain 500.
- `src/self_check.rs` is `--self-check` (below).
- `python/build.py` makes `payload/`: the pinned interpreter, the engine and the exact
  packages in `uv.lock`, precompiled. It leaves out uvicorn and its extras, and fails if any
  of them is in the payload.
- The data folder is Tauri's `app_data_dir()` for the identifier `io.github.blitzave.blitzave`,
  which is also the name the app's secrets are filed under in the keychain.
- **No CSP in `tauri.conf.json` on purpose.** Tauri's CSP doesn't apply to answers to custom
  schemes (the spike found this), and the engine sends its own CSP header with every page.

## Build it

```bash
cd app
uvx uv@latest run --no-project python/build.py             # the payload (needs a uv that knows Python 3.15.3)
cargo fmt --check && cargo clippy --all-targets -- -D warnings
npx --yes @tauri-apps/cli@2.13.1 build --bundles app        # target/release/bundle/macos/BlitZave.app
CI=true npx --yes @tauri-apps/cli@2.13.1 build --bundles dmg   # the .dmg (CI=true skips a Finder prompt)
```

The `.dmg` build clears the `macos/` folder, so build the `.app` again after it if you need both.
Never open the built app normally on a machine with real data: it creates its data folder
and reads the keychain. Use `--self-check`.

## Run the self-check

```bash
target/release/bundle/macos/BlitZave.app/Contents/MacOS/blitzave-app --self-check
# {"certs":true,"home":true,"save":true,"seconds_to_home":1.2,"storage":true,"storage_previous":null,"version":"0.3.0"}
```

It starts the engine on a throwaway folder with its secrets kept in that folder (never the
real keychain), opens the window on Home, and from inside the page checks that Home's
headline appears, that one save (`POST /api/categories`) reads back, and that `localStorage`
keeps a value (`storage_previous` is the last run's, so a second run shows WebKit's storage
lasts across launches). In Python it checks that httpx's certificates are inside the app.
It prints one line, exits 0 if everything passed and 1 if not (or after 20 s of silence),
stops the engine, and deletes the folder. WebKit's own files for the identifier stay in
`~/Library` (below).

`tests_app/check.py` runs this on the installed `.dmg` with more checks (no open port, no
loose files): see `tests_app/README.md`. CI runs it on every pull request.

## What the spike had that this drops

Everything iOS (`gen/apple/`, `build-rust.sh`, iOS parts of `build.py` and `build.rs`,
pydantic-core cross-builds), `spike_host.py` (the engine's real `host.py` replaces it, and
it opens Live or Demo as the data says, not always Demo), the Home probe and its
`/__spike/` route, `BLITZAVE_SPIKE_EVAL`, the iOS timing log, `app/conftest.py` (pytest
now has `testpaths = ["tests"]`) and `tauri.macos.conf.json` (one `tauri.conf.json`).
Uvicorn and its extras are no longer in the payload (about 9 MB less).

## Still true from the spike, for the next tasks

- **Signing:** with the hardened runtime on, macOS refuses a `libpython` signed differently
  from the app ("different Team IDs"). `tauri.conf.json` has it off, which is only right for
  an unsigned build. A Developer ID build must sign `libpython` and every `.so` in `Resources/`
  with the same identity.
- **Rust 1.93 on macOS 27:** a release build fails unless `Cargo.toml` leaves build-time
  tools unstripped (the `build-override`). Re-check on each Rust upgrade.
- **iOS never quits an app,** so the engine's `stop()` may never run there. Nothing may
  depend on it.
- **WebKit keeps a few files of its own** under `~/Library/WebKit/<id>/` and
  `~/Library/Caches/<id>/` (salts, empty caches). They go on the loose-files list.
- Quitting with ⌘Q runs the engine's shutdown; a `kill` doesn't.
