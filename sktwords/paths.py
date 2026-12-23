"""Where data lives.

Small, redistributable resources ship inside the package (``sktwords/resources``).
Large or separately licensed data is downloaded by ``skt setup`` into a data
directory that is never committed:

    <data>/vidyut/   vidyut's kosha, sandhi rules, dhātupāṭha (MIT)
    <data>/mw/       optional Monier-Williams database (CC BY-NC-SA 3.0)
    <data>/dcs/      Digital Corpus of Sanskrit checkout, developers only (CC BY 4.0)
"""

from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
RESOURCES = PACKAGE_DIR / "resources"

VIDYUT_DATA_URL = (
    "https://github.com/ambuda-org/vidyut/releases/download/py-0.4.0/data-0.4.0.zip"
)
MW_URL = (
    "https://raw.githubusercontent.com/sanskrit-lexicon/csl-orig/master/v02/mw/mw.txt"
)


def data_dir() -> Path:
    """Return the data directory, without creating it.

    Order: ``$SKTWORDS_DATA``, then ``data/`` beside the package (a source
    checkout), then ``~/.local/share/sktwords``.
    """
    env = os.environ.get("SKTWORDS_DATA")
    if env:
        return Path(env).expanduser()
    dev = PACKAGE_DIR.parent / "data"
    if dev.is_dir():
        return dev
    return Path.home() / ".local" / "share" / "sktwords"


def vidyut_dir() -> Path:
    return data_dir() / "vidyut"


def mw_dir() -> Path:
    return data_dir() / "mw"


def dcs_dir() -> Path:
    return data_dir() / "dcs"
