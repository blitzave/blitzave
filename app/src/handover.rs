//! Passing the keychain entries on to a new version.
//!
//! macOS lets an app read a keychain entry without asking only if that same app
//! made it, and without Apple's signature every version counts as another app. So
//! after an update macOS would ask for the Mac's password before BlitZave could
//! read its own bank connection. Instead the version that's leaving, which may
//! read them, hands each entry to the one it just put in place
//! (`blitzave-app --adopt`), and that one files it as its own.
//!
//! They go through a pipe between the two, never a file, an argument or a log.

use std::io::{Read, Write};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use security_framework::os::macos::keychain::SecKeychain;
use security_framework::passwords::{
    delete_generic_password, get_generic_password, set_generic_password,
};

pub const ADOPT: &str = "--adopt";
/// Far longer than it takes. Quitting never hangs on it.
const PATIENCE: Duration = Duration::from_secs(10);

/// What BlitZave keeps in the keychain: (name, secret).
pub type Secrets = Vec<(String, String)>;

/// The version that's leaving, right after the new one took its place.
pub fn give(service: &str, secrets: Secrets) {
    if secrets.is_empty() {
        return;
    }
    if let Err(e) = send(service, &secrets) {
        eprintln!("the new version will ask for the keychain: {e}");
    }
    // Whatever happened over there, nothing may be lost.
    let _no_prompts = SecKeychain::disable_user_interaction();
    for (name, secret) in &secrets {
        if get_generic_password(service, name).is_err_and(|e| e.code() == NOT_FOUND) {
            let _ = set_generic_password(service, name, secret.as_bytes());
        }
    }
}

/// errSecItemNotFound
const NOT_FOUND: i32 = -25300;

fn send(service: &str, secrets: &Secrets) -> Result<(), String> {
    let new = std::env::current_exe().map_err(|e| e.to_string())?;
    let mut child = Command::new(new)
        .arg(ADOPT)
        .stdin(Stdio::piped())
        .spawn()
        .map_err(|e| e.to_string())?;
    let message = serde_json::to_vec(&(service, secrets)).map_err(|e| e.to_string())?;
    if let Some(mut pipe) = child.stdin.take() {
        pipe.write_all(&message).map_err(|e| e.to_string())?;
    } // closed here, which tells it that's all
    let began = Instant::now();
    loop {
        match child.try_wait().map_err(|e| e.to_string())? {
            Some(status) if status.success() => return Ok(()),
            Some(status) => return Err(status.to_string()),
            None if began.elapsed() > PATIENCE => {
                let _ = child.kill();
                let _ = child.wait();
                return Err("it took too long".into());
            }
            None => std::thread::sleep(Duration::from_millis(20)),
        }
    }
}

/// The new version, run by the old one: files each entry as its own, and quits.
/// It opens no window and no data.
pub fn adopt() -> ! {
    // A question from macOS becomes an error: there's nobody to answer it.
    let _no_prompts = SecKeychain::disable_user_interaction();
    let mut message = Vec::new();
    let read = std::io::stdin().read_to_end(&mut message);
    let given: Option<(String, Secrets)> = read
        .ok()
        .and_then(|_| serde_json::from_slice(&message).ok());
    let done = given.is_some_and(|(service, secrets)| {
        secrets.iter().all(|(name, secret)| {
            // Deleted first: changing the old version's entry would leave it the owner.
            let _ = delete_generic_password(&service, name);
            set_generic_password(&service, name, secret.as_bytes()).is_ok()
                && get_generic_password(&service, name).is_ok_and(|kept| kept == secret.as_bytes())
        })
    });
    std::process::exit(if done { 0 } else { 1 })
}
