use std::path::Path;

fn main() {
    let app = Path::new(env!("CARGO_MANIFEST_DIR"));
    let target = std::env::var("TARGET").unwrap_or_default();
    if target.contains("apple-ios") {
        // Python's official iOS framework (python/build.py --ios fetches it).
        // Xcode embeds it; this only lets the library link against it.
        let slice = if target.ends_with("-sim") {
            "ios-arm64_x86_64-simulator"
        } else {
            "ios-arm64"
        };
        let framework = app.join("payload-ios/Python.xcframework").join(slice);
        println!("cargo:rustc-link-search=framework={}", framework.display());
        println!("cargo:rustc-link-lib=framework=Python");
    } else {
        // The payload's libpython3.15.dylib, whose id is @rpath/...: inside
        // the bundle it's in Contents/Frameworks. A debug build run straight
        // from target/ looks in the payload instead; release builds never
        // carry a path from the build machine.
        let frameworks = app.join("payload/Frameworks");
        println!("cargo:rustc-link-search=native={}", frameworks.display());
        println!("cargo:rustc-link-lib=dylib=python3.15");
        println!("cargo:rustc-link-arg=-Wl,-rpath,@executable_path/../Frameworks");
        if std::env::var("PROFILE").as_deref() == Ok("debug") {
            println!("cargo:rustc-link-arg=-Wl,-rpath,{}", frameworks.display());
        }
    }
    tauri_build::build()
}
