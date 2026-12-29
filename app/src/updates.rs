//! BlitZave keeps itself up to date (DESIGN-app.md, Updates). It asks GitHub for
//! the newest release when it opens and once a day after, downloads it quietly,
//! and puts it in place as the app quits, never while it's being used.
//!
//! Nothing is asked before the page has said so, once (`told`): in setup, or in
//! one line on Home for someone already set up. Settings turns it off. The menu's
//! "Check for Updates…" works either way.
//!
//! Tauri's updater does the risky parts: a file that isn't signed with BlitZave's
//! own key, or isn't newer, is refused, and the two apps change places in one
//! step, so an interrupted update leaves a whole app, the old one or the new one.
//! What it learns and what was picked is said on blitzave://localhost/app/updates,
//! which the engine never sees, as title_bar.rs does for the look.

use std::ffi::CString;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, SystemTime};

use serde_json::{Value, json};
use tauri::http::{Method, Request, Response, StatusCode};
use tauri::menu::MenuItem;
use tauri::{AppHandle, Wry};
use tauri_plugin_updater::{Update, UpdaterExt};

use crate::handover;

const DAY: Duration = Duration::from_secs(24 * 60 * 60);
/// How often the clock is looked at. A Mac that sleeps stops a long wait.
const LOOK_AGAIN: Duration = Duration::from_secs(60);
/// For the whole download, on a slow line.
const TIMEOUT: Duration = Duration::from_secs(20 * 60);
const FILE: &str = "updates.json";
pub const MENU_CHECK: &str = "Check for Updates…";
const MENU_READY: &str = "Restart to Update";

/// The folder updates.json is in. Set only when this copy can update itself.
static FOLDER: OnceLock<PathBuf> = OnceLock::new();
/// The new version, downloaded and its signature checked, waiting for the app to quit.
static READY: Mutex<Option<(Update, Vec<u8>)>> = Mutex::new(None);
/// Held while GitHub is asked, so the menu and the daily look never overlap.
static LOOKING: Mutex<()> = Mutex::new(());
static MENU_ITEM: OnceLock<MenuItem<Wry>> = OnceLock::new();

/// The menu's item, kept so its words can change once a version is ready.
pub fn keep_menu_item(item: MenuItem<Wry>) {
    MENU_ITEM.set(item).ok();
}

/// Called once, as the app opens. `folder` is the user's data folder.
pub fn start(app: AppHandle, folder: PathBuf) {
    if !can_replace_itself() {
        return;
    }
    let version = app.package_info().version.to_string();
    let last = read(&folder)["version"].as_str().map(str::to_string);
    if last.as_deref() != Some(version.as_str()) {
        // The first time there is no last version, and nothing to say.
        write(
            &folder,
            json!({ "version": version, "news": last.is_some() }),
        );
    }
    FOLDER.set(folder).ok();
    std::thread::spawn(move || {
        let mut looked: Option<SystemTime> = None;
        loop {
            // A clock set back counts as a day gone by.
            let due = looked.is_none_or(|at| at.elapsed().map_or(true, |gone| gone >= DAY));
            if due && allowed() && READY.lock().unwrap().is_none() {
                looked = Some(SystemTime::now());
                if let Err(e) = look(&app) {
                    eprintln!("no update this time: {e}"); // tried again tomorrow
                }
                if !allowed() {
                    // Turned off while it was downloading.
                    READY.lock().unwrap().take();
                    show_in_menu();
                }
            }
            std::thread::sleep(if looked.is_none() {
                Duration::from_secs(2) // the page is about to say it
            } else {
                LOOK_AGAIN
            });
        }
    });
}

/// The page has said that BlitZave updates itself, and it hasn't been turned off.
fn allowed() -> bool {
    FOLDER.get().is_some_and(|folder| {
        let saved = read(folder);
        saved["told"] == true && saved["automatic"] != false
    })
}

/// Asks GitHub once, and downloads a newer version if there is one. True if one
/// is ready to go in.
fn look(app: &AppHandle) -> Result<bool, tauri_plugin_updater::Error> {
    let _one_at_a_time = LOOKING.lock().unwrap();
    if READY.lock().unwrap().is_some() {
        return Ok(true);
    }
    let found = tauri::async_runtime::block_on(async {
        let updater = app.updater_builder().timeout(TIMEOUT).build()?;
        let Some(update) = updater.check().await? else {
            return Ok(None);
        };
        let bytes = update.download(|_, _| {}, || {}).await?;
        Ok::<_, tauri_plugin_updater::Error>(Some((update, bytes)))
    })?;
    let ready = found.is_some();
    *READY.lock().unwrap() = found;
    show_in_menu();
    Ok(ready)
}

fn show_in_menu() {
    let ready = READY.lock().unwrap().is_some();
    if let Some(item) = MENU_ITEM.get() {
        let _ = item.set_text(if ready { MENU_READY } else { MENU_CHECK });
    }
}

