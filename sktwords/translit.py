"""Script handling: anything the user types -> SLP1, and SLP1 -> display scripts."""

from __future__ import annotations

import re
import unicodedata

from vidyut.lipi import Scheme, detect, transliterate

_SCHEMES = {
    "slp1": Scheme.Slp1,
    "iast": Scheme.Iast,
    "iso": Scheme.Iso15919,
    "deva": Scheme.Devanagari,
    "devanagari": Scheme.Devanagari,
    "hk": Scheme.HarvardKyoto,
    "itrans": Scheme.Itrans,
    "velthuis": Scheme.Velthuis,
    "wx": Scheme.Wx,
}

# Roman schemes in which letter case carries no information, so capitalised
# proper names ("Rāma") must be lowered before conversion.
_CASELESS = {Scheme.Iast, Scheme.Iso15919}

_STOPS = {
    "k": "N", "K": "N", "g": "N", "G": "N",
    "c": "Y", "C": "Y", "j": "Y", "J": "Y",
    "w": "R", "W": "R", "q": "R", "Q": "R",
    "t": "n", "T": "n", "d": "n", "D": "n",
    "p": "m", "P": "m", "b": "m", "B": "m",
}

_SLP1_LETTERS = "aAiIuUfFxXeEoOMHkKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzshL'"
_NON_SLP1 = re.compile(f"[^{re.escape(_SLP1_LETTERS)}]+")


def scheme_of(name: str) -> Scheme:
    try:
        return _SCHEMES[name.lower()]
    except KeyError:
        raise ValueError(f"unknown scheme {name!r}; choose from {sorted(_SCHEMES)}") from None


def to_slp1(text: str, scheme: str | None = None) -> str:
    """Convert ``text`` to SLP1. The script is auto-detected unless ``scheme`` is given.

    Punctuation, digits and spacing are passed through; call `normalize` to
    clean them.
    """
    text = unicodedata.normalize("NFC", text)
    src = scheme_of(scheme) if scheme else (detect(text) or Scheme.HarvardKyoto)
    if src == Scheme.Slp1:
        return text
    if src in _CASELESS:
        text = text.lower()
    if src == Scheme.Iast:
        # many IAST texts write the anusvara with a dot above (ṁ), as ISO 15919 does
        text = text.replace("\u1e41", "\u1e43")
    return transliterate(text, src, Scheme.Slp1)


def unreadable(slp1: str, typed: str) -> list[str]:
    """Characters of a conversion to SLP1 that are neither SLP1 letters nor typed as such.

    Spaces, punctuation and digits the user typed pass; anything else (``ò``
    from an ``o`` read in the wrong scheme, ``2`` from an unknown ITRANS
    letter) is a letter that could not be read.
    """
    digits = any(c.isdigit() for c in typed)
    out = []
    for ch in slp1:
        if ch in _SLP1_LETTERS or ch.isspace() or ch in out:
            continue
        if (ch.isalpha() or unicodedata.category(ch).startswith("M")
                or (ch.isdigit() and not digits)):
            out.append(ch)
    return out


def from_slp1(text: str, scheme: str = "iast") -> str:
    """Convert SLP1 ``text`` to a display scheme ("iast", "deva", "hk", "slp1", ...)."""
    dst = scheme_of(scheme)
    if dst == Scheme.Slp1:
        return text
    return transliterate(text, Scheme.Slp1, dst)


def homorganic_anusvara(word: str) -> str:
    """Rewrite anusvara before a stop as the nasal of that stop's class.

    Printed texts write ``saMjaya``; dictionaries and vidyut's kosha have
    ``saYjaya``. Anusvara before semivowels, sibilants and ``h`` is left alone,
    and so is a word-final one (the segmenter decides what that stands for).
    """
    out = []
    for i, ch in enumerate(word):
        if ch == "M" and i + 1 < len(word) and word[i + 1] in _STOPS:
            out.append(_STOPS[word[i + 1]])
        else:
            out.append(ch)
    return "".join(out)


def normalize(slp1: str) -> list[list[str]]:
    """Split SLP1 text into sentences of whitespace-separated chunks.

    Dandas, digits and other punctuation end a sentence. An avagraha written
    apart from its word (``so 'ham``) stays attached to the following chunk.
    Each chunk has its internal anusvara made homorganic.

    Returns a list of sentences; each sentence is a list of chunks. A chunk may
    still contain several words fused by sandhi.
    """
    sentences: list[list[str]] = []
    for part in re.split(r"[|.\u0964\u0965;!?0-9]+", slp1):
        chunks = [homorganic_anusvara(c) for c in _NON_SLP1.split(part) if c and c != "'"]
        if chunks:
            sentences.append(chunks)
    return sentences
