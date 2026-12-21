#!/usr/bin/env python3
"""Build ``sktwords/resources/dcs_dictionary.tsv.gz`` from the DCS dictionary.

Input: ``dcs/data/conllu/lookup/dictionary.csv`` of a checkout of
https://github.com/OliverHellwig/sanskrit (Oliver Hellwig, Digital Corpus of
Sanskrit, CC BY 4.0). It is tab-separated: id, word (IAST), grammar, preverbs,
meanings (English, ``;``-separated). When the corpus files
(``dcs/data/conllu/files``) are present as well, every entry also gets the
number of times the classical texts use it (the ``LemmaId`` of each token),
which is what orders homonyms.

    python tools/build_dcs_dictionary.py [--dcs DIR] [--no-corpus] [--out FILE]

Output columns (tab-separated, one entry per line, sorted by key, the most
frequent homonym first):

    key       SLP1 lemma in the spelling `sktwords.lexicon.fold_key` gives
    headword  SLP1 lemma as DCS spells it; empty when equal to the key
    grammar   DCS tag: m, f, n, adj, ind, pron, num, "1. P.", "1.Ā.,1.P.", "Denom. P." ...
    verb      for a verb with preverbs: the preverbs and then the bare root,
              space-separated ("sam ava i"); empty otherwise
    count     occurrences in the classical part of the corpus
    flags     x = no meaning given, g = only grammarians' metalanguage,
              d = no English meaning (German or French only)
    meanings  senses separated by "; "

What is repaired on the way (see `iast_to_slp1`, `clean_meanings`):

* DCS writes vocalic ḷ, ḹ, ṝ and a few other letters with stray code points
  of the block U+FF80..U+FFFF (a byte of an 8-bit font encoding with its sign
  extended); the same damage turns German umlauts in the meanings into
  U+FFE4 and so on.
* Trailing commas, ``*`` and upper-case ``N`` (for ṇ) in headwords.
* Meanings mix English with German and some French; where an entry has
  English senses the others are dropped. Detection is by umlauts, function
  words and, for verbs, by a sense not starting with "to"; single German
  nouns in a nominal entry are not caught.
* Strong stems (``bhagavant``) are keyed as the kosha has them (``Bagavat``).
"""

from __future__ import annotations

import argparse
import gzip
import io
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sktwords.lexicon import fold_key, is_meta_sense, tag_pos  # noqa: E402

LOOKUP_TAIL = Path("dcs") / "data" / "conllu"

# --------------------------------------------------------------------------- #
# Headwords
# --------------------------------------------------------------------------- #

_IAST = {
    "a": "a", "ā": "A", "i": "i", "ī": "I", "u": "u", "ū": "U", "ṛ": "f", "ṝ": "F",
    "ḷ": "x", "ḹ": "X", "e": "e", "ai": "E", "o": "o", "au": "O", "ṃ": "M", "ṁ": "M",
    "ḥ": "H", "k": "k", "kh": "K", "g": "g", "gh": "G", "ṅ": "N", "c": "c", "ch": "C",
    "j": "j", "jh": "J", "ñ": "Y", "ṭ": "w", "ṭh": "W", "ḍ": "q", "ḍh": "Q", "ṇ": "R",
    "t": "t", "th": "T", "d": "d", "dh": "D", "n": "n", "p": "p", "ph": "P", "b": "b",
    "bh": "B", "m": "m", "y": "y", "r": "r", "l": "l", "v": "v", "ś": "S", "ṣ": "z",
    "s": "s", "h": "h", "'": "'",
    # Stray code points: vocalic ḷ, ḹ, ṝ; ū (seen in the preverbs column only).
    "\uffb1": "x", "\uffb2": "X", "\uffde": "F", "\ufff8": "U",
    # N stands for ṇ in three headwords (maNinanda).
    "N": "R",
}
_IAST_RE = re.compile("|".join(sorted(map(re.escape, _IAST), key=len, reverse=True)))
_SLP1_VOWELS = frozenset("aAiIuUfFxXeEoO")


