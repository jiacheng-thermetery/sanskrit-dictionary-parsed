#!/usr/bin/env bash
# Build Android wheels of vidyut's Python bindings, for Chaquopy to install.
#
# Needs a machine prepared by setup_toolchain.sh, and Python 3.11 or later.
#   ABIS       ABIs to build        (default "arm64-v8a x86_64")
#   CACHE_DIR  downloads and builds (default ~/.cache/sktwords-android)
# Writes android/wheels/*.whl and the crate licence list shown by the app.
#
# The sdist does not build as published: its crates inherit dependencies from a
# workspace root manifest that is not in it. That manifest is rebuilt here from
# the requirements recorded in vidyut's crates on crates.io. The dependency
# versions are those of the official desktop wheel, so that results are the
# same: its debug information and the lock files in those crates name them.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CACHE_DIR="${CACHE_DIR:-$HOME/.cache/sktwords-android}"
ABIS="${ABIS:-arm64-v8a x86_64}"
API=24                      # the app's minSdk
OUT="$HERE/wheels"
LICENSES="$HERE/app/src/main/assets/licenses/rust_crates.txt"

VERSION=0.4.0
SDIST=vidyut-$VERSION.tar.gz
SDIST_URL=https://files.pythonhosted.org/packages/69/b5/6876b3f807ac38812c6e29eb43738d28a6a21c2aed456486e654997efcdd/$SDIST
SDIST_SHA256=fb776ec751e66c8d44bd94ef71008f9ea05284f51055aa009cfaef33ccf5f454

# Chaquopy's Python for Android: the library that the extension links to
TARGET=3.13.16-0
TARGET_URL=https://repo.maven.apache.org/maven2/com/chaquo/python/target/$TARGET
declare -A TARGET_SHA256=(
    [arm64-v8a]=fae8cfd4d3910b6f978b22279fe820c0c6ba49d0ea20f7b106aa6130f1c8f355
    [x86_64]=77a6a3325aff0a171c36c11c8c3b2204a53783a3d42c29cff10a5ddecee5bfb6
)
declare -A TRIPLE=(
    [arm64-v8a]=aarch64-linux-android
    [x86_64]=x86_64-linux-android
)

if [ -z "${ANDROID_NDK_HOME:-}" ] && [ -f /opt/android/env.sh ]; then
    . /opt/android/env.sh
fi
: "${ANDROID_NDK_HOME:?not set: run setup_toolchain.sh and source its env.sh}"
LLVM="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64"
for tool in curl sha256sum tar unzip cargo rustc python3; do
    command -v "$tool" >/dev/null || { echo "missing: $tool" >&2; exit 1; }
done
for abi in $ABIS; do
    [ -n "${TRIPLE[$abi]:-}" ] || { echo "unknown ABI: $abi" >&2; exit 1; }
done

fetch() {  # url file sha256
    if ! echo "$3  $2" | sha256sum -c --status 2>/dev/null; then
        curl -fsSL --retry 3 -o "$2.part" "$1"
        echo "$3  $2.part" | sha256sum -c --quiet -
        mv "$2.part" "$2"
    fi
}

mkdir -p "$CACHE_DIR" "$OUT" "$(dirname "$LICENSES")"
CACHE_DIR="$(cd "$CACHE_DIR" && pwd)"
SRC="$CACHE_DIR/src/vidyut-$VERSION"
fetch "$SDIST_URL" "$CACHE_DIR/$SDIST" "$SDIST_SHA256"
rm -rf "$CACHE_DIR/src"
mkdir -p "$CACHE_DIR/src"
tar xzf "$CACHE_DIR/$SDIST" -C "$CACHE_DIR/src"

# --- Workspace root -------------------------------------------------------
# The release profile is cargo's default, as in the official wheel, which also
# keeps debug information; "strip" removes it here (80 MB).
cat > "$SRC/Cargo.toml" <<'TOML'
[workspace]
resolver = "2"
members = ["bindings-python"]

[workspace.dependencies]
clap = { version = "4.0.12", features = ["derive"] }
env_logger = "0.11.6"
log = "0.4.22"
rmp-serde = "1.3.0"
rustc-hash = "2.1.0"
serde = { version = "1.0.150", features = ["derive"] }

[profile.release]
strip = true
TOML

