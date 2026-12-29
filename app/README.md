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
- `src/files.rs` is the Save window (below). `src/menu.rs` is the menu bar (below). `src/links.rs` is what happens to links that leave the app
  (below).
- `src/python.rs` starts Python inside the process with PEP 741's settings (isolated: no
  `PYTHONPATH`, no user folders, no `.pyc` written inside the app), imports `blitzave.host`
  once, and passes each request to `host.handle()`. If Python raises, the answer is a plain 500.
- `src/screens.rs` and `src/screen.html`: when the engine can't start, every request is
  answered (503, with its own strict CSP) by one of two calm screens built from the one
  template. `python::start` says which: `StartError::NewerData` (the data was last opened by a
  newer BlitZave, `host.NewerData`: a link to the newest release, nothing else) or
  `StartError::Failed` (a details box with the app's version, macOS and arch, and the engine's
  `errorlog.describe`: exception types and frames, never a message, a path or the data folder;
  a Copy button and a link to a new GitHub issue). The one script on the page copies the
  details.
- `src/self_check.rs` is `--self-check` (below).
- `src/native.js` runs before each page and takes away what gives a web page inside a Mac app
  away: WebKit's right-click menu with Reload in it (it stays in text fields and on selected
  text), links that drag, text in buttons that selects, the whole page bouncing. The pages
  themselves don't change.
- `src/title_bar.rs`: the window's header is macOS's own, so its buttons, dragging, zoom and full
  screen are what they are in any Mac app. It has the sidebar's color. When Light or Dark is
  picked in Settings, `native.js` says so on `blitzave://localhost/window/`, which the engine
  never sees.
- `src/updates.rs` keeps the app up to date with Tauri's updater: it asks GitHub's newest
  release for `latest.json` as the app opens and once a day, once the page has said so, and
  puts the new version in as the app quits. The page asks and chooses on
  `blitzave://localhost/app/updates`, which the engine never sees; the choice is in
  `updates.json` in the data folder. A copy that can't be replaced without an administrator's
  password (on the disk image, say) never tries. Neither do debug builds and self-checks.
- `src/handover.rs`: without Apple's signature macOS takes each version for another app, and
  would ask for the Mac's password before it read the last one's keychain entries. So the old
  version passes them through a pipe to the new one (`blitzave-app --adopt`).
- The window has that color from the first moment, light or dark as the Mac is, so it opens
  without a flash.
- `src/dev.rs` and `src/reload.py` are the development app (below). Only debug builds have them.
- `icons/`: `app-icon.svg` is BlitZave's, `dev-icon.svg` the development app's, on Apple's icon
  grid. `icon.icns`, `icon.png` and `dev.icns` are made from them.
- `python/build.py` makes `payload/`: the pinned interpreter, the engine and the exact
  packages in `uv.lock`, precompiled. It leaves out uvicorn and its extras, and fails if any
  of them is in the payload.
- The data folder is Tauri's `app_data_dir()` for the identifier `io.github.blitzave.blitzave`,
  which is also the name the app's secrets are filed under in the keychain.
- **No CSP in `tauri.conf.json` on purpose.** Tauri's CSP doesn't apply to answers to custom
  schemes (the spike found this), and the engine sends its own CSP header with every page.

## Native basics

- **One running copy** (`tauri-plugin-single-instance`, registered first). Opening BlitZave
  while it runs brings the existing window forward (unminimize, show, focus) and the second
  copy exits. The plugin keeps a Unix socket `/tmp/io_github_blitzave_blitzave_si.sock`
  (macOS) while the app runs. It's a local file, not a network port (`lsof -i` doesn't list
  it): a program on this Mac that connects can only bring the window forward.
- **The window keeps its size and position** (`tauri-plugin-window-state`). It writes
  `~/Library/Application Support/io.github.blitzave.blitzave/.window-state.json` when the app
  quits: for the window `main` only its width, height, x, y, maximized, visible, decorated and
  fullscreen. No money data, no URLs. (On macOS Tauri's config folder is the same folder as the
  data folder.)
