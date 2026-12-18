//! The engine inside the app: CPython 3.15, started once, in this process.
//! The shell only passes bytes here. What a request means is the engine's
//! business (DESIGN-app-release.md: "No money logic in Rust").

use std::ffi::{CStr, CString, c_char, c_int};
use std::path::Path;
use std::sync::OnceLock;

use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};
use tauri::http::{Request, Response};

/// `blitzave.host`, imported once by start() and used by every request after.
static HOST: OnceLock<Py<PyModule>> = OnceLock::new();

/// Python's own start-up settings (PEP 741, new in 3.14). The settings are
/// opaque, so this never depends on the layout of a C struct that changes
/// between Python versions. PyO3 doesn't wrap this API yet.
#[repr(C)]
struct PyInitConfig {
    _private: [u8; 0],
}

unsafe extern "C" {
    fn PyInitConfig_Create() -> *mut PyInitConfig;
    fn PyInitConfig_Free(config: *mut PyInitConfig);
    fn PyInitConfig_GetError(config: *mut PyInitConfig, message: *mut *const c_char) -> c_int;
    fn PyInitConfig_SetInt(config: *mut PyInitConfig, name: *const c_char, value: i64) -> c_int;
    fn PyInitConfig_SetStr(
        config: *mut PyInitConfig,
        name: *const c_char,
        value: *const c_char,
    ) -> c_int;
    fn Py_InitializeFromInitConfig(config: *mut PyInitConfig) -> c_int;
}

/// Why the engine didn't start. The shell shows a calm screen for each
/// (screens.rs), and neither carries Python's message, which can hold paths.
#[derive(Debug)]
pub enum StartError {
    /// host.NewerData: the data was last opened by a newer BlitZave. Untouched.
    NewerData,
    /// Anything else. `details` is safe to show and copy: no message, no path.
    Failed { details: String },
}

/// Starts Python from the app's own copy (`<resources>/python`) with nothing
/// taken from the environment: no PYTHONPATH, no PYTHONHOME, no user site
/// folder. Then opens the engine on `data`, the folder holding the user's
/// money data. `service` is the name its secrets are filed under in the
/// keychain; `keychain_in_folder` puts them in a file inside `data` instead
/// (only --self-check does, so a test never touches the real keychain).
pub fn start(
    resources: &Path,
    data: &Path,
    service: &str,
    keychain_in_folder: bool,
) -> Result<(), StartError> {
    let home = resources.join("python");
    let packages = home
        .join("lib/python3.15/site-packages")
        .to_string_lossy()
        .into_owned();
    let home = home
        .to_str()
        .and_then(|home| CString::new(home).ok())
        .ok_or_else(|| init_failed("the app's folder isn't usable".into()))?;
    unsafe {
        // Isolated defaults: the environment and the user's folders are ignored.
        let config = PyInitConfig_Create();
        if config.is_null() {
            return Err(init_failed("no memory to start Python".into()));
        }
        let set = |name: &CStr, value: i64| PyInitConfig_SetInt(config, name.as_ptr(), value) == 0;
        let started = PyInitConfig_SetStr(config, c"home".as_ptr(), home.as_ptr()) == 0
            // Only our own folder of packages, added below. No .pth files.
            && set(c"site_import", 0)
            // Nothing is written inside the signed app; build.py precompiled it.
            && set(c"write_bytecode", 0)
            // Ctrl+C and quitting belong to the app, not to Python.
            && set(c"install_signal_handlers", 0)
            && Py_InitializeFromInitConfig(config) == 0;
        let error = if started {
            None
        } else {
            Some(init_error(config))
        };
        PyInitConfig_Free(config);
        if let Some(error) = error {
            return Err(init_failed(error));
        }
        // Python holds its lock (the GIL) on this thread once it starts. Let
        // go, so the threads answering requests can take it.
        pyo3::ffi::PyEval_SaveThread();
    }
    Python::attach(|py| {
        py.import("sys")?
            .getattr("path")?
            .call_method1("append", (packages,))?;
        let host = py.import("blitzave.host")?;
        let folder = py.import("pathlib")?.getattr("Path")?.call1((data,))?;
        let options = PyDict::new(py);
        options.set_item("keychain_in_folder", keychain_in_folder)?;
        host.call_method("start", (folder, service), Some(&options))?;
        HOST.set(host.unbind()).ok();
        Ok(())
    })
    .map_err(|e: PyErr| explain(&e))
}