# Tests and benchmarks are not built: drop what only they need, so that the
# lock file in the sdist covers every dependency.
python3 -I - "$SRC"/vidyut-*/Cargo.toml "$SRC/vidyut-prakriya/test_utils/Cargo.toml" <<'PY'
import sys
for path in sys.argv[1:]:
    kept, skip = [], False
    for line in open(path, encoding="utf-8"):
        if line.startswith("["):
            skip = line.startswith(("[dev-dependencies", "[[bench]]"))
        if not skip:
            kept.append(line)
    open(path, "w", encoding="utf-8").writelines(kept)
PY

cp "$SRC/bindings-python/Cargo.lock" "$SRC/Cargo.lock"
cd "$SRC"
for pin in \
    wasm-bindgen=0.2.99 js-sys=0.3.76 aho-corasick=1.1.2 enumset=1.1.3 \
    darling=0.20.3 itoa=1.0.6 memchr=2.7.1 num-traits=0.2.18 ryu=1.0.13 \
    serde=1.0.217 serde_derive=1.0.217 tinyvec=1.6.0 \
    unicode-normalization=0.1.22 syn@2.0.89=2.0.87 proc-macro2=1.0.89 \
    unicode-ident=1.0.8 autocfg=1.1.0 anstream=0.6.15 anstyle-query=1.1.1
do
    cargo update --quiet -p "${pin%=*}" --precise "${pin##*=}"
done
python3 -I - Cargo.lock <<'PY'
import hashlib, sys, tomllib
expected = "379d7828762f4075995c52da1907091d42adf1877ce44e996f814b84981dad45"
packages = tomllib.load(open(sys.argv[1], "rb"))["package"]
text = "\n".join(sorted(f"{p['name']} {p['version']} {p.get('checksum', '-')}" for p in packages))
found = hashlib.sha256(text.encode()).hexdigest()
if found != expected:
    sys.exit(f"dependency versions are not the pinned ones ({found})")
PY

# --- Build ----------------------------------------------------------------
rustc --version
: > "$CACHE_DIR/crates.txt"
for abi in $ABIS; do
    triple="${TRIPLE[$abi]}"
    echo "== $abi"
    zip="target-$TARGET-$abi.zip"
    fetch "$TARGET_URL/$zip" "$CACHE_DIR/$zip" "${TARGET_SHA256[$abi]}"
    rm -rf "$CACHE_DIR/python/$abi"
    mkdir -p "$CACHE_DIR/python/$abi"
    unzip -q "$CACHE_DIR/$zip" "jniLibs/$abi/libpython3*" -d "$CACHE_DIR/python/$abi"
    libdir="$CACHE_DIR/python/$abi/jniLibs/$abi"

    # Stable ABI of Python 3.7 or later, as in the official wheel
    cat > "$CACHE_DIR/pyo3-$abi.txt" <<CFG
implementation=CPython
version=3.7
shared=true
abi3=true
lib_name=python3
lib_dir=$libdir
pointer_width=64
build_flags=
suppress_build_script_link_lines=false
CFG

    # libpython3.so defines no symbols: it only brings in libpython3.13.so. rustc
    # links with --as-needed, which drops such a library, so it is named again
    # at the end without that option. The remapping keeps this machine's paths
    # out of the library.
    linker_var="CARGO_TARGET_$(echo "$triple" | tr 'a-z-' 'A-Z_')_LINKER"
    sep=$'\x1f'
    env "$linker_var=$LLVM/bin/$triple$API-clang" \
        PYO3_CONFIG_FILE="$CACHE_DIR/pyo3-$abi.txt" \
        CARGO_TARGET_DIR="$CACHE_DIR/build" \
        CARGO_ENCODED_RUSTFLAGS="-Clink-arg=-Wl,-z,max-page-size=16384${sep}-Clink-arg=-Wl,--no-as-needed,$libdir/libpython3.so,--as-needed${sep}--remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo${sep}--remap-path-prefix=$SRC=/vidyut" \
        cargo rustc --quiet --locked --release --lib -p vidyut-python --target "$triple" \
        --config 'build.warnings="allow"' -- --cap-lints allow
    lib="$CACHE_DIR/build/$triple/release/libvidyut.so"

    # Crates linked into the library (not the build tools and macros)
    cargo tree --quiet --locked -p vidyut-python --target "$triple" \
        -e normal,no-proc-macro --prefix none -f '{p}|{l}' >> "$CACHE_DIR/crates.txt"

    # Check the library, then write the wheel
    python3 -I - "$SRC" "$lib" "$abi" "$OUT" "$LLVM" "$libdir" "$triple" "$API" <<'PY'
import base64, hashlib, pathlib, re, subprocess, sys, zipfile

