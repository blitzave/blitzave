use std::path::Path;

fn main() {
    // The payload's libpython3.15.dylib (python/build.py makes it). Its id is
    // @rpath/...: inside the bundle it's in Contents/Frameworks. A debug build
    // run straight from target/ looks in the payload instead; release builds
    // never carry a path from the build machine.
    let frameworks = Path::new(env!("CARGO_MANIFEST_DIR")).join("payload/Frameworks");
    println!("cargo:rustc-link-search=native={}", frameworks.display());
    println!("cargo:rustc-link-lib=dylib=python3.15");
    println!("cargo:rustc-link-arg=-Wl,-rpath,@executable_path/../Frameworks");
    if std::env::var("PROFILE").as_deref() == Ok("debug") {
        println!("cargo:rustc-link-arg=-Wl,-rpath,{}", frameworks.display());
    }
    tauri_build::build()
}
