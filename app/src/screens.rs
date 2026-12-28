//! The two calm screens the app shows, instead of BlitZave, when its engine
//! can't start (CLAUDE.md: ally, never scorekeeper, so no red and no alarm).
//! One template (screen.html) and a few words filled in; the shell owns them,
//! because there is no engine to ask.
//!
//! Only the shell's fixed words and the escaped details ever go into a page.

use std::sync::OnceLock;

use tauri::http::{Response, StatusCode};

use crate::python::StartError;

const TEMPLATE: &str = include_str!("screen.html");
const RELEASES: &str = "https://github.com/blitzave/blitzave/releases/latest";
const ISSUES: &str = "https://github.com/blitzave/blitzave/issues/new";

/// The answer to any request while the engine is down. `version` is the app's.
pub fn answer(error: &StartError, version: &str) -> Response<Vec<u8>> {
    let page = match error {
        StartError::NewerData => page(
            "This data is from a newer BlitZave.",
            "It's safe, and nothing was changed. This copy of BlitZave is older, so it can't \
             open it. Get the newest BlitZave to pick up where you left off.",
            &format!(r#"<a class="button" href="{RELEASES}">Get the newest BlitZave</a>"#),
        ),
        StartError::Failed { details } => page(
            "BlitZave couldn't open.",
            "Your data is safe on this device. Quit BlitZave and open it again. If it keeps \
             happening, copy the details below into a new issue on GitHub, so it can be fixed.",
            &format!(
                r#"<pre id="details">{}</pre>
  <div class="actions"><button class="button" id="copy">Copy details</button>
  <a href="{ISSUES}">Open an issue on GitHub</a></div>"#,
                escape(&format!("BlitZave {version}\n{}\n{details}", macos())),
            ),
        ),
    };
    Response::builder()
        .status(StatusCode::SERVICE_UNAVAILABLE)
        .header("content-type", "text/html; charset=utf-8")
        .header("x-content-type-options", "nosniff")
        .header("cache-control", "no-store")
        // The page holds nothing but the shell's fixed words and escaped
        // details, so its own style and script are safe to allow; nothing
        // else may load. It can reach only this app, to give the window's
        // header its look (title_bar.rs).
        .header(
            "content-security-policy",
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; \
             connect-src 'self'; base-uri 'none'; form-action 'none'",
        )
        .body(page.into_bytes())
        .expect("a fixed answer is always valid")
}

fn page(headline: &str, line: &str, extra: &str) -> String {
    TEMPLATE
        .replace("@HEADLINE@", headline)
        .replace("@LINE@", line)
        .replace("@EXTRA@", extra)
}

/// "macOS 27.0 (aarch64)", or just "macOS" if the version can't be read.
/// Never anything about this Mac's user or folders.
fn macos() -> &'static str {
    static NAME: OnceLock<String> = OnceLock::new();
    NAME.get_or_init(|| {
        match std::process::Command::new("/usr/bin/sw_vers")
            .arg("-productVersion")
            .output()
        {
            Ok(out) if out.status.success() => format!(
                "macOS {} ({})",
                String::from_utf8_lossy(&out.stdout).trim(),
                std::env::consts::ARCH
            ),
            _ => "macOS".into(),
        }
    })
}

fn escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}