def iast_to_slp1(word: str) -> str | None:
    """SLP1 for a DCS headword, or None when it holds anything but Sanskrit letters.

    U+FFDF is Vedic ḷ (``L``, with a following h ``Lh``) between vowels and
    vocalic ḷ elsewhere (``kSurakxpta``).
    """
    word = word.strip().rstrip(",").replace("*", "")
    if not word:
        return None
    out, pos = [], 0
    while pos < len(word):
        if word[pos] == "\uffdf":
            after = word[pos + 1:pos + 2]
            vedic = bool(out) and out[-1] in _SLP1_VOWELS and after and after in "aāiīuūeoh"
            out.append("L" if vedic else "x")
            pos += 1
            continue
        m = _IAST_RE.match(word, pos)
        if not m:
            return None
        out.append(_IAST[m.group()])
        pos = m.end()
    return "".join(out)


def kosha_key(slp1: str, pos: str) -> str:
    """Lookup key of a DCS headword."""
    key = fold_key(slp1)
    # DCS lists the strong stem of some -at / -vat / -mat words.
    if pos == "nominal" and key.endswith("ant") and len(key) > 4:
        key = key[:-3] + "at"
    return key


# --------------------------------------------------------------------------- #
# Grammar tags
# --------------------------------------------------------------------------- #

_TAG_FIX = {"djma": "adj", "djan": "adj", "nr": "num"}


def clean_tag(tag: str) -> str:
    tag = tag.strip()
    return _TAG_FIX.get(tag, tag)


# --------------------------------------------------------------------------- #
# Meanings
# --------------------------------------------------------------------------- #

# Bytes of an 8-bit encoding that lost their meaning on the way into the dump.
_MOJIBAKE = {
    0xFF83: "ā", 0xFF88: "e", 0xFF8B: "i", 0xFF8C: "ī", 0xFF90: "Ṛ", 0xFF93: "o",
    0xFFA1: "i", 0xFFA2: "o", 0xFFA3: "u", 0xFFB0: "°", 0xFFB1: "ḷ", 0xFFB2: "ḹ",
    0xFFD2: "Ū", 0xFFD7: "Ū", 0xFFDE: "ṝ",
}
_MOJIBAKE.update({cp: chr(cp & 0xFF) for cp in range(0xFFC0, 0x10000) if cp not in _MOJIBAKE})
_JUNK = re.compile(r"[\uff80-\uffff\x00-\x1f]")
_NOT_ENGLISH = re.compile(
    r"[äöüßÄÖÜéèàùçáíúêôîâ]"
    r"|\b(?:der|das|dem|den|des|ein|eine|einer|einem|einen|eines|und|oder|mit|von|vom|zur|zum"
    r"|auf|aus|bei|nicht|sich|ist|wird|werden|als|wie|auch|nach|durch|ohne|etwas|jemand"
    r"|jemandem|jemanden|im|zu|um|Name|Bezeichnung|Eigenname|vgl)\b"
)
_PARENS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_SPACE = re.compile(r"\s+")


def split_senses(text: str) -> list[str]:
    """Senses of a DCS meaning string; a ``;`` inside brackets does not split."""
    out, depth, cur = [], 0, []
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]" and depth:
            depth -= 1
        if ch == ";" and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return [s for s in (_SPACE.sub(" ", s).strip() for s in out) if s]


def _foreign(sense: str, verb: bool) -> bool:
    bare = _PARENS.sub(" ", sense)
    if _NOT_ENGLISH.search(bare):
        return True
    # English senses of a verb are infinitives.
    return verb and not sense.startswith(("to ", "(", "[", "=", "?"))


def clean_meanings(text: str, verb: bool) -> tuple[str, str]:
    """Cleaned meaning string and flags for one entry."""
    text = text.translate(_MOJIBAKE)
    senses, seen = [], set()
    for sense in split_senses(text):
        if _JUNK.search(sense) or sense in seen:
            continue
        seen.add(sense)
        senses.append(sense)
    if not senses:
        return "", "x"
    english = [s for s in senses if not _foreign(s, verb)]
    flags = ""
    if english:
        senses = english
    else:
        flags += "d"
    if all(is_meta_sense(s) for s in senses):
        flags += "g"
    return "; ".join(senses), flags


# --------------------------------------------------------------------------- #
# Verbs with preverbs
# --------------------------------------------------------------------------- #

