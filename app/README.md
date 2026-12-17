# BlitZave as an app: the Phase 0 spikes

> **Throwaway.** Phase 0 of `DESIGN-app.md` (workspace root), on its own branches
> (`app-spike-mac`, then `app-spike-ipad` on top). It touches nothing outside `app/` and isn't
> meant to merge as it is. It answers one question: can the engine we have run inside an app,
> with Home on screen through `blitzave://` and no port open, within the budget? Spike A asks
> it on the Mac, Spike B on the iPad. One shell serves both.

**Spike A, the Mac. Answer: yes, except memory.** Home draws in under a second, the download is 28 MB, and the
app opens no socket at all. Memory is over budget because of the Home page itself, not
Python or WebKit (see below).

## What it is

```
BlitZave.app
├── Contents/MacOS/blitzave-app        the shell: Tauri 2, about 250 lines of Rust
├── Contents/Frameworks/libpython3.15.dylib
└── Contents/Resources/python/lib/python3.15/
    ├── …                              Python 3.15.3's standard library, trimmed
    └── site-packages/                 the engine and its locked packages, unchanged
```

- `src/lib.rs` opens one window on `blitzave://localhost/` and answers that scheme. The Mac
  starts it from `src/main.rs`; on iOS, Xcode's `main.mm` does.
- `src/python.rs` starts Python inside the same process and passes each request to it.
  It uses Python's own start-up API (PEP 741), isolated: no `PYTHONPATH`, no `PYTHONHOME`,
  no user folders, no `.pyc` written inside the app.
- `python/spike_host.py` runs each request through the CLI's own FastAPI app as an ASGI call,
  on one event loop. It always opens Demo, the way `blitzave --demo` does: a temporary
  folder and a keychain in memory. It can't reach real data.
- `python/build.py` makes `payload/`: the interpreter, the engine and the exact packages in
  `uv.lock`, precompiled.

The engine needed **no changes**. It runs exactly as the CLI runs it, minus uvicorn's server.

## Run it on the Mac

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

## Spike A results (2026-12-16, Apple silicon, macOS 27.0.1)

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

## What Spike A found that Phase 1 needs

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

## Spike B, the iPad

**Answer: yes, except memory, on a real iPad.** CPython 3.15 runs inside the same Tauri shell
on iPadOS, with `pydantic-core` built for iOS by us. On an iPad Air 11-inch (M3), iPadOS 27.2.1,
Home draws on Demo through `blitzave://` in 0.75 s, and the engine is unchanged. Memory is over
budget for the same reason as on the Mac: the Home page inside WebKit.

```
BlitZave.app (iOS, flat)
├── BlitZave                            the same shell, built for iOS
├── Frameworks/
│   ├── Python.framework                Python 3.15.3's official iOS build, from python.org
│   └── 56 more frameworks              one per compiled module, as iOS requires (pydantic-core too)
└── python/lib/python3.15/
    ├── …                               the standard library, trimmed, precompiled
    └── site-packages/                  the engine and its locked packages, minus uvicorn's extras
```

- `gen/apple/` is the Xcode project. Tauri generated it (`tauri ios init`), and two edits
  are ours, in `project.yml`: Python's framework is linked and embedded, and an "Install
  Python" step runs Python's own recipe (`Python.xcframework/build/utils.sh`).
- `gen/apple/build-rust.sh` builds the shell for Xcode, in place of Tauri's own step (finding 2).
- `python/build.py --ios` makes `payload-ios/`: Python's framework with its standard library
  trimmed and precompiled, and the packages for each platform. It also builds `pydantic-core`
  for the simulator and for devices.

## Run it on the iPad

```bash
# Python's iOS framework, checked against its release manager's signature
curl -O https://www.python.org/ftp/python/3.15.3/python-3.15.3-iOS-XCframework.tar.gz
curl -O https://www.python.org/ftp/python/3.15.3/python-3.15.3-iOS-XCframework.tar.gz.sigstore
uvx sigstore verify identity --bundle python-3.15.3-iOS-XCframework.tar.gz.sigstore \
    --cert-identity hugo@python.org --cert-oidc-issuer https://github.com/login/oauth \
    python-3.15.3-iOS-XCframework.tar.gz
# unpack it to app/target/downloads/python-ios/, and pydantic-core 2.50.1's sdist (its
# sha256 is in uv.lock) to app/target/downloads/pydantic-core-src/, then:
rustup target add aarch64-apple-ios aarch64-apple-ios-sim
cd app
uv run --no-project python/build.py --python "$(uvx uv@latest python find 3.15.3)" \
    --ios target/downloads/python-ios/Python.xcframework \
    --pydantic-core target/downloads/pydantic-core-src/pydantic_core-2.50.1
open gen/apple/blitzave-app.xcodeproj    # pick an iPad or a simulator, then Run
```

