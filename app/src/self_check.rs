//! `blitzave-app --self-check`: starts the real app on a throwaway folder,
//! checks that the parts of it people depend on work, prints one line of
//! JSON, and quits with 0 if every check passed and 1 if not. CI runs it on
//! the finished package, so nobody has to open the app to know it opens.
//!
//! The checks, and why each is here:
//!   home     Home's headline reaches the screen: the engine started, the
//!            page loaded, and the page's own script ran against the API.
//!   save     A write goes in through the page (POST) and comes back out (GET):
//!            the engine accepts writes from this app's origin, and the
//!            database file works.
//!   storage  The page's localStorage keeps a value, and `storage_previous` is
//!            what the last run left there. Run twice, the second report
//!            shows the first run's value: WebKit's storage lasts across
//!            launches.
//!   certs    HTTPS has the certificates it needs inside the app, found
//!            without touching the network.

use std::path::PathBuf;
use std::sync::OnceLock;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use serde_json::{Value, json};
use tauri::http::{Request, Response, StatusCode};
use tauri::{AppHandle, Manager};

/// The page is given this long to answer before the check fails.
const TIMEOUT: Duration = Duration::from_secs(20);

static STARTED: OnceLock<Instant> = OnceLock::new();
/// Seconds from launch until Home's headline was on the page.
static HOME_SECONDS: OnceLock<f64> = OnceLock::new();
static FOLDER: OnceLock<PathBuf> = OnceLock::new();
/// Set once the result is printed, so the timeout never prints a second one.
static REPORTED: AtomicBool = AtomicBool::new(false);

/// Run in the page once it has loaded. It tells the shell when Home's headline
/// is on screen, saves and reads back a category, then reports what it found.
/// The shell routes (/__self-check/...) exist only during a self-check.
pub const SCRIPT: &str = r#"(async () => {
  const report = { home: false, save: false, storage: false, storage_previous: null };
  const post = (path, body) => fetch("/__self-check/" + path, { method: "POST", body });
  try {
    // Home: wait for its headline (an h1 whose id is home-today) to have text.
    const drawn = () => document.getElementById("home-today")?.textContent.trim();
    await new Promise((done) => {
      if (drawn()) return done();
      const watch = new MutationObserver(() => drawn() && (watch.disconnect(), done()));
      watch.observe(document.documentElement, { childList: true, subtree: true });
    });
    report.home = true;
    await post("home");

    // Save: write a category with a name nobody has used, then read it back.
    const name = "self-check " + Date.now();
    const saved = await fetch("/api/categories", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ name, kind: "expense" }),
    });
    const all = saved.ok ? await (await fetch("/api/categories")).json() : [];
    report.save = all.some((category) => category.name === name);

    // Storage: report what the last run left, then leave something new.
    report.storage_previous = localStorage.getItem("bz.self-check");
    const stamp = new Date().toISOString();
    localStorage.setItem("bz.self-check", stamp);
    report.storage = localStorage.getItem("bz.self-check") === stamp;
  } catch (error) {
    report.error = String(error);
  }
  await post("done", JSON.stringify(report));
})();"#;

/// Called first, as the app starts: the clock for "seconds to Home" and the
/// throwaway folder start here.
pub fn begin() {
    STARTED.set(Instant::now()).ok();
    FOLDER
        .set(std::env::temp_dir().join(format!("blitzave-self-check-{}", std::process::id())))
        .ok();
}

/// The throwaway folder the engine runs in. It's deleted on the way out.
pub fn folder() -> PathBuf {
    FOLDER.get().expect("begin() runs first").clone()
}

/// Ends the check with a failure if the page never answers.
pub fn watch(app: AppHandle) {
    std::thread::spawn(move || {
        std::thread::sleep(TIMEOUT);
        fail(&app, "timed out: the page never reported");
    });
}

/// Prints the failure, and quits with 1.
pub fn fail(app: &AppHandle, error: &str) {
    if !REPORTED.swap(true, Ordering::SeqCst) {
        println!("{}", json!({ "error": error }));
        app.exit(1);
    }
}

/// The page's two reports. Anything else is for the engine.
pub fn answer(app: &AppHandle, request: &Request<Vec<u8>>) -> Option<Response<Vec<u8>>> {
    let started = STARTED.get()?;
    match request.uri().path() {
        "/__self-check/home" => {
            HOME_SECONDS.set(started.elapsed().as_secs_f64()).ok();
        }
        "/__self-check/done" => report(app, request.body()),
        _ => return None,
    }
    Some(
        Response::builder()
            .status(StatusCode::NO_CONTENT)
            .body(Vec::new())
            .expect("a fixed answer is always valid"),
    )
}

/// Adds what only the shell can check (certs, the version, the timing), prints
/// the line, and quits: 0 if every check passed.
fn report(app: &AppHandle, page: &[u8]) {
    if REPORTED.swap(true, Ordering::SeqCst) {
        return;
    }
    let page: Value = serde_json::from_slice(page).unwrap_or(Value::Null);
    let passed = |name: &str| page[name].as_bool() == Some(true);
    let resources = app.path().resource_dir().unwrap_or_default();
    let (version, certs) = crate::python::version_and_certs(&resources).unwrap_or_else(|e| {
        eprintln!("self-check: {e}");
        (String::new(), false)
    });
    let seconds = HOME_SECONDS.get().map(|s| (s * 1000.0).round() / 1000.0);
    println!(
        "{}",
        json!({
            "home": passed("home"),
            "save": passed("save"),
            "storage": passed("storage"),
            "storage_previous": page["storage_previous"],
            "certs": certs,
            "version": version,
            "seconds_to_home": seconds,
        })
    );
    if let Some(error) = page["error"].as_str() {
        eprintln!("self-check: the page said: {error}");
    }
    let ok = passed("home") && passed("save") && passed("storage") && certs;
    app.exit(if ok { 0 } else { 1 });
}

/// Deletes the throwaway folder, once the engine has stopped.
pub fn cleanup() {
    if let Some(folder) = FOLDER.get() {
        let _ = std::fs::remove_dir_all(folder);
    }
}