/// The menu's item was chosen: the one time an update speaks in a window.
pub fn asked(app: &AppHandle) {
    let app = app.clone();
    // Not on the thread that draws the window: this waits for GitHub.
    std::thread::spawn(move || {
        if READY.lock().unwrap().is_some() {
            return app.request_restart(); // the item said "Restart to Update"
        }
        let version = app.package_info().version.to_string();
        if FOLDER.get().is_none() {
            return tell(
                "This copy can't update itself.",
                "Move BlitZave to your Applications folder and open it from there.",
            );
        }
        match look(&app) {
            Ok(true) => {
                let now = rfd::MessageDialog::new()
                    .set_title("A new version is ready.")
                    .set_description(
                        "It goes in when you quit. Or restart now, which takes a moment.",
                    )
                    .set_buttons(rfd::MessageButtons::OkCancelCustom(
                        "Restart Now".into(),
                        "Later".into(),
                    ))
                    .show();
                if now == rfd::MessageDialogResult::Custom("Restart Now".into()) {
                    app.request_restart();
                }
            }
            Ok(false) => tell(
                "You have the newest BlitZave.",
                &format!("Version {version}."),
            ),
            Err(e) => {
                eprintln!("no update this time: {e}");
                tell(
                    "BlitZave couldn't check just now.",
                    "Nothing changed. Try again when you're online.",
                );
            }
        }
    });
}

fn tell(headline: &str, line: &str) {
    rfd::MessageDialog::new()
        .set_title(headline)
        .set_description(line)
        .show();
}

/// Puts the new version in place, if one is waiting. The last thing the app
/// does, after the engine has stopped; `secrets` were read before that.
pub fn install(service: &str, secrets: handover::Secrets) {
    let Some((update, bytes)) = READY.lock().unwrap().take() else {
        return;
    };
    // Asked again: the folder may have changed since the app opened, and the
    // updater would ask for an administrator's password.
    if !can_replace_itself() {
        return;
    }
    match update.install(bytes) {
        Ok(()) => handover::give(service, secrets),
        Err(e) => eprintln!("the update didn't go in, this version stays: {e}"),
    }
}

/// True if a new version is waiting for the app to quit.
pub fn waiting() -> bool {
    READY.lock().unwrap().is_some()
}

/// The page's questions and choices. None when the request is for something else.
pub fn answer(app: &AppHandle, request: &Request<Vec<u8>>) -> Option<Response<Vec<u8>>> {
    let what = request.uri().path().strip_prefix("/app/updates")?;
    let get = request.method() == Method::GET;
    let Some(folder) = FOLDER.get() else {
        // The development app, a self-check, or a copy that can't replace itself.
        return Some(match (get, what) {
            (true, "") => reply(StatusCode::OK, &json!({ "works": false })),
            _ => reply(StatusCode::NOT_FOUND, &Value::Null),
        });
    };
    match (get, what) {
        (true, "") => {}
        (false, "/told") => write(folder, json!({ "told": true })),
        (false, "/seen") => write(folder, json!({ "news": false })),
        (false, "/on") => write(folder, json!({ "automatic": true, "told": true })),
        (false, "/off") => {
            write(folder, json!({ "automatic": false, "told": true }));
            READY.lock().unwrap().take(); // off means this one doesn't go in either
            show_in_menu();
        }
        (false, "/restart") if waiting() => app.request_restart(),
        _ => return Some(reply(StatusCode::NOT_FOUND, &Value::Null)),
    }
    let saved = read(folder);
    let ready = READY
        .lock()
        .unwrap()
        .as_ref()
        .map(|(u, _)| u.version.clone());
    Some(reply(
        StatusCode::OK,
        &json!({
            "works": true,
            "automatic": saved["automatic"] != false,
            "told": saved["told"] == true,
            "news": saved["news"] == true,
            "ready": ready,
        }),
    ))
}

fn reply(status: StatusCode, body: &Value) -> Response<Vec<u8>> {
    Response::builder()
        .status(status)
        .header("content-type", "application/json")
        .header("cache-control", "no-store")
        .body(body.to_string().into_bytes())
        .expect("a fixed answer is always valid")
}

/// What was picked, or nothing yet. A file that can't be read counts as nothing.
fn read(folder: &Path) -> Value {
    std::fs::read(folder.join(FILE))
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_else(|| json!({}))
}

/// Changes these keys and keeps the rest. Moved into place whole, so a crash
/// never leaves half a file.
fn write(folder: &Path, changes: Value) {
    static ONE_AT_A_TIME: Mutex<()> = Mutex::new(());
    let _held = ONE_AT_A_TIME.lock().unwrap();
    let mut saved = read(folder);
    for (key, value) in changes.as_object().into_iter().flatten() {
        saved[key] = value.clone();
    }
    let temp = folder.join(format!("{FILE}.tmp"));
    let done = std::fs::create_dir_all(folder)
        .and_then(|()| std::fs::write(&temp, saved.to_string()))
        .and_then(|()| std::fs::rename(&temp, folder.join(FILE)));
    if let Err(e) = done {
        eprintln!("couldn't save the update choice: {e}");
    }
}

/// Whether this copy may be swapped for a newer one without asking anybody: it's
/// an app in a folder this person can write to. Not one on the disk image, nor
/// one macOS runs from a hidden read-only place because it was never moved.
fn can_replace_itself() -> bool {
    let Some(bundle) = std::env::current_exe().ok().and_then(|exe| {
        exe.ancestors()
            .find(|folder| folder.extension().is_some_and(|e| e == "app"))
            .map(Path::to_path_buf)
    }) else {
        return false;
    };
    writable(&bundle) && bundle.parent().is_some_and(writable)
}

fn writable(path: &Path) -> bool {
    use std::os::unix::ffi::OsStrExt;
    CString::new(path.as_os_str().as_bytes())
        .is_ok_and(|path| unsafe { libc::access(path.as_ptr(), libc::W_OK) } == 0)
}