- **Menu** (`src/menu.rs`, written out in full). BlitZave: About, **Settings… ⌘,** (the page goes
  to `#/settings`), Services, Hide, Hide Others, Show All, Quit. File: Close Window ⌘W.
  Edit: Undo, Redo, Cut, Copy, Paste, Select All. View: **Sync ⌘R** (clicks the page's
  `#sync-btn`; a disabled button ignores it, so nothing happens during a sync), Enter Full
  Screen. Window: Minimize, Zoom, Bring All to Front, and macOS lists the window there. No Help
  menu yet. Nothing reloads the page on ⌘R. The menu reaches the page with a one-line `eval`;
  the page gets no Tauri commands and no capabilities.
- **Links.** The window never leaves `blitzave://`. An `http`, `https` or `mailto` link opens
  in the default browser through `tauri_plugin_opener::open_url`, both a plain link
  (`on_navigation`) and a `target="_blank"` or `window.open` link (`on_new_window`, answered
  Deny). Any other scheme does nothing. Only the opener's function is used, not the plugin:
  registering the plugin would inject a script into the page and add commands for it.
- **Export saves where you choose** (`src/files.rs`). The sidebar's Export link is
  `<a href="/api/export" download>`. WebKit can't re-fetch a `blitzave://` URL for a download,
  so the download fails at once and wry reports `DownloadEvent::Finished { success: false }`
  (never `Requested`) on the main thread. That is the cue: a thread of ours asks the engine for
  the same URL, shows the Mac's Save window suggesting the engine's file name, and writes the
  file there. Cancel writes nothing. No copy goes to Downloads or a temp folder (WebKit wrote
  nothing). The dialogs are `rfd`'s blocking calls, shown from our own thread (rfd hops to the
  main thread itself), never from the WebKit callback. `rfd` is the crate under
  `tauri-plugin-dialog`, used directly: the plugin's dialog handle exists only once the plugin
  is registered, and registering it injects a script that replaces the page's `confirm()` and
  `alert()` and adds commands for the page.
- **Import's file picker** needs nothing from the shell: wry opens the Mac's Open window for
  `<input type="file">` by itself. It ignores `accept`, so every file is offered, and the first
  screen says calmly if the file chosen isn't an export. (Limiting it to `.json` would need a
  script injected into the page from outside the page's code; not worth it.)
- **A self-check skips single-instance and window-state** (it must not touch the real app's
  socket or config folder) and records outside links instead of opening them.

## Work on it: the development app

```bash
cd app && uvx uv@latest run --no-project python/dev.py
```

It opens "BlitZave Dev" (the blue icon), which runs the engine and its pages from `../src` and shows each change
once it is saved. The first run also makes `payload/` and compiles everything, which takes a few
minutes.

| You change | What happens |
|---|---|
| a page (`src/blitzave/web/`) | The window reloads, on the same page. |
| the engine (the rest of `src/blitzave/`) | The new engine takes over inside the open window, which then reloads. If the new code can't be imported, the one that works goes on, and the error is in the terminal. |
| the shell (`app/src/`, `Cargo.toml`, `tauri.conf.json`) | It is rebuilt, then opens again. If it doesn't compile, the open window stays. |
| `uv.lock` | Nothing until you run the command again, which remakes `payload/`. |

- After a change to the shell it comes back as it was: in front if you were using it, otherwise behind, without
  taking the keyboard from your editor. (With Stage Manager on, "behind" is the strip at the side.)
  Closing BlitZave Dev, or `Ctrl+C`, ends the command too.
- **It never meets real data.** Its app ID is `io.github.blitzave.blitzave.dev`, its data is in
  `target/dev/data/`, and its secrets are in a file there, not in the keychain. A debug build has
  no code that finds the real ones (`places()` in `src/lib.rs`). It opens on the made-up Demo
  household, which starts over every time the app opens or the engine changes, so what you type
  in it doesn't last.
  Don't connect a real bank in it.
- The command leaves the app at `target/dev/BlitZave Dev.app`. Opened by a double-click or from the
  Dock, it shows page and engine changes too. Only shell changes need the command.
