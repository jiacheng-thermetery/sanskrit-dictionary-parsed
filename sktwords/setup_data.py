"""Download and prepare the data that is not shipped with the package.

``ensure_vidyut_data()``  vidyut's kosha, sandhi rules and dhātupāṭha (MIT), needed to run.
``fetch_mw()``            Monier-Williams from the Cologne Digital Sanskrit Dictionaries
                          (CC BY-NC-SA 3.0), optional; only fetched when the user asks.
                          Builds ``<data>/mw/mw.sqlite`` from ``mw.txt`` (downloaded only if absent).

Both write under `paths.data_dir()`, which is never committed.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Optional

from . import paths
from .labels import iast
from .lexicon import concise, fold_key

_CHUNK = 1 << 16
_USER_AGENT = "sktwords-setup"


def _report(label: str, done: int, total: int) -> None:
    mb = done / 1e6
    if total:
        sys.stderr.write(f"\r{label}: {mb:6.1f} / {total / 1e6:.1f} MB ({100 * done // total:3d} %)")
    else:
        sys.stderr.write(f"\r{label}: {mb:6.1f} MB")
    sys.stderr.flush()


def download(url: str, dest: Path, label: Optional[str] = None, quiet: bool = False) -> Path:
    """Fetch ``url`` into ``dest``, showing progress on stderr.

    The body is written to ``<dest>.part`` and renamed when complete, so an
    interrupted download never leaves a truncated ``dest``. urllib's default
    opener is used, which honours ``HTTPS_PROXY`` and ``SSL_CERT_FILE``.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    label = label or dest.name
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, open(part, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            shown = -1
            while True:
                block = response.read(_CHUNK)
                if not block:
                    break
                out.write(block)
                done += len(block)
                if not quiet and done >> 20 != shown:
                    shown = done >> 20
                    _report(label, done, total)
            if not quiet:
                _report(label, done, total)
                sys.stderr.write("\n")
        if total and done != total:
            raise OSError(f"{url}: got {done} of {total} bytes")
        os.replace(part, dest)
    finally:
        if part.exists():
            part.unlink()
    return dest


def safe_extract(archive: zipfile.ZipFile, target: Path) -> list[Path]:
    """Unpack ``archive`` into ``target``, refusing members that would land outside it."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    root = target.resolve()
    # Check every member before writing any, so a bad archive unpacks nothing.
    plan = []
    for info in archive.infolist():
        name = info.filename
        dest = (root / name).resolve()
        if (name.startswith(("/", "\\")) or (len(name) > 1 and name[1] == ":")
                or not dest.is_relative_to(root)):
            raise ValueError(f"zip member {name!r} would be written outside {target}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError(f"zip member {name!r} is a symbolic link")
        plan.append((info, dest))
    written = []
    for info, dest in plan:
        if info.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(info) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out, _CHUNK)
        written.append(dest)
    return written


def vidyut_data_present(data_dir: Optional[os.PathLike | str] = None) -> bool:
    base = (Path(data_dir) if data_dir else paths.data_dir()) / "vidyut"
    return ((base / "kosha" / "padas.fst").is_file()
            and (base / "sandhi" / "rules.csv").is_file()
            and (base / "prakriya" / "dhatupatha.tsv").is_file())


def ensure_vidyut_data(data_dir: Optional[os.PathLike | str] = None, force: bool = False,
                       quiet: bool = False) -> Path:
    """Make sure ``<data>/vidyut`` holds vidyut's data; download and unpack it if not.

    Returns the vidyut directory. The archive (about 32 MB, 81 MB unpacked) is
    deleted after unpacking.
    """
    base = Path(data_dir) if data_dir else paths.data_dir()
    target = base / "vidyut"
    if not force and vidyut_data_present(base):
        return target
    archive = base / "vidyut-data.zip"
    download(paths.VIDYUT_DATA_URL, archive, "vidyut data", quiet=quiet)
    try:
        with zipfile.ZipFile(archive) as z:
            safe_extract(z, target)
    finally:
        archive.unlink(missing_ok=True)
    if not vidyut_data_present(base):
        raise OSError(f"{paths.VIDYUT_DATA_URL} did not unpack into the expected layout")
    return target


# --------------------------------------------------------------------------- #
# Monier-Williams (optional)
# --------------------------------------------------------------------------- #

MW_DB_VERSION = 1
_L_LINE = re.compile(r"<L>([^<]+)<pc>[^<]*<k1>([^<]+)<k2>")
_S_TAG = re.compile(r"<s>(.*?)</s>")
_LS_TAG = re.compile(r"<ls[^>]*>.*?</ls>")
_LEX_TAG = re.compile(r"<lex>(.*?)</lex>")
_INFO_ROOT = re.compile(r'<info verb="root" cp="([^"]*)"')
_ANY_TAG = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"\s+")
_LEADER = re.compile(r"^.*?\u00a6\s*", re.S)  # headword part up to the broken bar


def _mw_text(markup: str) -> str:
    """Plain text of one Cologne-markup entry: Sanskrit in IAST, references dropped."""
    text = _LS_TAG.sub("", markup)
    text = _S_TAG.sub(lambda m: iast(m.group(1).replace("/", "").replace("\\", "").replace("^", "")), text)
    text = _ANY_TAG.sub("", text).replace("\u00a6", " ")
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return _SPACES.sub(" ", text).strip()


_LEAD_GRAMMAR = re.compile(
    r"^(?:(?:mfn|mf|fn|mn|m|f|n|ind|adj|Ved|Class|and|or|cl|P|Ā|Ātm|ifc|esp|[0-9]+)\b\.?\s*|[;,:()]\s*)+")
_FIRST_VERB_SENSE = re.compile(r"\bto [a-z]")


def _unparenthesize(text: str) -> str:
    out, depth = [], 0
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif not depth:
            out.append(ch)
    return _SPACES.sub(" ", "".join(out)).strip()


def _mw_short(body: str, grammar: str) -> str:
    """The first few senses of an entry, without the inflection data that opens it."""
    text = _unparenthesize(body)
    if grammar.startswith("cl."):
        m = _FIRST_VERB_SENSE.search(text)
        if m:
            text = text[m.start():]
    text = _LEAD_GRAMMAR.sub("", text).strip(" ,;:")
    return concise(text)


def _mw_grammar(markup: str) -> str:
    m = _INFO_ROOT.search(markup)
    if m:
        classes = ",".join(sorted(set(re.findall(r"\d+", m.group(1)))))
        return "cl." + classes if classes else "cl."
    m = re.search(r"<ab>cl\.</ab>\s*(\d+)", markup[:600])
    if m:
        return "cl." + m.group(1)
    m = _LEX_TAG.search(markup)
    if m:
        lex = re.sub(r"\(.*", "", _ANY_TAG.sub("", m.group(1)))
        return lex.strip(". ").replace(" ", "")
    return ""


def parse_mw(lines):
    """Entries (key, headword, grammar, short, body) of Cologne's ``mw.txt``.

    Continuation lines of an entry (their ``<L>`` number contains a dot) are
    appended to the entry they follow. ``short`` is the first few senses.
    """
    head = None
    chunks: list[str] = []

    def flush():
        if head is None:
            return None
        markup = "\n".join(chunks)
        body = _mw_text(_LEADER.sub("", markup, count=1))
        grammar = _mw_grammar(markup)
        return (fold_key(head[1]), head[1], grammar, _mw_short(body, grammar), body)

    for line in lines:
        line = line.rstrip("\n")
        if line.startswith("<L>"):
            m = _L_LINE.match(line)
            if m and "." not in m.group(1):
                done = flush()
                if done:
                    yield done
                head, chunks = (m.group(1), m.group(2)), []
            continue
        if line.startswith("<LEND>") or head is None:
            continue
        chunks.append(line)
    done = flush()
    if done:
        yield done


def build_mw_db(txt: Path, db: Path) -> int:
    """Write the sqlite database `Lexicon` reads from Cologne's ``mw.txt``; returns the entry count."""
    db = Path(db)
    tmp = db.with_name(db.name + ".part")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    try:
        con.execute("CREATE TABLE mw (seq INTEGER PRIMARY KEY, key TEXT NOT NULL, headword TEXT NOT NULL,"
                    " gram TEXT NOT NULL, short TEXT NOT NULL, body TEXT NOT NULL)")
        with open(txt, encoding="utf-8") as f:
            rows = ((n, *row) for n, row in enumerate(parse_mw(f)))
            con.executemany("INSERT INTO mw VALUES (?,?,?,?,?,?)", rows)
        con.execute("CREATE INDEX mw_key ON mw (key)")
        con.execute(f"PRAGMA user_version = {MW_DB_VERSION}")
        con.commit()
        count = con.execute("SELECT COUNT(*) FROM mw").fetchone()[0]
    finally:
        con.close()
    os.replace(tmp, db)
    return count


def fetch_mw(data_dir: Optional[os.PathLike | str] = None, force: bool = False,
             quiet: bool = False) -> Path:
    """Build ``<data>/mw/mw.sqlite``, the optional Monier-Williams database.

    Uses ``<data>/mw/mw.txt`` when it is there and downloads it from
    `paths.MW_URL` (Cologne Digital Sanskrit Dictionaries, CC BY-NC-SA 3.0)
    when not. Neither file is ever committed or shipped; the licence forbids
    commercial use, so this is only ever done on the user's request.
    Returns the path of the database.
    """
    base = Path(data_dir) if data_dir else paths.data_dir()
    target = base / "mw"
    txt, db = target / "mw.txt", target / "mw.sqlite"
    if db.is_file() and not force:
        return db
    if not txt.is_file():
        download(paths.MW_URL, txt, "Monier-Williams (mw.txt)", quiet=quiet)
    count = build_mw_db(txt, db)
    if not quiet:
        sys.stderr.write(f"mw.sqlite: {count} entries, {db.stat().st_size / 1e6:.0f} MB\n")
    return db