In a debug build the shell's timings go to the system log, tagged `[stderr]`, under the app's
ID. For a real iPad, pick it as the destination and your team under Signing & Capabilities
(or give `xcodebuild` `DEVELOPMENT_TEAM=<team> -allowProvisioningUpdates`). There the timings
are in `tmp/spike-timings.log`, in the app's container:

```bash
xcrun devicectl device copy from --device <iPad> --domain-type appDataContainer \
    --domain-identifier io.github.blitzave.spike --source tmp/spike-timings.log --destination .
```

## Spike B results (2026-12-16, iPad Air 11-inch (M3), iPadOS 27.2.1, Xcode 27.2)

A release build, signed with a free Personal Team.

| Measure | Budget | Spike B | |
|---|---|---|---|
| Home on screen, Demo, through `blitzave://` | yes | yes: "Almost there." (and on an iPad Air simulator, iOS 17.0) | ✅ |
| Open ports | none | none held by the app or the simulator's WebKit (`lsof`; not checked on the iPad itself) | ✅ |
| Launch to Home drawn | ≤ 1.5 s on a recent iPad | **0.72–0.76 s** warm (6 launches), 1.25 s on the first launch after installing | ✅ |
| Download | ≤ 60 MB | about 27 MB (the release build, zipped as an `.ipa`; 82 MB installed) | ✅ |
| Memory | ≤ 150 MB | was **321 MiB** with Home's dots moving (page 165, GPU 85), 207 held still; **131–133 MiB** with both glows dropped (page 49, GPU 12) | ✅ after the glow removal |

**Where the start-up time goes** (the iPad, warm): Python starts in 35 ms, importing the engine
takes 250 ms, rebuilding Demo's household 255 ms, and the page and its API calls about 60 ms.
Live won't rebuild a household, so a real Home should come in around 0.5 s. The times count
from the shell's start: iOS's own work before that (starting the process, loading
Python.framework) never reaches the log. The simulator, on the Mac's chip, was slower:
1.01–1.07 s warm.

**How it was measured.** iOS hides a release build's log text on a device, so on iOS the shell
also writes its timings to `tmp/spike-timings.log` in the app's container, and
`devicectl device copy from` fetches it. Memory is each process's physical footprint (what iOS
counts before it stops an app), from Instruments' Activity Monitor template.

**Size** (the release build for devices, 82 MB installed): the standard library 26 MB, the
packages 19 MB (pydantic 4.4 MB is the largest), Python.framework 6 MB, the 56 module
frameworks 24 MB, the shell 7.8 MB.

**Memory.** Python, the engine and the shell take 66 MiB, well inside the budget. The rest is
Home's two decorative glows, on both the iPad and the Mac: the ring's moving dots and the
blurred background glow. This iPad has Reduce Motion on, so the dots held still at first
(207 MiB); with them moving, as for most people, it's 321 MiB. The simulator's 32 MB for
WebKit's page was misleading: don't judge memory there. The full breakdown and the options
are in TODOS (P1.18, Home's memory). The maintainer dropped both glows (2026-12-16): Home
is now 131–133 MiB on this iPad and about 131 MB on the Mac (release app 74 + WebKit).

To measure one change without editing the UI, `BLITZAVE_SPIKE_EVAL` holds a script the
shell runs in the page once it loads (for example, a style that hides the background glow).
On the Mac, set it in the environment; on the iPad, pass it to
`devicectl device process launch -e '{"BLITZAVE_SPIKE_EVAL": "..."}'`. Then read each process's
footprint with `footprint -p` (Mac) or Instruments' Activity Monitor template (iPad: run any
`devicectl` command first, or Instruments may call the iPad offline). Keep the Mac unlocked
and the window visible: macOS stops animations in a hidden window.

