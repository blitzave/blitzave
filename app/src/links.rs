//! Links that leave the app. The window never leaves blitzave://: a link to an
//! http, https or mailto address opens in the default browser, and a link with
//! any other scheme does nothing.
//!
//! Two paths lead here, because WebKit reports them differently:
//!   - a plain link navigates the window: `on_navigation` sees the URL;
//!   - `target="_blank"` (and `window.open`) asks for a new window:
//!     `on_new_window` sees the URL, and we answer Deny.
//!
//! The opener plugin is used only through its `open_url` function, from Rust.
//! The plugin itself is not registered: it would inject a script into every
//! page and add commands the page could call.

use tauri::Url;

/// What to do with a URL the page asked to go to.
/// Returns true if the window may go there (it is the app's own page).
pub fn allow_navigation(url: &Url) -> bool {
    if url.scheme() == "blitzave" {
        return true;
    }
    open_outside(url);
    false
}

/// Opens http, https and mailto URLs in the browser; ignores everything else.
pub fn open_outside(url: &Url) {
    if !matches!(url.scheme(), "http" | "https" | "mailto") {
        return;
    }
    if crate::self_check::record(url) {
        return; // a self-check never opens a real browser
    }
    if let Err(e) = tauri_plugin_opener::open_url(url.as_str(), None::<&str>) {
        eprintln!("couldn't open {url}: {e}");
    }
}