_A_FINAL = ("apa", "ava", "upa", "pra")
_I_FINAL = ("ati", "aDi", "api", "aBi", "ni", "pari", "prati", "vi")
_U_FINAL = ("anu", "su")


def _shapes() -> dict[str, list[tuple[str, tuple[str, ...]]]]:
    """Surface shapes of each preverb: (what it looks like, what to put back in front of the rest).

    ``upa`` before ``A`` or ``ava`` shows as ``upA`` (the rest then starts
    with ``A`` or ``a``), before ``ud`` as ``upo``, before a root in ``i`` as
    ``upe``; ``aBi`` before a vowel as ``aBy``, fused with ``i`` as ``aBI``.
    """
    shapes: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
    for p in _A_FINAL + ("A", "parA"):
        stem = p[:-1]
        shapes[p] = [(p, ("",)), (stem + "e", ("i", "I")), (stem + "o", ("u", "U")),
                     (stem + "E", ("e", "E")), (stem + "O", ("o", "O")),
                     (stem + "Ar", ("f",)), (stem + "ar", ("f",))]
        if p in _A_FINAL:
            shapes[p].append((stem + "A", ("A", "a")))
        else:
            shapes[p].append((p, ("a", "A")))
    for p in _I_FINAL:
        stem = p[:-1]
        shapes[p] = [(p, ("",)), (stem + "y", ("",)), (stem + "I", ("i", "I", ""))]
    for p in _U_FINAL:
        stem = p[:-1]
        shapes[p] = [(p, ("",)), (stem + "v", ("",)), (stem + "U", ("u", "U", ""))]
    shapes["ni"] += [("Ri", ("",)), ("Ry", ("",))]
    shapes["api"] += [("pi", ("",))]
    shapes["ud"] = [(s, ("",)) for s in ("ud", "ut", "uc", "uj", "ul", "un", "uw", "uq")]
    shapes["sam"] = [(s, ("",)) for s in ("sam", "saM", "saN", "saY", "saR", "san")]
    for p in ("nis", "dus"):
        stem = p[:2]
        # before r the prefix loses its own r and lengthens: nis + ruc -> nIruc
        shapes[p] = [(stem + c, ("",)) for c in "srHzS"] + [(stem[0] + stem[1].upper(), ("",))]
    return shapes


_SHAPES = _shapes()
_VOWEL_NEXT = frozenset(s for p in _I_FINAL + _U_FINAL for s in (p[:-1] + "y", p[:-1] + "v"))
# Words that stand before a root like a preverb, with their citation form.
_PSEUDO = {"antaH": "antar", "antar": "antar", "anta": "antar", "AviH": "Avis", "Avi": "Avis",
           "prAdur": "prAdus", "tiras": "tiras", "puras": "puras"}
_NEUTRAL = str.maketrans("zRwW", "sntT")
# After ud a root in h looks like one in D; these are read as the h root.
_UD_H = {"Df": "hf", "Dan": "han"}


def _walk(s: str, acc: tuple[str, ...], fused: bool = False):
    """Every way of reading preverbs off the front of ``s``: (preverbs, rest, fused).

    ``fused`` says the last preverb had merged with the first sound of ``rest``.
    """
    yield acc, s, fused
    if len(acc) >= 5:
        return
    for name, shapes in _SHAPES.items():
        for shape, restores in shapes:
            if not s.startswith(shape):
                continue
            tail = s[len(shape):]
            for restore in restores:
                rest = restore + tail
                if shape in _VOWEL_NEXT and not (rest and rest[0] in _SLP1_VOWELS):
                    continue
                yield from _walk(rest, acc + (name,), bool(restore))


def parse_preverbs(fused: str) -> list[tuple[str, ...]]:
    """The preverb sequences a fused string such as ``samupA`` can stand for."""
    out = []
    for acc, rest, _ in _walk(fused, ()):
        if acc and not rest and acc not in out:
            out.append(acc)
    return out


