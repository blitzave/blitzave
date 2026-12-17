//! Save. A file leaves the window only through the Mac's own Save window, and
//! only to the place the person chooses.
//!
//! The sidebar's "Export your data" is `<a href="/api/export" download>`.
//! WebKit can't download from the blitzave:// scheme, so the download fails
//! before writing anything (see `on_download`), and that failure is our cue: we
//! fetch the same URL from the engine on a thread of our own, which shows the
//! Save window and writes the file there. Nothing is kept anywhere else: no copy
//! in Downloads, no temporary file. Cancel writes nothing.
//!
//! Open needs nothing here: wry shows the Mac's Open window for the first
//! screen's `<input type="file">` by itself. It ignores the input's `accept`, so
//! every file is offered; the page says so calmly if the file isn't an export.
//!
//! The windows come from `rfd`, the crate under tauri-plugin-dialog. The plugin
//! can't be used unregistered (its dialog handle is only made by registering
//! it), and registering it would inject a script that replaces the page's
//! `confirm()` and `alert()` and add commands for the page.
//! rfd's blocking calls are safe off the main thread (it hops to the main
//! thread itself), so every window is shown from a thread of ours, never from
//! the callback that WebKit runs on the main thread.

use std::path::{Path, PathBuf};
use std::sync::Mutex;

use tauri::http::Request;
use tauri::webview::DownloadEvent;
use tauri::{Url, Webview, Wry};

/// Where a self-check's export was saved, once it has been.
static SAVED: Mutex<Option<PathBuf>> = Mutex::new(None);

/// WebKit's callback for a download, on the main thread: nothing here may wait.
///
/// What actually happens for a link with `download`, found by running it: WebKit
/// starts a WKDownload that asks the URL system for the file again, which can't
/// reach a custom scheme, so it fails before wry's `Requested` is ever sent and
/// we get `Finished` with success false and no path. That is our cue (the file
/// was never written anywhere). If a WebKit ever lets the download start, we
/// answer `Requested` with false (cancel), which ends the same way, so the page
/// gets exactly one Save window either way.
pub fn on_download(_webview: Webview<Wry>, event: DownloadEvent<'_>) -> bool {
    match event {
        DownloadEvent::Requested { .. } => false,
        DownloadEvent::Finished {
            url,
            path: None,
            success: false,
        } if url.scheme() == "blitzave" => {
            std::thread::spawn(move || save(&url));
            true
        }
        _ => true,
    }
}

/// Gets the file from the engine and writes it where the person chooses
/// (a self-check writes it into its throwaway folder, with no window).
fn save(url: &Url) {
    let Some((name, bytes)) = fetch(url) else {
        return;
    };
    let Some(target) = choose_target(&name) else {
        return; // Cancel
    };
    match std::fs::write(&target, bytes) {
        Ok(()) => *SAVED.lock().unwrap() = Some(target),
        Err(e) => {
            eprintln!("couldn't save {}: {e}", target.display());
            rfd::MessageDialog::new()
                .set_title("BlitZave")
                .set_description(format!("That file couldn't be saved: {e}"))
                .show();
        }
    }
}

/// The engine's answer to a GET of this URL, if it was a success: the file name
/// the engine gave (its Content-Disposition, else the URL's last part), and the bytes.
fn fetch(url: &Url) -> Option<(String, Vec<u8>)> {
    let request = Request::builder().uri(url.as_str()).body(Vec::new()).ok()?;
    crate::ENGINE.wait().as_ref().ok()?;
    let reply = crate::python::handle(&request);
    if !reply.status().is_success() {
        eprintln!("download of {url} failed: {}", reply.status());
        return None;
    }
    let given = reply
        .headers()
        .get("content-disposition")
        .and_then(|value| value.to_str().ok())
        .and_then(file_name_in);
    let name = given.or_else(|| url.path_segments()?.next_back().map(str::to_string));
    Some((plain_name(name.as_deref()), reply.into_body()))
}

/// `attachment; filename="x.json"` -> `x.json`.
fn file_name_in(disposition: &str) -> Option<String> {
    let (_, rest) = disposition.split_once("filename=")?;
    let name = rest.split(';').next()?.trim().trim_matches('"');
    Some(name.to_string())
}

/// Just a file name: no folders, and never empty.
fn plain_name(name: Option<&str>) -> String {
    name.and_then(|n| Path::new(n).file_name()).map_or_else(
        || "download".to_string(),
        |n| n.to_string_lossy().into_owned(),
    )
}

/// The Save window, suggesting `name`; None if the person cancels.
fn choose_target(name: &str) -> Option<PathBuf> {
    if crate::self_check::active() {
        return Some(crate::self_check::folder().join(name)); // never a window
    }
    rfd::FileDialog::new().set_file_name(name).save_file()
}

/// For a self-check: where the export was saved, waiting a few seconds for it.
pub fn saved_for_self_check() -> Option<PathBuf> {
    for _ in 0..100 {
        if let Some(path) = SAVED.lock().unwrap().clone() {
            return Some(path);
        }
        std::thread::sleep(std::time::Duration::from_millis(50));
    }
    None
}