- `python/dev.py` builds and opens; `src/dev.rs` watches the files. `tests_app/check.py` fails if
  any of `src/dev.rs` is in the app people install.

## Build it

```bash
cd app
uvx uv@latest run --no-project python/build.py             # the payload (needs a uv that knows Python 3.15.3)
cargo fmt --check && cargo clippy --all-targets -- -D warnings
npx --yes @tauri-apps/cli@2.13.1 build --bundles app        # target/release/bundle/macos/BlitZave.app
mkdir -p target/release/bundle/dmg
uvx dmgbuild==1.6.7 -s dmg/settings.py -D settings=dmg/settings.py -D app=target/release/bundle/macos/BlitZave.app BlitZave target/release/bundle/dmg/BlitZave.dmg
```

`dmg/settings.py` lays out the window the `.dmg` opens, and `dmg/background.svg` is its picture. After
changing the picture, draw it again as `background.png` (640 by 400) and `background@2x.png`.
Never open the built app normally on a machine with real data: it creates its data folder
and reads the keychain. Use `--self-check`.

## Run the self-check

```bash
target/release/bundle/macos/BlitZave.app/Contents/MacOS/blitzave-app --self-check
# {"certs":true,"export":true,"home":true,"links":true,"save":true,"seconds_to_home":1.2,"storage":true,"storage_previous":null,"version":"0.3.0"}
```

`export`: the page clicks a `<a href="/api/export" download>`; the shell saves it into the
throwaway folder with no window (a self-check never shows a dialog) and checks that the file is
named as the engine named it and parses as an export (`format`, `schema_version`, `tables`).
It doesn't look in `~/Downloads`: on a person's Mac that asks for access, and nothing writes
there (WebKit's download fails before writing; see `src/files.rs`).

It starts the engine on a throwaway folder with its secrets kept in that folder (never the
real keychain), opens the window on Home, and from inside the page checks that Home's
headline appears, that one save (`POST /api/categories`) reads back, and that `localStorage`
keeps a value, and that outside links stay outside (`links`: the page clicks a plain and a
`target="_blank"` link to a made-up address; the window must stay on `blitzave://` and the
shell must have caught both URLs) (`storage_previous` is the last run's, so a second run shows WebKit's storage
lasts across launches). In Python it checks that httpx's certificates are inside the app.
It prints one line, exits 0 if everything passed and 1 if not (or after 20 s of silence),
stops the engine, and deletes the folder. WebKit's own files for the identifier stay in
`~/Library` (below).

`--self-check=newer` and `--self-check=broken` check the two screens above. Each plants
`blitzave.db` in the throwaway folder before the engine starts (a real database left at layout
version 9999, made with the Mac's `sqlite3`; or a text file), loads the screen in the window,
and prints `{"screen","untouched","private","version"}`: the headline (and, for newer, the
releases link), the planted file unchanged with no `-wal`/`-shm` beside it, and no data folder
path, `$HOME` or `$USER` anywhere in the page. The screen can't connect anywhere, so its report
leaves by a navigation the shell answers with no content. They can't click Copy or the links;
that stays for a person to try in the PR.

`tests_app/check.py` runs all three on the installed `.dmg` with more checks (no open port, no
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
  from the app ("different Team IDs"). It's on, so no other program can load itself into
  BlitZave and read its keychain entries, and `entitlements.plist` lifts only that one rule.
  A Developer ID build should drop the exception, and must sign `libpython` and every `.so` in `Resources/`
  with the same identity.
- **Rust 1.93 on macOS 27:** a release build fails unless `Cargo.toml` leaves build-time
  tools unstripped (the `build-override`). Re-check on each Rust upgrade.
- **iOS never quits an app,** so the engine's `stop()` may never run there. Nothing may
  depend on it.
- **WebKit keeps a few files of its own** under `~/Library/WebKit/<id>/` and
  `~/Library/Caches/<id>/` (salts, empty caches). They go on the loose-files list.
- Quitting with ⌘Q runs the engine's shutdown; a `kill` doesn't.
