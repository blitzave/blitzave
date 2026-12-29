//! BlitZave's shell: one window whose page and API both come from
//! blitzave://localhost, answered by the engine inside this process.
//! Nothing listens on a port.

#[cfg(debug_assertions)]
mod dev;
mod files;
mod handover;
mod links;
mod menu;
mod python;
mod screens;
mod self_check;
mod title_bar;
mod updates;

use std::path::PathBuf;
use std::sync::OnceLock;

use python::StartError;
use tauri::http::{Request, Response};
use tauri::webview::{NewWindowResponse, PageLoadEvent};
use tauri::{
    AppHandle, Manager, RunEvent, Theme, TitleBarStyle, WebviewUrl, WebviewWindowBuilder,
    WindowEvent,
};
use tauri_plugin_window_state::StateFlags;

/// Set once the engine has started, or failed to. Requests wait for it, so
/// the window can open while Python is still starting.
static ENGINE: OnceLock<Result<(), StartError>> = OnceLock::new();

/// The page the window opens on.
const HOME: &str = "blitzave://localhost/";

/// Where the engine runs from, and where it keeps things.
pub struct Places {
    /// The folder holding the app's own Python, in `python/`.
    resources: PathBuf,
    /// The engine's source folder, used instead of the copy packed in the app.
    /// Only the development app has one (dev.rs).
    source: Option<PathBuf>,
    /// The user's data.
    data: PathBuf,
    /// Keep secrets in a file in `data`, and never ask the system keychain.
    keychain_in_folder: bool,
}

/// The app, started from main.rs. `blitzave-app --self-check` runs the
/// self-check instead of being used (self_check.rs), and `--adopt` only takes
/// over the last version's keychain entries (handover.rs).
pub fn run() {
    if std::env::args().any(|arg| arg == handover::ADOPT) {
        handover::adopt();
    }
    let checking = std::env::args().any(|arg| arg.starts_with("--self-check"));
    if checking {
        self_check::begin();
    }
    let context = tauri::generate_context!();
    #[cfg(debug_assertions)]
    let context = dev::set_apart(context);
    let mut builder = tauri::Builder::default();
    // Bringing the window back as visible also takes the keyboard. The window
    // is always visible when it opens, so there is nothing to bring back.
    let remembered = StateFlags::all() & !StateFlags::VISIBLE;
    // The development app, back after a change, opens as it was (dev.rs).
    #[cfg(debug_assertions)]
    let dev::Left { page, in_front } = dev::Left::take();
    #[cfg(not(debug_assertions))]
    let (page, in_front) = (HOME, true);
    builder = builder.activate_ignoring_other_apps(in_front);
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
            .plugin(
                tauri_plugin_window_state::Builder::default()
                    .with_state_flags(remembered)
                    .build(),
            );
        // The development app is built from this folder, and never updates itself.
        if !cfg!(debug_assertions) {
            builder = builder.plugin(tauri_plugin_updater::Builder::new().build());
        }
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
            let places = places(app.handle(), checking)?;
            let service = app.config().identifier.clone();
            let handle = app.handle().clone();
            if checking {
                self_check::watch(handle.clone());
            }
            #[cfg(debug_assertions)]
            if !checking {
                dev::watch(handle.clone());
            }
            if !checking && !cfg!(debug_assertions) {
                updates::start(handle.clone(), places.data.clone());
            }
            // Python starts on its own thread, so the window opens meanwhile.
            std::thread::spawn(move || {
                // A self-check of a failing start plants its data folder first.
                if checking {
                    self_check::plant();
                }
                let started = python::start(&places, &service);
                if let Err(e) = &started {
                    eprintln!("engine failed to start: {e:?}");
                    self_check::engine_failed(&handle, e);
                }
                ENGINE.set(started).ok();
            });
            let page = WebviewUrl::CustomProtocol(page.parse()?);
            let name = app.config().product_name.clone().unwrap_or_default();
            let window = WebviewWindowBuilder::new(app, "main", page)
                .title(name)
                .focused(in_front)
                // macOS's own header, in the sidebar's color (title_bar.rs).
                .title_bar_style(TitleBarStyle::Transparent)
                .theme(Some(Theme::Light)) // until the page says what was picked
                .initialization_script(include_str!("native.js"))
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
            title_bar::paint(&window)?;
            // The Mac went light or dark.
            let header = window.clone();
            window.on_window_event(move |event| {
                if let WindowEvent::ThemeChanged(_) = event {
                    let _ = title_bar::paint(&header);
                }
            });
            Ok(())
        })
        .build(context)
        .expect("the app should build");
    app.run(move |app, event| {
        if let RunEvent::Exit = event {
            let mut secrets = handover::Secrets::new();
            if let Some(Ok(())) = ENGINE.get() {
                if updates::waiting() {
                    secrets = python::secrets();
                }
                python::stop();
            }
            updates::install(&app.config().identifier, secrets);
            if checking {
                self_check::cleanup();
            }
        }
    });
}

/// A self-check uses a throwaway data folder and keeps its secrets there too,
/// so it can never reach the real data or the real keychain. Neither can a
/// debug build: the lines that find them aren't compiled into one.
fn places(app: &AppHandle, checking: bool) -> tauri::Result<Places> {
    if checking {
        return Ok(Places {
            resources: app.path().resource_dir()?,
            source: None,
            data: self_check::folder(),
            keychain_in_folder: true,
        });
    }
    #[cfg(debug_assertions)]
    return Ok(dev::places());
    #[cfg(not(debug_assertions))]
    Ok(Places {
        resources: app.path().resource_dir()?,
        source: None,
        data: app.path().app_data_dir()?,
        keychain_in_folder: false,
    })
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
    if let Some(reply) = self_check::answer(app, &request)
        .or_else(|| title_bar::answer(app, &request))
        .or_else(|| updates::answer(app, &request))
    {
        return reply;
    }
    match ENGINE.wait() {
        Ok(()) => python::handle(&request),
        Err(e) => screens::answer(e, &app.package_info().version.to_string()),
    }
}
