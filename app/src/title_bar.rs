//! The window has no title bar of its own: the page runs to the top, so the
//! page has to say when its top is being dragged. native.js asks for that here,
//! on blitzave://localhost/window/…, which the engine never sees. The page gets
//! no other power over the window, and no Tauri command is open to it.

use tauri::http::{Method, Request, Response, StatusCode};
use tauri::{AppHandle, Manager};

/// Moves the window with the pointer, or zooms it as a double-click on a title
/// bar does. None when the request is for something else.
pub fn answer(app: &AppHandle, request: &Request<Vec<u8>>) -> Option<Response<Vec<u8>>> {
    let ask = request.uri().path().strip_prefix("/window/")?;
    let window = app.get_webview_window("main")?;
    let done = match ask {
        _ if request.method() != Method::POST => None,
        "drag" => window.start_dragging().ok(),
        "zoom" if window.is_maximized().ok()? => window.unmaximize().ok(),
        "zoom" => window.maximize().ok(),
        _ => None,
    };
    let mut reply = Response::new(Vec::new());
    *reply.status_mut() = match done {
        Some(()) => StatusCode::NO_CONTENT,
        None => StatusCode::NOT_FOUND,
    };
    Some(reply)
}