src, lib, abi, out, llvm, pylib, triple, api = sys.argv[1:]
src = pathlib.Path(src)


def run(tool, *args):
    return subprocess.run([f"{llvm}/bin/{tool}", *args], check=True,
                          capture_output=True, text=True).stdout


def symbols(*args):
    """Names without the version suffix (memcpy@LIBC)."""
    return {line.split()[-1].split("@")[0] for line in run("llvm-nm", "-D", *args).splitlines()}


# A fault in any of these would only show on the phone
header = run("llvm-readelf", "-hdlW", lib)
machine = {"arm64-v8a": "AArch64", "x86_64": "X86-64"}[abi]
assert re.search(rf"Machine:.*{machine}", header), "wrong machine type"
needed = set(re.findall(r"\(NEEDED\).*\[(.*)\]", header))
assert "libpython3.so" in needed, needed
assert needed <= {"libpython3.so", "libc.so", "libm.so", "libdl.so"}, needed
aligns = [int(line.split()[-1], 16) for line in header.splitlines() if line.split()[:1] == ["LOAD"]]
assert aligns and all(a >= 0x4000 for a in aligns), aligns
assert "PyInit_vidyut" in symbols("--defined-only", lib), "no PyInit_vidyut"
system = f"{llvm}/sysroot/usr/lib/{triple}/{api}"
available = symbols("--defined-only", f"{pylib}/libpython3.13.so")
for name in ("libc", "libm", "libdl"):
    available |= symbols("--defined-only", f"{system}/{name}.so")
undefined = {line.split()[-1].split("@")[0]
             for line in run("llvm-nm", "-D", "--undefined-only", lib).splitlines()
             if line.split()[0] == "U"}          # weak ones may be absent
assert undefined <= available, undefined - available
data = pathlib.Path(lib).read_bytes()
assert str(src).encode() not in data and str(pathlib.Path.home()).encode() + b"/" not in data, \
    "path of the build machine in the library"

tag = f"cp37-abi3-android_{api}_{abi.replace('-', '_')}"
info = "vidyut-0.4.0.dist-info"
files = {}
for path in sorted((src / "vidyut").iterdir()):    # not docs/
    if path.suffix in (".py", ".pyi") or path.name == "py.typed":
        files[f"vidyut/{path.name}"] = path.read_bytes()
files["vidyut/vidyut.abi3.so"] = data
files[f"{info}/METADATA"] = (src / "PKG-INFO").read_bytes()
files[f"{info}/WHEEL"] = (
    "Wheel-Version: 1.0\nGenerator: build_vidyut_wheels.sh\n"
    f"Root-Is-Purelib: false\nTag: {tag}\n").encode()
files[f"{info}/licenses/LICENSE.md"] = (src / "LICENSE.md").read_bytes()
record = "".join(
    f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b'=').decode()},{len(body)}\n"
    for name, body in files.items())
files[f"{info}/RECORD"] = (record + f"{info}/RECORD,,\n").encode()

wheel = pathlib.Path(out) / f"vidyut-0.4.0-{tag}.whl"
with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as archive:
    for name, body in files.items():
        entry = zipfile.ZipInfo(name)              # fixed date: repeatable output
        entry.compress_type = zipfile.ZIP_DEFLATED
        entry.external_attr = (0o100755 if name.endswith(".so") else 0o100644) << 16
        archive.writestr(entry, body)
print(f"{wheel.name}: {wheel.stat().st_size} bytes, library {len(data)} bytes, needs {sorted(needed)}")
PY
done

# --- Licence list ---------------------------------------------------------
python3 -I - "$CACHE_DIR/crates.txt" "$(rustc --version | cut -d' ' -f2)" > "$LICENSES.new" <<'PY'
import re, sys
crates = {("std (the Rust standard library)", sys.argv[2]): "MIT OR Apache-2.0"}
for line in open(sys.argv[1], encoding="utf-8"):
    package, licence = line.strip().removesuffix(" (*)").split("|")
    name, version = package.split()[:2]
    if not licence and name.startswith("vidyut-"):
        licence = "MIT"                            # LICENSE.md of the sdist
    if not licence:
        sys.exit(f"no licence declared: {package}")
    crates[name, version.lstrip("v")] = re.sub(r"\s*/\s*", " OR ", licence)
print("Rust crates compiled into the vidyut library in this app: name, version, licence.")
for (name, version), licence in sorted(crates.items()):
    print(f"{name} {version}: {licence}")
PY
mv "$LICENSES.new" "$LICENSES"
echo "wheels in $OUT"
