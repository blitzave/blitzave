fn main() {
    // Where the binary looks for libpython3.15.dylib (its id is @rpath/...):
    // inside the bundle, Contents/Frameworks. A debug build run straight
    // from target/ looks in the payload instead; release builds never carry
    // a path from the build machine.
    println!("cargo:rustc-link-arg=-Wl,-rpath,@executable_path/../Frameworks");
    if std::env::var("PROFILE").as_deref() == Ok("debug") {
        let frameworks =
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("payload/Frameworks");
        println!("cargo:rustc-link-arg=-Wl,-rpath,{}", frameworks.display());
    }
    tauri_build::build()
}
