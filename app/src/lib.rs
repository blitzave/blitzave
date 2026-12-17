//! BlitZave, Phase 0 spikes (DESIGN-app.md): A, the Mac, and B, the iPad.
//! Throwaway.
//!
//! One window whose page and API both come from blitzave://localhost,
//! answered by the engine inside this process. Nothing listens on a port.

mod python;

use std::sync::OnceLock;
use std::time::Instant;

use tauri::http::{Request, Response, StatusCode};
use tauri::webview::PageLoadEvent;
use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

static LAUNCHED: OnceLock<Instant> = OnceLock::new();
/// Set once the engine has started, or failed to. Requests wait for it, so
/// the window can open while Python is still starting.
static ENGINE: OnceLock<Result<(), String>> = OnceLock::new();

/// Run in the page once it has loaded. It tells the shell when Home's
/// sentence is on screen, for the spike's start-up measure. Not app code.
const HOME_PROBE: &str = r#"(() => {
  const drawn = () => document.getElementById("home-today")?.textContent.trim();
  const report = () => fetch("/__spike/home-drawn?" + encodeURIComponent(drawn()));
  if (drawn()) return report();
  const watch = new MutationObserver(() => {
    if (drawn()) { watch.disconnect(); report(); }
  });
  watch.observe(document.documentElement, { childList: true, subtree: true });
})();"#;

/// The app. The Mac starts it from main.rs; on iOS, Tauri's Xcode project
/// calls it.
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    LAUNCHED.set(Instant::now()).ok();
    let app = tauri::Builder::default()
        .register_asynchronous_uri_scheme_protocol("blitzave", |_ctx, request, responder| {
            tauri::async_runtime::spawn_blocking(move || responder.respond(answer(request)));
        })
        .setup(|app| {
            let folder = python_folder(app)?;
            std::thread::spawn(move || {
                let started = python::start(&folder);
                match &started {
                    Ok(took) => log(&format!("engine ready, in Python {took}")),
                    Err(e) => log(&format!("engine failed: {e}")),
                }
                ENGINE.set(started.map(|_| ())).ok();
            });
            let home = WebviewUrl::CustomProtocol("blitzave://localhost/".parse()?);
            let window = WebviewWindowBuilder::new(app, "main", home);
            #[cfg(desktop)]
            let window = window
                .title("BlitZave")
                .inner_size(1200.0, 800.0)
                .min_inner_size(900.0, 600.0);
            window
                // The page never leaves blitzave://. In the spike a link
                // elsewhere goes nowhere; the app will open it in the browser.
                .on_navigation(|url| url.scheme() == "blitzave")
                .on_page_load(|webview, payload| {
                    if payload.event() == PageLoadEvent::Finished {
                        log("page loaded");
                        let _ = webview.eval(HOME_PROBE);
                        // For measuring: script to run in the page, such as
                        // switching one effect off (app/README.md, Home's memory).
                        if let Ok(script) = std::env::var("BLITZAVE_SPIKE_EVAL") {
                            let _ = webview.eval(&script);
                        }
                    }
                })
                .build()?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the app should build");
    app.run(|_, event| {
        if let (RunEvent::Exit, Some(Ok(()))) = (event, ENGINE.get()) {
            python::stop();
        }
    });
}

/// The folder holding python/: the app's Resources on the Mac. On iOS,
/// Python's own build step puts it at the top of the app bundle, beside the
/// executable.
fn python_folder(app: &tauri::App) -> Result<std::path::PathBuf, Box<dyn std::error::Error>> {
    if cfg!(target_os = "ios") {
        let exe = std::env::current_exe()?;
        Ok(exe.parent().ok_or("the app has no folder")?.to_path_buf())
    } else {
        Ok(app.path().resource_dir()?)
    }
}

fn answer(request: Request<Vec<u8>>) -> Response<Vec<u8>> {
    let path = request.uri().path().to_owned();
    if path == "/__spike/home-drawn" {
        let headline = request.uri().query().unwrap_or_default();
        log(&format!("Home drawn: {}", headline.replace("%20", " ")));
        return Response::builder()
            .status(StatusCode::NO_CONTENT)
            .body(Vec::new())
            .expect("a fixed answer is always valid");
    }
    let response = match ENGINE.wait() {
        Ok(()) => python::handle(&request),
        Err(e) => Response::builder()
            .status(StatusCode::INTERNAL_SERVER_ERROR)
            .header("content-type", "text/plain; charset=utf-8")
            .body(format!("BlitZave couldn't start: {e}").into_bytes())
            .expect("a fixed answer is always valid"),
    };
    if path == "/api/home" {
        log("/api/home answered");
    }
    response
}

pub(crate) fn log(what: &str) {
    let ms = LAUNCHED.get().map_or(0, |t| t.elapsed().as_millis());
    eprintln!("[{ms:>5} ms] {what}");
    // On an iPad, a release build's stderr reaches no log. So the spike's
    // timings also go to tmp/spike-timings.log in the app's own container,
    // with the device's clock (devicectl copies the file out).
    #[cfg(target_os = "ios")]
    {
        use std::io::Write;
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default();
        let file = std::env::temp_dir().join("spike-timings.log");
        if let Ok(mut file) = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(file)
        {
            let _ = writeln!(file, "{:.3} [{ms:>5} ms] {what}", now.as_secs_f64());
        }
    }
}
