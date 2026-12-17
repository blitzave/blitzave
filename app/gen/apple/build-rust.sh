#!/bin/sh
# Xcode's "Build Rust Code" step: builds the shell's library for the platform
# Xcode is building, and puts it where the project links it (Externals/).
#
# Spike B uses this in place of Tauri's `tauri ios xcode-script`, which only
# runs under `tauri ios build`, and that refuses simulator builds when the
# newest simulator installed is older than Xcode's SDK (cargo-mobile2's check;
# here: SDK 27.3, simulators 17.0 and 26.5). Xcode itself doesn't need that.
set -e
export PATH="$HOME/.cargo/bin:$PATH"
cd "$PROJECT_DIR/../.."

case "$PLATFORM_NAME" in
  iphonesimulator) TARGET=aarch64-apple-ios-sim ;;
  iphoneos) TARGET=aarch64-apple-ios ;;
  *) echo "error: no Rust target for $PLATFORM_NAME" >&2; exit 1 ;;
esac
if [ "$CONFIGURATION" = release ]; then PROFILE=release; FLAGS=--release; else PROFILE=debug; FLAGS=; fi

# Xcode's SDKROOT is the iPad's. Build scripts and macros run on the Mac, so
# cargo finds each platform's SDK itself.
env -u SDKROOT cargo build --lib --target "$TARGET" $FLAGS

mkdir -p "$PROJECT_DIR/Externals/arm64/$PROFILE"
cp "target/$TARGET/$PROFILE/libblitzave_app_lib.a" "$PROJECT_DIR/Externals/arm64/$PROFILE/libapp.a"