/// Python didn't start. Its own message can hold paths, so it goes to stderr
/// for developers and never into the details a person copies.
fn init_failed(message: String) -> StartError {
    eprintln!("Python didn't start: {message}");
    StartError::Failed {
        details: "Python didn't start".into(),
    }
}

/// Sorts a failed start. The details are the engine's own description of the
/// crash (errorlog.describe: types and frames, never the message); if even
/// that can't be had, the Python type's name alone.
fn explain(error: &PyErr) -> StartError {
    Python::attach(|py| {
        let newer = py
            .import("blitzave.host")
            .and_then(|host| host.getattr("NewerData"))
            .is_ok_and(|class| error.is_instance(py, &class));
        if newer {
            return StartError::NewerData;
        }
        let details = py
            .import("blitzave.errorlog")
            .and_then(|log| log.call_method1("describe", (error.value(py),)))
            .and_then(|text| text.extract::<String>())
            .unwrap_or_else(|_| {
                error
                    .get_type(py)
                    .name()
                    .map_or_else(|_| "Error".into(), |n| n.to_string())
            });
        StartError::Failed { details }
    })
}

/// The engine, or an error if start() hasn't finished.
fn not_started() -> PyResult<&'static Py<PyModule>> {
    HOST.get()
        .ok_or_else(|| PyRuntimeError::new_err("the engine isn't started"))
}

unsafe fn init_error(config: *mut PyInitConfig) -> String {
    let mut message: *const c_char = std::ptr::null();
    unsafe { PyInitConfig_GetError(config, &mut message) };
    if message.is_null() {
        "Python didn't start".into()
    } else {
        unsafe { CStr::from_ptr(message) }
            .to_string_lossy()
            .into_owned()
    }
}

/// An answer from the engine: status, headers, body.
type Answer = (u16, Vec<(String, String)>, Vec<u8>);

/// One request from the web view, answered by the engine. If Python raises,
/// the answer is a plain 500.
pub fn handle(request: &Request<Vec<u8>>) -> Response<Vec<u8>> {
    let answer = Python::attach(|py| -> PyResult<Answer> {
        let host = not_started()?.bind(py);
        let headers: Vec<(&str, &str)> = request
            .headers()
            .iter()
            .filter_map(|(name, value)| Some((name.as_str(), value.to_str().ok()?)))
            .collect();
        let args = (
            request.method().as_str(),
            request.uri().to_string(),
            headers,
            PyBytes::new(py, request.body()),
        );
        // host.handle() waits for the engine's own thread, and Python lets go
        // of the GIL while it waits, so other requests run meanwhile.
        let (status, headers, body): (u16, Vec<(String, String)>, Bound<PyBytes>) =
            host.call_method1("handle", args)?.extract()?;
        Ok((status, headers, body.as_bytes().to_vec()))
    });
    match answer {
        Ok((status, headers, body)) => {
            let mut response = Response::builder().status(status);
            for (name, value) in headers {
                response = response.header(name, value);
            }
            response
                .body(body)
                .unwrap_or_else(|e| failed(&e.to_string()))
        }
        Err(e) => failed(&e.to_string()),
    }
}

/// The engine's shutdown.
pub fn stop() {
    let stopped = Python::attach(|py| {
        let host = not_started()?.bind(py);
        host.call_method0("stop").map(|_| ())
    });
    if let Err(e) = stopped {
        eprintln!("engine didn't stop cleanly: {e}");
    }
}

/// For --self-check: the engine's own version, and whether HTTPS can work
/// without touching the network. Building httpx's default SSL context loads
/// certifi's list of certificate authorities from a file; that file has to be
/// inside the app, not found somewhere on this machine.
pub fn version_and_certs(resources: &Path) -> Result<(String, bool), String> {
    Python::attach(|py| -> PyResult<(String, bool)> {
        let version = py
            .import("importlib.metadata")?
            .call_method1("version", ("blitzave",))?
            .extract()?;
        py.import("httpx")?.call_method0("create_ssl_context")?;
        let file: String = py.import("certifi")?.call_method0("where")?.extract()?;
        let inside =
            Path::new(&file).starts_with(resources.join("python")) && Path::new(&file).is_file();
        Ok((version, inside))
    })
    .map_err(|e| e.to_string())
}

fn failed(error: &str) -> Response<Vec<u8>> {
    eprintln!("request failed: {error}");
    Response::builder()
        .status(500)
        .header("content-type", "text/plain; charset=utf-8")
        .body(b"Something went wrong inside BlitZave.".to_vec())
        .expect("a fixed answer is always valid")
}
