# Pages and journeys in the app's web engines

These tests open BlitZave's real pages in WebKit (the app's window on Mac and iPad) and
Chromium (WebView2 on Windows), and click through the journeys a person takes. They are checks
5 and 6 in `DESIGN-app-release.md`.

- `test_pages.py`: every route in `web/js/router.js`, on the made-up Demo household, in light
  and dark, at a laptop size (1280×800) and an iPad size (1180×820). Each page must draw its
  main content.
- `test_journeys.py`: first run, recategorize, set a goal, export, bring in an export, quit and
  reopen, ask Goose (a scripted model stands in for the real one) and restore a safety copy.

- `test_changes.py`: changing things in place, and what the engine holds afterwards. Filing and
  undoing, splitting, tagging, linking, a budget's steps, goals moved by drag and by keyboard,
  deletes that ask first, and setup.
- `test_reconnect.py`: the link to SimpleFIN gone, revoked or unpaid, in Live, and the way back. Only
  SimpleFIN's answers are made up.
- `test_shell.py`, `test_home_overview.py`: the sidebar, light and dark, phone tabs and Goose; and
  Home, at rest and opened.

Any console error, script error, request to anywhere but the app, or `/api` answer of 400 or
more fails the test.

## Run them

```bash
uv sync --group ui
uv run --group ui playwright install webkit chromium   # once; a few hundred MB in ~/Library/Caches/ms-playwright
uv run --group ui pytest -q tests_ui --browser webkit --browser chromium
```

Add `--headed` to watch, or `--browser webkit` to run one engine. `uv run pytest` alone runs
only the engine's own tests (`testpaths` is `tests`). Don't run two pytest runs at once: an
engine test uses a fixed port.

## How requests reach the engine

There is no server and no port. `conftest.py` starts the engine in a throwaway folder with
`host.start(folder, service, keychain_in_folder=True)`, so the real keychain is never touched.
Each browser context then has one route on `**/*`: a request to `http://blitzave.localhost/...`
is handed to `host.handle(method, url, headers, body)` and fulfilled with its status, headers
and body; any other request is aborted and fails the test. That is the path the app's window
uses. The origin is the Windows app's, which the engine accepts as its own (`APP_ORIGINS`).

## Known limits

- Playwright can't see a download when every request is routed. Chromium cancels it, WebKit never
  raises the event. So `test_4_export_is_a_json_file_the_browser_saves` asks for the export the way
  the link does and checks the answer, and `test_4_export_arrives_as_a_download` is an `xfail`
  that will start passing if Playwright ever supports it.
- Demo starts over each time it opens, so journey 6 brings an export in first (which opens Live)
  and checks the change survives a quit and reopen there.
