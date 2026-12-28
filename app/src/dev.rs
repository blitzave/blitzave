//! The development app: what every debug build is. lib.rs compiles this file
//! into debug builds only, so none of it is in the app people install.
//!
//! It runs the engine and its pages from the source folder (../src), not from
//! a packed copy, and shows a change once it is saved:
//!   a page (src/blitzave/web)      the window reloads.
//!   the rest of src/blitzave       the engine is swapped for the new one
//!                                  (python::reload), then the window reloads.
//!                                  Code that can't be imported changes
//!                                  nothing: the engine that works goes on.
//!   this program itself            python/dev.py has rebuilt it. The app quits
//!                                  with RESTART, and dev.py opens it again on
//!                                  the same page.
//!
//! It never meets real data. It has its own app ID, a data folder of its own
//! under target/ and its secrets in that folder, never in the keychain. Where
//! the real ones are is not even compiled in (lib.rs, places()).

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

use tauri::{AppHandle, Context, Manager, WebviewWindow};

use crate::{ENGINE, HOME, Places, python};

/// The exit code that asks python/dev.py to open the app again.
const RESTART: i32 = 75;
/// How often the files are looked at. It is a few hundred of them.
const EVERY: Duration = Duration::from_millis(300);
const APP: &str = env!("CARGO_MANIFEST_DIR");

/// Its own ID, so it can run beside a real BlitZave: the ID names the window's
/// remembered size and the one-copy lock. (The web view's storage goes by the
/// program's name, blitzave-app, when a program runs outside an app bundle.)
pub fn set_apart(mut context: Context) -> Context {
    let config = context.config_mut();
    config.identifier.push_str(".dev");
    config.product_name = Some("BlitZave Dev".into());
    context
}

pub fn places() -> Places {
    let app = Path::new(APP);
    Places {
        resources: app.join("payload"),
        source: Some(app.join("../src")),
        data: app.join("target/dev/data"),
        keychain_in_folder: true,
    }
}

/// How the window was when the app closed itself to open again.
pub struct Left {
    /// The page it was on.
    pub page: String,
    /// Whether it was the one in use. If not, it comes back without taking
    /// the keyboard from the editor.
    pub in_front: bool,
}

impl Left {
    /// Read once: when someone opens the app themselves there is none, and it
    /// opens in front, on Home.
    pub fn take() -> Self {
        let left = fs::read_to_string(Self::file()).unwrap_or_default();
        fs::remove_file(Self::file()).ok();
        match left.split_once('\n') {
            Some((front, page)) if page.starts_with(HOME) => Left {
                page: page.into(),
                in_front: front == "true",
            },
            _ => Left {
                page: HOME.into(),
                in_front: true,
            },
        }
    }

    fn save(window: &WebviewWindow) {
        let page = window.url().map(|url| url.to_string()).unwrap_or_default();
        let in_front = window.is_focused().unwrap_or(true);
        fs::write(Self::file(), format!("{in_front}\n{page}")).ok();
    }

    fn file() -> PathBuf {
        Path::new(APP).join("target/dev/left")
    }
}

/// Watches the files from here on. Called before Python starts, so a change
/// made while the engine is importing isn't missed.
pub fn watch(app: AppHandle) {
    let mut seen = Files::now();
    std::thread::spawn(move || {
        loop {
            std::thread::sleep(EVERY);
            let mut now = Files::now();
            if now == seen {
                continue;
            }
            // One change can touch many files (switching a git branch). Wait
            // until they hold still.
            loop {
                std::thread::sleep(EVERY);
                let later = Files::now();
                if later == now {
                    break;
                }
                now = later;
            }
            let Some(window) = app.get_webview_window("main") else {
                return; // the app is quitting
            };
            let new_engine = now.engine != seen.engine;
            // With no engine to swap (it couldn't start), start all over.
            if now.program != seen.program
                || new_engine
                    && !(ENGINE.wait().is_ok()
                        && python::reload(&places(), &app.config().identifier))
            {
                eprintln!("development build: opening the app again");
                Left::save(&window);
                if std::env::var_os("BLITZAVE_DEV_PY").is_some() {
                    app.exit(RESTART);
                } else {
                    app.request_restart(); // opened by a double-click
                }
                return;
            }
            eprintln!("development build: showing the change");
            window.reload().ok();
            seen = now;
        }
    });
}

/// When each file was last changed. A file added or removed shows too.
type Stamps = BTreeMap<PathBuf, SystemTime>;

#[derive(PartialEq)]
struct Files {
    pages: Stamps,
    engine: Stamps,
    program: Option<SystemTime>,
}

impl Files {
    fn now() -> Self {
        let (mut pages, mut engine) = (Stamps::new(), Stamps::new());
        let package = Path::new(APP).join("../src/blitzave");
        let web = package.join("web");
        collect(&web, None, &mut pages);
        collect(&package, Some(&web), &mut engine);
        let program = std::env::current_exe().and_then(fs::metadata);
        Files {
            pages,
            engine,
            program: program.and_then(|file| file.modified()).ok(),
        }
    }
}

/// Every file under `folder`, except those under `skip`, hidden files (an
/// editor's own) and Python's compiled copies.
fn collect(folder: &Path, skip: Option<&Path>, into: &mut Stamps) {
    let Ok(entries) = fs::read_dir(folder) else {
        return;
    };
    for entry in entries.flatten() {
        let (path, name) = (entry.path(), entry.file_name());
        if name.to_string_lossy().starts_with('.')
            || name == "__pycache__"
            || Some(path.as_path()) == skip
        {
            continue;
        }
        let Ok(about) = entry.metadata() else {
            continue;
        };
        if about.is_dir() {
            collect(&path, skip, into);
        } else if let Ok(changed) = about.modified() {
            into.insert(path, changed);
        }
    }
}
