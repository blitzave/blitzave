# BlitZave as an app: Spike A, the Mac

> **Throwaway.** Phase 0 of `DESIGN-app.md` (workspace root), on its own branch. It touches
> nothing outside `app/` and isn't meant to merge as it is. It answers one question: can the
> engine we have run inside a Mac app, with Home on screen through `blitzave://` and no port
> open, within the budget?

**Answer: yes, except memory.** Home draws in under a second, the download is 28 MB, and the
app opens no socket at all. Memory is over budget because of the Home page itself, not
Python or WebKit (see below).

## What it is

```
BlitZave.app
├── Contents/MacOS/blitzave-app        the shell: Tauri 2, about 250 lines of Rust
├── Contents/Frameworks/libpython3.15.dylib
└── Contents/Resources/
    ├── python/                        Python 3.15.3's standard library, trimmed
    └── site-packages/                 the engine and its locked packages, unchanged
```

- `src/main.rs` opens one window on `blitzave://localhost/` and answers that scheme.
- `src/python.rs` starts Python inside the same process and passes each request to it.
  It uses Python's own start-up API (PEP 741), isolated: no `PYTHONPATH`, no `PYTHONHOME`,
  no user folders, no `.pyc` written inside the app.
- `python/spike_host.py` runs each request through the CLI's own FastAPI app as an ASGI call,
  on one event loop. It always opens Demo, the way `blitzave --demo` does: a temporary
  folder and a keychain in memory. It can't reach real data.
- `python/build.py` makes `payload/`: the interpreter, the engine and the exact packages in
  `uv.lock`, precompiled.

The engine needed **no changes**. It runs exactly as the CLI runs it, minus uvicorn's server.

## Run it

```bash
uvx uv@latest python install 3.15.3 --no-bin
cd app
uv run --no-project python/build.py --python "$(uvx uv@latest python find 3.15.3)"
cargo run                                              # a window, with timings in the terminal
npx --yes @tauri-apps/cli@2.13.1 build --bundles app   # target/release/bundle/macos/BlitZave.app
CI=true npx --yes @tauri-apps/cli@2.13.1 build --bundles dmg
```

`CI=true` skips the step where the `.dmg` script asks Finder to arrange its window, which
needs a permission the terminal doesn't have. CI skips it the same way.

## Results (2026-12-16, Apple silicon, macOS 27.0.1)

| Measure | Budget | Spike A | |
|---|---|---|---|
| Home on screen, Demo, through `blitzave://` | yes | yes: "Almost there." | ✅ |
| Open ports | none | **no socket of any kind** held by the app; nothing listening in WebKit's helpers either | ✅ |
| Launch to Home drawn | ≤ 1 s | 0.89–0.92 s (5 launches); 1.10 s on the first launch after a build | ✅ (just) |
| Download | ≤ 60 MB | 27.8 MB `.dmg` (90 MB installed) | ✅ |
| Memory | ≤ 150 MB | app 76 MB + WebKit about 165 MB = **about 240 MB** | ❌ |

**Where the start-up time goes** (a warm launch): Python starts in 105 ms, importing the engine
takes 285 ms, rebuilding Demo's household takes 300 ms, and the page, its modules and the API
calls take about 120 ms. Live won't rebuild a household, so a real Home should come in around
0.6 s. The page asks for `/` as soon as the window opens and waits for the engine.

**Where the memory goes.** Measured with `footprint`:

| | Near-empty page (`/api/health`) | Home |
|---|---|---|
| The app (Python, engine, shell) | 83 MB (debug build) | 76 MB |
| WebKit's page process | 25 MB | 117–145 MB |
| WebKit's GPU process | 10 MB | 33–39 MB |
| WebKit's network process | 6 MB | 6 MB |

So the app plus WebKit's floor is about 117 MB, inside the budget. The Home page adds about
110 MB to WebKit's page process and 25 MB to its GPU process. That's the UI's cost, and Safari
would pay the same for the CLI. The ring's glow canvas is the first suspect. To look at in
Phase 1, before the budget is judged.

**Size.** Of the 90 MB installed: the standard library 36 MB, packages 31 MB (uvicorn and its
compiled extras are about 9 MB of that, and the app doesn't need them), libpython 13 MB, the
shell 9 MB.

## What it found that Phase 1 needs

1. **Writes are refused from the app's origin.** Reads work, but a `POST` from
   `blitzave://localhost` gets a 403 from `same_origin_writes`, which only knows
   `http://<host>`. That's engine change 3 in the design. Until then the spike can show
   everything and change nothing.
2. **Nested signing is real** (the design's "prove, not assume"). With the hardened runtime on,
   macOS refused the ad hoc signed `libpython3.15.dylib`: "different Team IDs". The spike turns
   the hardened runtime off, which is only right for an unsigned build. A Developer ID build
   must sign libpython and every `.so` in `Resources/` with the same identity, hardened
   runtime on.
3. **Rust 1.93 on macOS 27.** A release build failed: the system loader refused the build's
   own stripped macro libraries ("mis-aligned LINKEDIT string pool"). `Cargo.toml` turns off
   stripping for them. Phase 1 should pin a toolchain (`rust-toolchain.toml`, already in the
   plan) and check whether a newer Rust fixes it.
4. **WebKit keeps a few files of its own:** about 300 KB under `~/Library/WebKit/<app id>/` and
   `~/Library/Caches/<app id>/` (salts, empty caches, resource-load statistics). None of the
   Demo household was in them (searched for account names, the headline and API fields). These
   go on the "places the OS itself uses" list for the loose-files check.
5. **Quitting:** ⌘Q runs the engine's shutdown and deletes the Demo folder. A `kill` doesn't,
   as expected. The real app's data isn't temporary, so this only matters for Demo.
6. **What just worked:** PyO3 0.30 against Python 3.15; `pydantic-core`'s macOS wheel for 3.15;
   python-build-standalone's `libpython` moved into `Frameworks/` with an `@rpath` name; ES
   modules, CSP and `fetch()` over a custom scheme in WKWebView; FastAPI's static files and
   API through one ASGI call.

## Not tried here

Live and the real keychain (the spike only opens Demo), links out of the app (they go nowhere),
menus, file dialogs, updates, sleep and wake, Windows and Linux, and the iPad (Spike B). The
app ID is `io.github.blitzave.spike`, so nothing it leaves behind is mistaken for the real
app's (`io.github.blitzave.blitzave`).
