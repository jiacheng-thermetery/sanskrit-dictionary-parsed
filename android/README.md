# Sanskrit Words for Android

An app that runs sktwords on a phone, without a connection. Type, paste or send it a line of
classical Sanskrit; it divides the line into words and gives each word's dictionary form,
grammar, meaning and parts. In most apps you can select text and choose "Sanskrit Words" from
the menu of the selection, or use Share.

The app asks for no permission, not even for the internet, so nothing you type can leave the
device.

- Android 7.0 (API 24) or later, 64-bit ARM. The x86_64 version is for emulators.
- About 75 MB to download. After the first start it takes about 125 MB more, for the unpacked
  dictionary and the Python files; unpacking needs 150 MB free.
- It uses about 400 MB of memory (measured in an emulator, not on a phone).

## Install it on a phone

Copy the APK to the phone and open it there. Android asks once whether the app you opened it
from may install apps. Or, with USB debugging switched on:

    adb install -r app-release.apk

An update must be signed with the same key as the installed app. An APK that was built without a
key of your own (see "Sign it with your own key") has the debug key of the machine it was built on.
That key is different on every machine and is lost with it. An APK from another machine can then only
be installed after the old app is removed, and that deletes the app's history and settings.

If you want to pass the APK on or publish it, first read "What the Android app contains" in
`THIRD_PARTY.md`: the source of one data file states no licence for it.

## Build it

On Linux, from the repository root, with curl, unzip, a JDK (17 or later), rustup, a C compiler
(gcc or clang, with which cargo links its build scripts) and Python 3.13. The minor version of Python must be 3.13, because it compiles the app's Python files.

    python3.13 -m venv .venv && . .venv/bin/activate
    pip install -e .
    skt --setup                                  # vidyut's data, into data/vidyut
    export ANDROID_HOME="$HOME/android/sdk"       # any place you can write to
    android/scripts/setup_toolchain.sh           # Android SDK and NDK, into that place
    . "$HOME/android/env.sh"                     # the script writes it beside the SDK
    android/scripts/build_vidyut_wheels.sh       # vidyut for Android, into android/wheels
    cd android
    ./gradlew assembleRelease -Pabis=arm64-v8a

The APK is `app/build/outputs/apk/release/app-release.apk`. Keep the virtual environment active
and `env.sh` sourced in the shell that runs Gradle.

| Property | Default | Meaning |
|---|---|---|
| `-Pabis=` | `arm64-v8a,x86_64` | processors to build for |
| `-PbuildPython=` | `python3.13` | the Python to build with; it must have vidyut installed |
| `-PdataDir=` | `../data` | where `skt --setup` has put the data |

`./gradlew testDebugUnitTest lint` runs the unit tests and Android's checks.

Two scripts make assets, and Gradle runs both by itself:

- `scripts/prepare_assets.py` packs the files of vidyut's data that the engine needs and the
  engine's caches, and tries the result once. It builds caches that are missing or out of date.
  It never reads `data/mw`.
- `scripts/prepare_licenses.py` collects the licence texts. Those of the Rust libraries come from
  cargo's download directory, where `build_vidyut_wheels.sh` has put them.

### Sign it with your own key

Without further steps a release build is signed with the debug key of the machine. To use your
own, create `android/keystore.properties`, which git ignores:

    storeFile=/path/to/your.jks
    storePassword=...
    keyAlias=...
    keyPassword=...

## How it works

- `App` owns `Engine`, which starts with the process. It has one worker thread, on which Python
  (through [Chaquopy](https://chaquo.com/chaquopy/)) runs and answers one request after another.
- `DataInstaller` unpacks `assets/data/bundle.zip` into the app's private files at the first
  start and whenever the stamp in `assets/data/manifest.txt` (app version and a hash of the
  contents) has changed. It writes to a temporary directory and renames it when it is whole.
- `MainActivity` shows `assets/ui/index.html` in a WebView and passes requests and answers between
  the page and the engine. The page is not loaded again when the phone is turned or the theme changes.
- `sktwords/mobile.py`, in the repository root, is the Python side.

The data is packed as a zip archive, which the APK stores as it is: 110 MB become 42 MB. As xz it
would be 29 MB, but unpacking took five times as long (2.5 against 0.5 seconds on a desktop
computer) and needs a further library.

## What is inside, and under which licences

| Part | Licence |
|---|---|
| this app and sktwords | Apache License 2.0 |
| dictionary and frequency tables, derived from the Digital Corpus of Sanskrit (Oliver Hellwig) | CC BY 4.0 |
| vidyut 0.4.0 | MIT |
| the Rust libraries in vidyut | mostly MIT or Apache 2.0; priority-queue under MPL 2.0 |
| vidyut's data (kosha, list of roots, sandhi rules) | see `THIRD_PARTY.md`: not stated for every file |
| Chaquopy | MIT |
| Python 3.13 and its libraries | PSF licence and others |
| AndroidX, Kotlin | Apache License 2.0 |

The texts are in the app under About, Licences. The Monier-Williams dictionary is not in the app,
nor is anything made from it by this project; its licence does not allow every use. (Meanings in the
Digital Corpus of Sanskrit coincide in part with its wording; see `THIRD_PARTY.md`.)

## What was tested

- The unit tests, on a desktop computer: unpacking, also after being stopped halfway, with a damaged
  archive and without enough space; and how text is passed to the page.
- The Python files, resources and data taken out of a built APK, run with desktop Python 3.13 and
  desktop vidyut: same answers as in the repository, and no cache built again.
- The page, in desktop Chromium: `scripts/ui_check.mjs`.
- The x86_64 build, on Android 11 in an emulator without hardware acceleration (WebView 83): first
  start, a start after the unpacking was cut off, text shared from the shell while the app was
  closed, unpacking or running, rotation, dark theme, font size, keyboard, back key, clipboard, and
  the loss of the page's process. For nine texts, three of them with typographic apostrophes, quotation
  marks and dashes, the answer was the same as on the desktop, character by character. The app used
  403 to 411 MB of memory (total PSS, `dumpsys meminfo`).

- The arm64-v8a build's Python, vidyut library and engine, taken out of a built APK and run as ARM
  code under QEMU user-mode emulation with Android 13's own linker and C library: 138 texts gave the
  same answers as the desktop, character by character, and all 57 native modules of Python loaded.
  This covers the engine only: not the Kotlin side, not the unpacking at the first start, not the page.

Not tested: the arm64-v8a app as a whole, which phones use, has not been run on a phone or an ARM
emulator. Starting and answering times on a phone are not known either, because the emulators are
many times slower than any phone. On Android 14 in the same kind of emulator the engine
loaded, but the system's WebView crashed there with every page, so the interface was not seen on it.