def _root_candidates(rest: str, last: str) -> list[str]:
    """Bare roots that ``rest`` can be after the preverb ``last``."""
    out = [rest]
    if rest.startswith("cC"):
        out.append(rest[1:])                      # A + Cid -> AcCid
    if last == "ud":
        if rest[:1] in ("t", "T"):
            out.append("s" + rest)                # ud + sTA -> utTA
        if rest[:1] in ("r", "v"):
            out.append("t" + rest)                # ud + tras -> uttras, filed as utras
        if rest[:1] == "C":
            out.append("S" + rest[1:])            # ud + Sri -> ucCri
        if rest[:1] == "J":
            out.append("h" + rest[1:])            # ud + hA -> ujJA
        if rest in _UD_H:
            out.insert(0, _UD_H[rest])            # ud + hf -> udDf
    # Roots other sources cite in e / E / o / F are listed by DCS in A / f.
    for cand in list(out):
        if cand[-1:] in ("e", "E", "o"):
            out.append(cand[:-1] + "A")
        elif cand[-1:] == "F":
            out.append(cand[:-1] + "f")
    return [fold_key(c) for c in out]


def split_verb(headword: str, preverbs: str, roots: dict[str, str]) -> tuple[tuple[str, ...], str] | None:
    """Preverbs and bare root of a DCS verb, from its headword and preverbs column.

    ``roots`` maps the retroflexion-neutral spelling of every bare root DCS
    lists to that root. Returns None when the headword cannot be taken apart.
    """
    pseudo = _PSEUDO.get(preverbs)
    # Spell the preverbs like the headword, leaving their last sound alone.
    preverbs = fold_key(preverbs + "a")[:-1]
    if pseudo is None and not parse_preverbs(preverbs):
        # saMs + kf, upas + kf, pariz + kf: the s belongs to neither part.
        inner = parse_preverbs(preverbs[:-1]) if preverbs[-1:] in ("s", "z") else []
        if inner and headword[len(preverbs):len(preverbs) + 1] == "k":
            rest = headword[len(preverbs):]
            return inner[0], roots.get(rest.translate(_NEUTRAL), rest)
        pseudo = preverbs[:-1] + "s" if preverbs.endswith("H") else preverbs
    if pseudo is not None:
        n = len(preverbs)
        if headword[:n - 1] == preverbs[:n - 1] and len(headword) > n:
            rest = headword[n:]
        elif preverbs.endswith("as") and headword.startswith(preverbs[:-2] + "o"):
            rest = headword[n - 1:]               # tiras + DA -> tiroDA
        else:
            return None
        return (pseudo,), roots.get(rest.translate(_NEUTRAL), rest)
    wanted = parse_preverbs(preverbs)
    fallback = None
    for acc, rest, fused in _walk(headword, ()):
        if not rest or acc not in wanted:
            continue
        for cand in _root_candidates(rest, acc[-1]):
            root = roots.get(cand.translate(_NEUTRAL))
            if root is not None:
                return acc, root
        # An unlisted root: prefer the reading that restores nothing.
        rank = (not fused, len(rest))
        if fallback is None or rank > fallback[0]:
            fallback = (rank, acc, fold_key(rest))
    return fallback[1:] if fallback else None


# --------------------------------------------------------------------------- #
# Corpus counts
# --------------------------------------------------------------------------- #

_LEMMA_ID = re.compile(rb"\tLemmaId=(\d+)")