## What Spike B found

1. **Risk 1 and risk 2 in the design hold up, on a real iPad.** `pydantic-core` builds for
   both iOS targets, and CPython 3.15 starts inside Tauri on iPadOS with the same PEP 741
   settings as the Mac, plus two of Python's own iOS ones (UTF-8 mode, output to the system
   log). The engine needed no change for iOS either.
2. **Tauri's command line fights a working Mac, and the spike goes around it.**
   - `tauri ios init` installed `libimobiledevice` through Homebrew without asking. Homebrew
     then installed or upgraded 12 other packages (its libraries, plus xz, sqlite, openssl@3,
     icu4c and others) and cleaned out old versions and caches. It also insists
     on CocoaPods (installed with `sudo gem`) even when the app has no pods. The spike ran it
     once with empty stand-ins for `pod` and `gem` on the path.
   - `tauri ios build` refuses a simulator build when the newest simulator installed (here
     26.5) is older than Xcode's SDK (27.3). Xcode itself is fine with that.
   - Its Xcode step only works while `tauri ios build` is running. So the spike builds with
     Xcode alone: `build-rust.sh` runs `cargo` and puts the library where Xcode links it.
   - **For Phase 1 and 3:** keep the Xcode project in the repo (it's small) and build it with
     `xcodebuild` and our own script. Use Tauri's command line for the Mac bundle only.
3. **maturin won't cross-compile to iOS from a Mac** (1.16: it takes the build as native and
   checks the Mac's Python). Plain `cargo build`, with PyO3 told the Python version and
   linked against Python's framework, does it in two minutes per target. `build.py` keeps
   the recipe. It's one more thing to pin and rebuild for each `pydantic-core` update.
4. **Python's iOS framework ships its standard library as source.** With `.pyc` writing off,
   every launch would compile it again. `build.py` precompiles it with the Mac's 3.15, which is
   the same bytecode, and trims it as on the Mac.
5. **uvicorn's compiled extras don't belong in the app** (PyPI has no iOS wheel for most of
   them, and the app runs no server). The iPad leaves them out. The Mac could too: about 9 MB.
6. **The UI says "laptop".** "This laptop", "Runs on this laptop", "Everything here stays on
   this laptop", "run `blitzave`" in the Demo banner, and "Check for updates", which the iOS
   app must never offer (App Review 2.5.2). UI copy for Phase 3, from a fact the engine
   reports (which device this is).
7. **Writes are refused from the app's origin**, as on the Mac (engine change 3).
8. **A real iPad needed four steps from its owner:** Developer Mode on (and a restart), the
   Apple ID in Xcode, trusting the developer profile in Settings, and an unlocked screen
   (iOS won't launch an app on a locked iPad, so auto-lock stopped the first timing run). A
   free Personal Team signed the app and all 57 frameworks with one identity, and that's
   enough to run it for 7 days.
9. **iOS never quits the app.** It suspends it and later kills it, so the engine's shutdown
   never runs. Eight Demo folders were left in the app's own `tmp/` (iOS empties it by
   itself). The real app must treat every stop as a kill, which SQLite's write-ahead log
   already survives, and save anything else when the app leaves the front.
10. **The app icon is BlitZave's mark** (`docs/assets/mark.svg`), squared for an app icon in
    `icons/app-icon.svg`. `tauri icon` draws every size from it, but leaves an alpha channel on
    the iOS ones, which the App Store refuses; Pillow flattened them here. The real build
    should do that step itself.
11. **What just worked:** Tauri's `blitzave://` scheme on WKWebView for iOS; the window
   created in `setup`; Python's `utils.sh` turning each `.so` into a signed framework; the
   `.fwork` loader finding `pydantic-core`; Demo's temporary folder in the app's own
   container; `sqlite3` from Python's iOS build.

## Not tried here

- Live and the real keychain (the spikes only open Demo), links out of the app (they go
  nowhere), menus, file dialogs, updates, sleep and wake, rotation and split view on the iPad,
  and Windows and Linux.

The app ID is `io.github.blitzave.spike`, so nothing it leaves behind is mistaken for the real
app's (`io.github.blitzave.blitzave`).
