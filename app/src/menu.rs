//! The Mac menu bar, written out in full so it reads like the menu itself.
//! Three items are BlitZave's own: Check for Updates… (updates.rs), Settings… (⌘,)
//! and Sync (⌘R). The rest
//! are macOS's standard items: Edit's Cut/Copy/Paste/Undo/Select All are what
//! make those shortcuts work in the page's text fields.
//!
//! Settings and Sync reach the page the same way: a one-line script,
//! run with `eval`. The page's code isn't touched and gets no IPC.

use tauri::menu::{
    Menu, MenuEvent, MenuItem, PredefinedMenuItem as Standard, Submenu, WINDOW_SUBMENU_ID,
};
use tauri::{AppHandle, Manager, Wry};

const SETTINGS: &str = "settings";
const SYNC: &str = "sync";
const UPDATE: &str = "update";

/// Shows the page's Settings.
const SHOW_SETTINGS: &str = r##"location.hash = "#/settings";"##;
/// Presses the top bar's Sync button. A button that is disabled (a sync is
/// already running) ignores `click()`, which is what we want.
const PRESS_SYNC: &str = r#"document.getElementById("sync-btn")?.click();"#;

/// Settings… sits in the app menu and Sync in View, as Apple's guidelines
/// place ⌘, and ⌘R (Safari's Reload Page is in View). Nothing else in the menu
/// uses ⌘R, so it never reloads the page. Close Window (⌘W) is in File only.
/// No Help menu until there's help to put in it.
pub fn build(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let name = app.package_info().name.clone();
    let update = MenuItem::with_id(app, UPDATE, crate::updates::MENU_CHECK, true, None::<&str>)?;
    crate::updates::keep_menu_item(update.clone());
    let app_menu = Submenu::with_items(
        app,
        name,
        true,
        &[
            &Standard::about(app, None, None)?,
            &update,
            &Standard::separator(app)?,
            &MenuItem::with_id(app, SETTINGS, "Settings…", true, Some("CmdOrCtrl+,"))?,
            &Standard::separator(app)?,
            &Standard::services(app, None)?,
            &Standard::separator(app)?,
            &Standard::hide(app, None)?,
            &Standard::hide_others(app, None)?,
            &Standard::show_all(app, None)?,
            &Standard::separator(app)?,
            &Standard::quit(app, None)?,
        ],
    )?;
    let file = Submenu::with_items(app, "File", true, &[&Standard::close_window(app, None)?])?;
    let edit = Submenu::with_items(
        app,
        "Edit",
        true,
        &[
            &Standard::undo(app, None)?,
            &Standard::redo(app, None)?,
            &Standard::separator(app)?,
            &Standard::cut(app, None)?,
            &Standard::copy(app, None)?,
            &Standard::paste(app, None)?,
            &Standard::select_all(app, None)?,
        ],
    )?;
    let view = Submenu::with_items(
        app,
        "View",
        true,
        &[
            &MenuItem::with_id(app, SYNC, "Sync", true, Some("CmdOrCtrl+R"))?,
            &Standard::separator(app)?,
            &Standard::fullscreen(app, None)?,
        ],
    )?;
    // Tauri hands the menu with this ID to macOS as the Window menu, which then
    // lists the open window in it, as in every Mac app.
    let window = Submenu::with_id_and_items(
        app,
        WINDOW_SUBMENU_ID,
        "Window",
        true,
        &[
            &Standard::minimize(app, None)?,
            &Standard::maximize(app, None)?,
            &Standard::separator(app)?,
            &Standard::bring_all_to_front(app, None)?,
        ],
    )?;
    Menu::with_items(app, &[&app_menu, &file, &edit, &view, &window])
}

/// A menu item was chosen. The standard ones (Quit, Copy…) never get here.
pub fn on_event(app: &AppHandle, event: MenuEvent) {
    let script = match event.id().as_ref() {
        SETTINGS => SHOW_SETTINGS,
        SYNC => PRESS_SYNC,
        UPDATE => return crate::updates::asked(app),
        _ => return,
    };
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.eval(script);
    }
}
