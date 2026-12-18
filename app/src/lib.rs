//! BlitZave's shell: one window whose page and API both come from
//! blitzave://localhost, answered by the engine inside this process.
//! Nothing listens on a port.

mod files;
mod links;
mod menu;
mod python;
mod self_check;

use std::sync::OnceLock;

use tauri::http::{Request, Response, StatusCode};
use tauri::webview::{NewWindowResponse, PageLoadEvent};
use tauri::{AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

/// Set once the engine has started, or failed to. Requests wait for it, so
/// the window can open while Python is still starting.
static ENGINE: OnceLock<Result<(), String>> = OnceLock::new();

/// The app, started from main.rs. `blitzave-app --self-check` runs the
/// self-check instead of being used (self_check.rs).
pub fn run() {
    let checking = std::env::args().any(|arg| arg == "--self-check");
    if checking {
        self_check::begin();
    }
    let mut builder = tauri::Builder::default();
    // A self-check runs in a throwaway folder and must never touch the real
    // app's files, so it skips both plugins: single-instance would trade a
    // socket in /tmp with a real BlitZave (or make this check exit), and
    // window-state would write the real config folder's .window-state.json.
    // Single-instance has to be registered first.
    if !checking {
        builder = builder
            .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
                show_window(app);
            }))
            .plugin(tauri_plugin_window_state::Builder::default().build());
    }
    let app = builder
        .menu(menu::build)
        .on_menu_event(menu::on_event)
        // Every request the page makes, to the page itself or to /api, comes
        // here. Python may take a while, so each runs on a thread of its own
        // rather than on the one that draws the window.
        .register_asynchronous_uri_scheme_protocol("blitzave", |ctx, request, responder| {
            let app = ctx.app_handle().clone();
            tauri::async_runtime::spawn_blocking(move || responder.respond(answer(&app, request)));
        })
        .setup(move |app| {
            // The app's own folder for the user's data. A self-check uses a
            // throwaway one, and keeps its secrets there too, so it can never
            // reach the real data or the real keychain.
            let data = if checking {
                self_check::folder()
            } else {
                app.path().app_data_dir()?
            };
            let resources = app.path().resource_dir()?;
            let service = app.config().identifier.clone();
            let handle = app.handle().clone();
            if checking {
                self_check::watch(handle.clone());
            }
            // Python starts on its own thread, so the window opens meanwhile.
            std::thread::spawn(move || {
                let started = python::start(&resources, &data, &service, checking);
                if let Err(e) = &started {
                    eprintln!("engine failed: {e}");
                    if checking {
                        self_check::fail(&handle, &format!("engine failed: {e}"));
                    }
                }
                ENGINE.set(started).ok();
            });
            let home = WebviewUrl::CustomProtocol("blitzave://localhost/".parse()?);
            WebviewWindowBuilder::new(app, "main", home)
                .title("BlitZave")
                .inner_size(1200.0, 800.0)
                .min_inner_size(900.0, 600.0)
                // The page never leaves blitzave:// (links.rs): outside links
                // open in the browser, in this window or in a new one.
                .on_navigation(links::allow_navigation)
                .on_new_window(|url, _features| {
                    links::open_outside(&url);
                    NewWindowResponse::Deny
                })
                // Downloads (Export) go through the Save window (files.rs).
                .on_download(files::on_download)
                .on_page_load(move |webview, payload| {
                    if checking && payload.event() == PageLoadEvent::Finished {
                        let _ = webview.eval(self_check::script());
                    }
                })
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the app should build");
    app.run(move |_, event| {
        if let RunEvent::Exit = event {
            if let Some(Ok(())) = ENGINE.get() {
                python::stop();
            }
            if checking {
                self_check::cleanup();
            }
        }
    });
}

/// A second copy was opened: bring the window of this one forward.
fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// One request from the page. No Content-Security-Policy is set in Tauri's
/// config: Tauri's doesn't apply to answers to custom schemes, and the engine
/// sends its own CSP header with every page.
fn answer(app: &AppHandle, request: Request<Vec<u8>>) -> Response<Vec<u8>> {
    if let Some(reply) = self_check::answer(app, &request) {
        return reply;
    }
    match ENGINE.wait() {
        Ok(()) => python::handle(&request),
        Err(e) => Response::builder()
            .status(StatusCode::INTERNAL_SERVER_ERROR)
            .header("content-type", "text/plain; charset=utf-8")
            .body(format!("BlitZave couldn't start: {e}").into_bytes())
            .expect("a fixed answer is always valid"),
    }
}
