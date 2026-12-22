#!/usr/bin/env python3
"""Pack the data the engine reads into one archive for the app.

    python android/scripts/prepare_assets.py --out DIR [--data DIR] [--app-version X.Y.Z]

Gradle runs this before it merges the assets. Needs vidyut installed (the
version of pyproject.toml) and vidyut's data in ``<data>/vidyut`` (``skt --setup``).
Writes into DIR:

    data/bundle.zip     the files, compressed (the APK stores the archive as it is)
    data/manifest.txt   "stamp <app version>-<hash of the contents>", then "<bytes> <path>"

Only the files named here and the engine's own caches are packed. The caches
are taken from ``<data>/cache`` when they are current and built otherwise, in a
staging directory that has nothing else in it, so that nothing made from an
optional dictionary can get in. The result is tried once with a fresh process:
an engine that would rebuild a cache on the phone fails the build.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIDYUT_FILES = (                    # what sktwords opens or asks for of vidyut's data
    "vidyut/kosha/padas.fst",
    "vidyut/kosha/registry.msgpack",
    "vidyut/prakriya/dhatupatha.tsv",       # only looked for (setup_data.vidyut_data_present)
    "vidyut/sandhi/rules.csv",
)
TRY = "from sktwords import mobile; print(mobile.warm_up())"


def app_version() -> str:
    return re.search(r'(?m)^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text())[1]


def state(directory: Path) -> dict[str, tuple[int, int]]:
    return {p.relative_to(directory).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in directory.rglob("*") if p.is_file()}


def build_stage(data: Path, stage: Path) -> list[str]:
    """Fill ``stage`` like a data directory; returns the paths to pack."""
    for name in VIDYUT_FILES:
        if not (data / name).is_file():
            sys.exit(f"{data / name} is missing: run `skt --setup` first")
        (stage / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(data / name, stage / name)
    for part in ("stems", "tables"):
        if (data / "cache" / part).is_dir():
            shutil.copytree(data / "cache" / part, stage / "cache" / part,
                            ignore=shutil.ignore_patterns("*.tmp-*"))
    before = state(stage)

    os.environ["SKTWORDS_DATA"] = str(stage)
    sys.path.insert(0, str(ROOT))
    sys.dont_write_bytecode = True
    from sktwords.engine import build_caches
    caches = [f"cache/{name}" for name in build_caches(stage)]
    after = state(stage)
    rebuilt = [name for name in caches if before.get(name) != after[name]]
    if rebuilt:
        print(f"built {len(rebuilt)} cache files that {data / 'cache'} lacked or had out of date")
    return sorted([*VIDYUT_FILES, *caches])


def try_out(stage: Path) -> None:
    before = state(stage)
    env = {**os.environ, "SKTWORDS_DATA": str(stage), "PYTHONPATH": str(ROOT),
           "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-c", TRY], env=env, cwd=stage,
                          capture_output=True, text=True)
    if done.returncode or done.stderr or not json.loads(done.stdout)["ok"]:
        sys.exit(f"the engine does not run on the packed data:\n{done.stdout}{done.stderr}")
    if state(stage) != before:
        sys.exit("the engine rebuilt a cache that had just been built")


def pack(stage: Path, names: list[str], version: str, out: Path) -> None:
    shutil.rmtree(out, ignore_errors=True)
    (out / "data").mkdir(parents=True)
    digest = hashlib.sha256()
    lines = []
    with zipfile.ZipFile(out / "data" / "bundle.zip", "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        for name in names:
            body = (stage / name).read_bytes()
            digest.update(f"{name}\0{len(body)}\0".encode() + body)
            lines.append(f"{len(body)} {name}")
            archive.writestr(zipfile.ZipInfo(name), body, zipfile.ZIP_DEFLATED, 9)
    stamp = f"{version}-{digest.hexdigest()[:16]}"
    (out / "data" / "manifest.txt").write_text("\n".join([f"stamp {stamp}", *lines]) + "\n")
    size = (out / "data" / "bundle.zip").stat().st_size
    total = sum(int(line.split()[0]) for line in lines)
    print(f"{stamp}: {len(names)} files, {total} bytes, packed {size}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--app-version", default=app_version())
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sktwords-data-") as tmp:
        stage = Path(tmp)
        names = build_stage(args.data.resolve(), stage)
        try_out(stage)
        pack(stage, names, args.app_version, args.out.resolve())


if __name__ == "__main__":
    main()
