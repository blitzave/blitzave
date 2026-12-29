//! The window's header is macOS's own: it draws the three buttons and the title,
//! and moves, zooms and fills the screen as in any Mac app. BlitZave gives it the
//! sidebar's color, so the two read as one frame around the page.
//!
//! It's light until dark, or the Mac's own choice, is picked in Settings. That choice
//! lives in the page, so native.js says it here, on blitzave://localhost/window/…,
//! which the engine never sees. The page gets no other power over the window, and
//! no Tauri command is open to it.

use tauri::http::{Method, Request, Response, StatusCode};
use tauri::window::Color;
use tauri::{AppHandle, Manager, Theme, WebviewWindow};

/// The sidebar's color (--side in css/tokens.css).
const LIGHT: Color = Color(0xf6, 0xf9, 0xfd, 0xff);
const DARK: Color = Color(0x0f, 0x17, 0x21, 0xff);

/// Gives the header the sidebar's color, for the look the window has now.
pub fn paint(window: &WebviewWindow) -> tauri::Result<()> {
    window.set_background_color(Some(match window.theme()? {
        Theme::Dark => DARK,
        _ => LIGHT,
    }))
}

/// Takes the look the page was given. None when the request is for something else.
pub fn answer(app: &AppHandle, request: &Request<Vec<u8>>) -> Option<Response<Vec<u8>>> {
    let look = request.uri().path().strip_prefix("/window/")?;
    let window = app.get_webview_window("main")?;
    let theme = match look {
        _ if request.method() != Method::POST => None,
        "auto" => Some(None),
        "light" => Some(Some(Theme::Light)),
        "dark" => Some(Some(Theme::Dark)),
        _ => None,
    };
    let done = theme.and_then(|theme| {
        window.set_theme(theme).ok()?;
        paint(&window).ok()
    });
    let mut reply = Response::new(Vec::new());
    *reply.status_mut() = match done {
        Some(()) => StatusCode::NO_CONTENT,
        None => StatusCode::NOT_FOUND,
    };
    Some(reply)
}
