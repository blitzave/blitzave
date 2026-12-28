# tests_app: the installed package

`check.py` installs the built Mac app the way a person would and checks what the app does to
the machine (DESIGN-app-release.md, check 7). CI runs it on a clean Mac, after the build, on
every pull request (`.github/workflows/app.yml`). It uses only Python's standard library.

| Check | What it proves |
|---|---|
| Install | The `.dmg` opens and `BlitZave.app` copies out of it, as dragging it to Applications would. |
| No development parts | The program holds none of `app/src/dev.rs`, which runs the engine from a source folder. Only debug builds have it. |
| It opens | `blitzave-app --self-check` exits 0 and Home, save, storage and certs are all true (`app/src/self_check.rs`). It runs on a throwaway data folder and never reads the keychain. |
| It doesn't open, calmly | `--self-check=newer` plants a database left by a newer BlitZave, and `--self-check=broken` plants a file that isn't a database. Each must exit 0 with `screen` (the right calm screen), `untouched` (the planted file byte for byte as it was, no `-wal` or `-shm`) and `private` (the page holds no folder path, home folder or login name) true. |
| No open port | While any of the three runs, `lsof` finds no network socket for the app, sampled every 0.2 s. |
| No loose files | Every file the run created or changed, whose path mentions `io.github.blitzave.blitzave` or "blitzave", is on the allowed list in `check.py` (WebKit's own files for the app). The self-check's throwaway folder must be gone. |
| Nothing planted elsewhere | The category the self-check saves (`self-check ` and 13 digits) and a few made-up Demo shop names appear in none of the new or changed files. Failures print the path, never the contents. |

An unexpected file isn't automatically a bug in the app: decide whether the OS made it, and
if it is harmless and the app's own, add it to `ALLOWED` with a comment saying why.

## Run it on your Mac

```bash
# 1. Build the .dmg (app/README.md, "Build it"): CI=true skips a Finder prompt.
cd app && CI=true npx --yes @tauri-apps/cli@2.13.1 build --bundles app,dmg && cd ..

# 2. Check it. Install into a throwaway folder, never your own /Applications.
mkdir -p /tmp/blitzave-check
uv run --no-project tests_app/check.py --dmg app/target/release/bundle/dmg/BlitZave_*.dmg --dest /tmp/blitzave-check
```

Close BlitZave Dev first, or its own files count as loose ones. It looks at every file under `~/Library` before and after, which takes about a minute. On a
machine in use, other programs write files whose paths say "blitzave" (an editor's logs, a
test run's temp folders), and the check reports them. Add `--ignore REGEX` (repeatable) to
skip those paths. A clean CI machine needs none.

Locally the check only reads the contents of files that mention the app or sit in the temp
folders, so it never opens your other apps' files. On CI (`CI=true`) it reads every new or
changed file.
