#!/usr/bin/env bash
# Install the Android build toolchain. Safe to run again.
# SDK location: $ANDROID_HOME (default /opt/android/sdk); env.sh is written beside it.
# Needs: curl, unzip, sha1sum, a JDK (17 or later) and rustup.
# Running it accepts the Android SDK licences.
set -euo pipefail

SDK="${ANDROID_HOME:-/opt/android/sdk}"
ENV_FILE="$(dirname "$SDK")/env.sh"

CMDLINE_ZIP=commandlinetools-linux-14742923_latest.zip   # cmdline-tools 20.0
CMDLINE_SHA1=48833c34b761c10cb20bcd16582129395d121b27
PLATFORM=android-35
BUILD_TOOLS=35.0.0                                       # default of AGP 8.13
NDK=30.0.16248370                                        # r30 LTS, 16 KB pages by default

for tool in curl unzip sha1sum java rustup; do
    command -v "$tool" >/dev/null || { echo "missing: $tool" >&2; exit 1; }
done

# Command-line tools, which provide sdkmanager. Pinned: from 24.0 sdkmanager
# is a shim that downloads another tool which reports usage data.
SDKMANAGER="$SDK/cmdline-tools/latest/bin/sdkmanager"
if [ ! -x "$SDKMANAGER" ]; then
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    curl -fsSL --retry 3 -o "$tmp/tools.zip" "https://dl.google.com/android/repository/$CMDLINE_ZIP"
    echo "$CMDLINE_SHA1  $tmp/tools.zip" | sha1sum -c -
    unzip -q "$tmp/tools.zip" -d "$tmp/x"
    mkdir -p "$SDK/cmdline-tools"
    rm -rf "$SDK/cmdline-tools/latest"
    mv "$tmp/x/cmdline-tools" "$SDK/cmdline-tools/latest"
fi

# sdkmanager does not read HTTPS_PROXY by itself
proxy=()
if [ -n "${HTTPS_PROXY:-}" ]; then
    hostport="${HTTPS_PROXY#*://}"
    hostport="${hostport##*@}"
    hostport="${hostport%%/*}"
    proxy=(--proxy=http "--proxy_host=${hostport%:*}" "--proxy_port=${hostport##*:}")
fi
sdk() { "$SDKMANAGER" --sdk_root="$SDK" "${proxy[@]}" "$@"; }

# Licences, then packages (installed ones are skipped). No system image here.
# "|| true": yes dies of SIGPIPE once sdkmanager exits.
{ yes || true; } | sdk --licenses >/dev/null
{ yes || true; } | sdk --install \
    "platform-tools" \
    "platforms;$PLATFORM" \
    "build-tools;$BUILD_TOOLS" \
    "ndk;$NDK" \
    "emulator" >/dev/null

# Rust targets for the native wheels
rustup target add aarch64-linux-android x86_64-linux-android

# Environment file for later shells
cat > "$ENV_FILE" <<EOF
export ANDROID_HOME="$SDK"
export ANDROID_SDK_ROOT="$SDK"
export ANDROID_NDK_HOME="$SDK/ndk/$NDK"
export PATH="$SDK/platform-tools:$SDK/cmdline-tools/latest/bin:$SDK/emulator:$SDK/ndk/$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin:\$PATH"
EOF

echo "Android SDK in $SDK; source $ENV_FILE"