def vedic_texts() -> frozenset[str]:
    """Names of the texts left out of every count (shared with the frequency tables)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_dcs_resources import VEDIC_TEXTS
    return VEDIC_TEXTS


def count_lemma_ids(files: Path) -> Counter:
    """How often each dictionary id occurs in the classical texts under ``files``."""
    skip = vedic_texts()
    counts: Counter = Counter()
    texts = sorted(p for p in files.iterdir() if p.is_dir())
    for n, text in enumerate(texts, 1):
        if text.name in skip:
            continue
        for chapter in text.glob("*.conllu"):
            counts.update(_LEMMA_ID.findall(chapter.read_bytes()))
        if n % 20 == 0 or n == len(texts):
            sys.stderr.write(f"\rcounting corpus: {n}/{len(texts)} texts")
            sys.stderr.flush()
    sys.stderr.write("\n")
    return Counter({int(k): v for k, v in counts.items()})


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #

def read_dictionary(path: Path) -> list[list[str]]:
    """Well-formed rows of dictionary.csv (five columns, non-empty word)."""
    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        f.readline()
        for line in f:
            row = line.rstrip("\r\n").split("\t")
            if len(row) == 5 and row[0].isdigit() and row[1].strip():
                rows.append(row)
    return rows


def build(rows: list[list[str]], counts: Counter) -> tuple[list[str], Counter]:
    stats: Counter = Counter()
    stats["rows"] = len(rows)
    entries = []
    for ident, word, tag, preverbs, meanings in rows:
        slp1 = iast_to_slp1(word)
        if slp1 is None:
            stats["dropped: headword is not Sanskrit letters"] += 1
            continue
        tag = clean_tag(tag)
        pos = tag_pos(tag)
        pre = iast_to_slp1(preverbs) if preverbs.strip() else ""
        entries.append((int(ident), slp1, tag, pos, pre, meanings))
    # Bare roots first: prefixed verbs are taken apart against them.
    roots: dict[str, str] = {}
    for _, slp1, _, pos, pre, _ in entries:
        if pos == "verb" and pre == "":
            roots.setdefault(fold_key(slp1).translate(_NEUTRAL), fold_key(slp1))
    lines = []
    for ident, slp1, tag, pos, pre, meanings in entries:
        key = kosha_key(slp1, pos)
        verb = ""
        if pos == "verb" and pre:
            parts = split_verb(fold_key(slp1), pre, roots)
            if parts is None:
                stats["prefixed verbs not taken apart"] += 1
            else:
                verb = " ".join(parts[0] + (parts[1],))
                known = parts[1].translate(_NEUTRAL) in roots
                stats["prefixed verbs on a listed root" if known
                      else "prefixed verbs on an unlisted root"] += 1
        text, flags = clean_meanings(meanings, pos == "verb")
        for flag in flags:
            stats[f"flag {flag}"] += 1
        count = counts.get(ident, 0)
        if count:
            stats["entries used in the classical corpus"] += 1
        lines.append((key, -count, ident,
                      "\t".join((key, "" if slp1 == key else slp1, tag, verb, str(count), flags, text))))
    lines.sort(key=lambda t: t[:3])
    stats["entries"] = len(lines)
    stats["keys"] = len({t[0] for t in lines})
    return [t[3] for t in lines], stats


def find_conllu(arg: str | None) -> Path:
    """The ``dcs/data/conllu`` directory: ``--dcs``, else under the data directory."""
    from sktwords import paths
    if arg:
        candidates = [Path(arg)]
    else:
        base = paths.data_dir()
        candidates = [base / "dcs" / LOOKUP_TAIL, base / "dcs-probe" / "repo" / LOOKUP_TAIL]
    for c in candidates:
        if (c / "lookup" / "dictionary.csv").is_file():
            return c
    raise SystemExit("dictionary.csv not found under: " + ", ".join(map(str, candidates)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dcs", help="path to dcs/data/conllu of a DCS checkout")
    ap.add_argument("--out", default=str(ROOT / "sktwords" / "resources" / "dcs_dictionary.tsv.gz"))
    ap.add_argument("--no-corpus", action="store_true",
                    help="do not count corpus occurrences (every count is 0)")
    args = ap.parse_args(argv)

    conllu = find_conllu(args.dcs)
    rows = read_dictionary(conllu / "lookup" / "dictionary.csv")
    files = conllu / "files"
    if args.no_corpus:
        counts: Counter = Counter()
    elif files.is_dir():
        counts = count_lemma_ids(files)
    else:
        raise SystemExit(f"{files} is missing; check it out or pass --no-corpus")
    lines, stats = build(rows, counts)

    header = ("# source=DCS dictionary.csv (Oliver Hellwig, Digital Corpus of Sanskrit, CC BY 4.0)"
              f" entries={len(lines)} corpus_tokens={sum(counts.values())}")
    columns = "key\theadword\tgrammar\tverb\tcount\tflags\tmeanings"
    buf = io.BytesIO()
    # mtime=0 and no file name in the header keep the output byte-identical across runs.
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, compresslevel=9, mtime=0) as z:
        z.write(("\n".join([header, columns] + lines) + "\n").encode("utf-8"))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(buf.getvalue())
    for name, n in sorted(stats.items()):
        print(f"{n:8d}  {name}")
    print(f"{len(buf.getvalue()) / 1e6:8.2f}  MB written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
