#!/usr/bin/env python3
"""Collect the licences of what the APK carries, with the index the About page reads.

    python android/scripts/prepare_licenses.py --out DIR

Gradle runs this before it merges the assets. Writes ``DIR/licenses/index.json``
([{"title", "file"}]) and the texts, except rust_crates.txt, which is in the
app's own assets. The texts of the Rust crates come from cargo's registry on
this machine, where build_vidyut_wheels.sh has put them; the rest is in the
repository (the root, and android/licenses).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

ANDROID = Path(__file__).resolve().parents[1]
ROOT = ANDROID.parent
CRATES = ANDROID / "app/src/main/assets/licenses/rust_crates.txt"
TEXTS = ANDROID / "licenses"

INDEX = [
    ("Sanskrit Words: Apache License 2.0", "LICENSE.txt", ROOT / "LICENSE"),
    ("Sanskrit Words: notice", "NOTICE.txt", ROOT / "NOTICE"),
    ("Dictionary, corpus and grammar data", "THIRD_PARTY.txt", ROOT / "THIRD_PARTY.md"),
    ("Other parts of this app", "app_components.txt", TEXTS / "app_components.txt"),
    ("vidyut: MIT License", "vidyut.txt", None),
    ("Rust libraries in vidyut: list", "rust_crates.txt", CRATES),
    ("Rust libraries in vidyut: licences", "rust_licenses.txt", None),
    ("Mozilla Public License 2.0", "MPL-2.0.txt", TEXTS / "MPL-2.0.txt"),
    ("Chaquopy: MIT License", "chaquopy.txt", TEXTS / "chaquopy.txt"),
    ("Python and the libraries in it", "cpython.txt", TEXTS / "cpython.txt"),
]
# one alternative of a dual licence is enough; the short ones first
PREFERRED = ("LICENSE-MIT", "LICENSE-MIT.md", "LICENSE", "LICENSE-BOOST")
WITHOUT_TEXT = {        # crates that ship no licence file
    "priority-queue": "Used under the Mozilla Public License 2.0, whose text is in this app. "
                      "Source: https://crates.io/crates/priority-queue/{version}",
}


def vidyut_license() -> str:
    wheels = sorted((ANDROID / "wheels").glob("vidyut-*.whl"))
    if not wheels:
        sys.exit("no vidyut wheel in android/wheels: run android/scripts/build_vidyut_wheels.sh")
    with zipfile.ZipFile(wheels[0]) as z:
        name = next(n for n in z.namelist() if n.endswith("/LICENSE.md"))
        return z.read(name).decode("utf-8")


def crate_licenses() -> str:
    registry = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo")) / "registry" / "src"
    std = (TEXTS / "rust_std.txt").read_text("utf-8")
    texts: dict[str, list[str]] = {}        # crates with the same text share it
    missing = []
    for line in CRATES.read_text("utf-8").splitlines()[1:]:
        name, version = re.fullmatch(r"(.+) (\S+): .+", line).groups()
        if name.startswith("vidyut-"):
            text = "See the licence of vidyut."
        elif name.startswith("std "):
            text = std
        elif name in WITHOUT_TEXT:
            text = WITHOUT_TEXT[name].format(version=version)
        else:
            found = [d / f for d in sorted(registry.glob(f"*/{name}-{version}")) for f in PREFERRED
                     if (d / f).is_file()]
            if not found:
                missing.append(f"{name} {version}")
                continue
            text = found[0].read_text("utf-8")
        texts.setdefault(text.strip().replace("\r\n", "\n"), []).append(f"{name} {version}")
    if missing:
        sys.exit(f"no licence text under {registry} for: {', '.join(missing)}\n"
                 "Run android/scripts/build_vidyut_wheels.sh, which downloads the crates.")
    rule = "=" * 60
    return "\n\n".join(f"{rule}\n{', '.join(names)}\n{rule}\n\n{text}"
                       for text, names in texts.items()) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out / "licenses"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    made = {"vidyut.txt": vidyut_license, "rust_licenses.txt": crate_licenses}
    for _, name, source in INDEX:
        if source != CRATES:
            (out / name).write_text(source.read_text("utf-8") if source else made[name](), "utf-8")
    (out / "index.json").write_text(
        json.dumps([{"title": t, "file": n} for t, n, _ in INDEX], indent=1) + "\n", "utf-8")


if __name__ == "__main__":
    main()
