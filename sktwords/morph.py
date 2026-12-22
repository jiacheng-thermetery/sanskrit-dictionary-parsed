"""Morphological analysis of one un-sandhied word.

`Morph.analyze` looks a pada up in vidyut's kosha and turns every entry into an
`Analysis`, with duplicates collapsed, artefacts of the kosha's mechanical
generation removed, and the readings ranked by a structural prior.

The prior (`Analysis.score`) is a rough log-probability built only from the
shape of the reading; corpus frequencies are added elsewhere. It is the sum of

====================================  ======================================
closed-class word (pronoun, numeral,   0
common particle)
other indeclinable                     -1.2
underived nominal stem                 -1.0
finite verb                            -1.0 (-0.5 for an everyday root)
verbal derivative (kṛdanta)            -1.0 + `labels.KRT_INFO[...].prior`
                                       (-0.2 for a past participle down to
                                       -5.5 for a zero-suffix root noun)
absolutive, infinitive                 -0.5 + `labels.KRT_INFO[...].prior`
====================================  ======================================

and of these adjustments:

* case: nom 0, acc -0.1, gen -0.4, ins -0.6, loc -0.6, dat -1.0, abl -1.0, voc -1.5
* number: sg 0, pl -0.5, du -1.5 (not applied to numerals)
* tense: present 0, imperfect -0.4, perfect -0.5, optative -0.5, imperative -0.4,
  future -0.6, aorist -1.2, periphrastic future -2.5, conditional -3.0,
  benedictive -3.5, subjunctive -6.0; future participles -1.5
* person: 3rd 0, 1st -1.1, 2nd -1.0; passive -0.3 in the present system, -1.0 in a
  finite form of another tense
* derived stems: causative -0.7, desiderative -2.5, intensive -3.5
* a root that is not the usual one of its homonyms: up to -2.0
* a one- or two-letter noun stem: -4.0 / -2.5
* a gender the stem is not recorded with: -1.5 (m. / n.) or -2.5 (f.); only -0.5 for the
  neuter of an a-stem recorded as masculine, which the kosha has for many neuters and adjectives
* each prefix beyond the first: -0.3
* a derivative whose stem is also listed as an underived noun: -0.8
* the enclitic pronouns me, te, nas, vas ...: -0.2
* an everyday neuter in -as, -is, -us (manas, cakzus): +0.2, and -1.0 for a rare stem
  built on one (manasA)
* a root noun that does not stand on its own (kft, Srut beside kfta, Sruta): -1.0
* an indeclinable that is also a case form of a listed noun (kAle, nAmnA): -1.0
* a basic stem the corpus (`sktwords.freq`) uses fewer than 3 times as a lemma
  (kurI, cakru, mahatA): -1.0
* an aorist without its augment, read as an injunctive after mā: -1.0
* a secondary derivative built here because the kosha lacks it (guhyatama): -0.5, and -3.0
  more when its base is a compound the kosha does not list (devaputra-tva)
* a denominative: -2.0 (as a derived stem)
* a word of a stem from the corpus supplement (vipra, nija, below): -0.3
* a finite verb in the voice its root does not take, as the epics use it (yudhyet): -1.5
* a noun that is also a kṛdanta of the same form (yuddha beside the participle of yudh):
  the commoner use, by the corpus, keeps the better score and the other is put up to 2.5
  below it (`Morph.lexicalised`)

Readings the kosha does not have are built for: gati words and cvi stems before
a verb (alaMkaroti, AvirBUta, svIkftya, prAdurAsIt), one or two preverbs before
a verb form the kosha has (samparivArya), the middle a prefix brings
(sampfcCeTAs, A. 1.3.29), denominatives (putrIyati), secondary derivatives (-tva,
-tA, -tara, -tama, -vat, -mat, -maya, -in, -tas, -Sas, in every case and number;
the base may be a- / an- + a stem, two stems, or an indeclinable in -A:
aprAptitvAt, miTyAtva), feminines of comparatives and of -maya (garIyasI,
tejomayI), and the augmentless aorist after mā (mA BUs). Each is confirmed by
deriving the word with vidyut, except the adverbs in -tas / -Sas, a gati word
before the augment (vidyut puts the augment first), and the epic use of one
voice for the other in the present system and the optative (yuDyet, paSyasva),
which is labelled `EPIC_VOICE`. Forms a defective root borrows (brU: uvAca, Uce)
are read under the root that lends them.

Stems the corpus uses that the kosha lacks (vipra, nija, Cattra, kvApi) come
from a supplement built with the stem inventory (`build_stem_cache`) from the
DCS lemma counts and dictionary. A word that has no reading is also tried in
the other spellings of `spelling_variants` (patram for pattram, saNgrAma for
saMgrAma). Nominal readings of a string the corpus has overwhelmingly as a verb
form, a particle or a pronoun form (dadAti, iti, aha for aham) are artefacts of
the kosha and are not returned (`Morph._artefact`); with ``full`` they come last.

Scores therefore run from 0 down to about -9. Readings more than 5 below the
best one of a word are not returned. Readings that would read the same to the
learner (same lemma, root, class, prefixes and features) are given once.
"""

from __future__ import annotations

import gzip
import json
import math
import os
import re
import sys
import shutil
import time
from collections import OrderedDict
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable, NamedTuple, Optional
from weakref import WeakSet

from vidyut.kosha import Builder, DhatuEntry, Kosha, PadaEntry, PratipadikaEntry
from vidyut.prakriya import (
    Antargana,
    Dhatu,
    DhatuPada,
    Gana,
    Krt,
    Pada,
    Pratipadika,
    Prayoga,
    Purusha,
    Sanadi,
    Taddhita,
    Vacana,
    Vyakarana,
)
from vidyut.prakriya import Lakara as VLakara
from vidyut.prakriya import Linga as VLinga
from vidyut.prakriya import Vibhakti as VVibhakti

from . import paths
from .freq import DiskTable, file_signature
from .labels import (
    GANA,
    GATI_WORDS,
    TADDHITA_INFO,
    KRT_ALIAS,
    KRT_INFO,
    LAKARA,
    LINGA,
    PRAYOGA,
    PREFIX_CANON,
    PREFIX_GLOSS,
    PURUSHA,
    SANADI_INFO,
    VACANA,
    VIBHAKTI,
    iast,
    krt_label,
    nominal_label_en,
    nominal_label_sa,
    secondary_label_sa,
    verb_label_en,
    verb_label_sa,
)
from .types import Analysis

_Tinanta = PadaEntry.Tinanta
_Basic = PratipadikaEntry.Basic

STEM_CACHE_VERSION = 7

# --- phonology -------------------------------------------------------------------------

VOWELS = frozenset("aAiIuUfFxXeEoO")
_VOICELESS = frozenset("kKcCwWtTpPSzs")
_HOMORGANIC = {
    **dict.fromkeys("kKgG", "N"), **dict.fromkeys("cCjJ", "Y"), **dict.fromkeys("wWqQ", "R"),
    **dict.fromkeys("tTdD", "n"), **dict.fromkeys("pPbB", "m"), **dict.fromkeys("Szsh", "M"),
    "N": "N", "Y": "Y", "R": "R", "n": "n", "m": "m",
}
_DEVOICE = {"g": "k", "q": "w", "d": "t", "b": "p"}
_VOICE = {v: k for k, v in _DEVOICE.items()}
# Sounds that may stand between r / f / z and an n that they retroflex (A. 8.4.2).
_NATVA_TRANSPARENT = VOWELS | frozenset("yvhkKgGNpPbBmM")
_IT_VOWEL = re.compile(r"[aAiIuUfFxXeEoO]~")


def bare_root(aupadeshika: str, adanta: bool = False) -> str:
    """Strip the Pāṇinian markers from a root as the dhātupāṭha teaches it.

    Only used where vidyut's own clean text is a derived stem (class 10 roots
    and a few roots with a built-in suffix such as ``gup`` / ``gopAya``).
    """
    s = aupadeshika.replace("\\", "").replace("^", "")
    for marker in ("Yi", "wu", "qu"):
        if s.startswith(marker) and len(s) > 3:
            s = s[2:]
            break
    irit = s.endswith("i~r")
    if irit:
        s = s[:-3]
    idit = not irit and re.search(r"i~[a-zA-Z]?$", s) is not None
    ends_in_consonant = bool(s) and s[-1] not in VOWELS and s[-1] != "~"
    s = _IT_VOWEL.sub("", s)
    if ends_in_consonant and not irit and len(s) > 1 and any(c in VOWELS for c in s[:-1]):
        s = s[:-1]
    elif adanta and len(s) > 2 and s.endswith("a") and not aupadeshika.endswith("~"):
        s = s[:-1]
    if s.startswith("z") and s[1:2] != "v":
        s = "s" + {"w": "t", "W": "T", "R": "n"}.get(s[1:2], s[1:2]) + s[2:]
    elif s.startswith("R"):
        s = "n" + s[1:]
    if idit:
        last = max((i for i, c in enumerate(s) if c in VOWELS), default=-1)
        after = s[last + 1:last + 2]
        if last >= 0 and after and after not in "NYRnmM":
            s = s[:last + 1] + _HOMORGANIC.get(after, "n") + s[last + 1:]
    s = re.sub(r"n(?=[kKgGcCjJwWqQpPbBSzsh])", lambda m: _HOMORGANIC[s[m.end()]], s)
    s = re.sub(r"(?<=[aiufx])C", "cC", s)
    s = re.sub(r"([iu])(?=[rv][^aAiIuUfFxXeEoOy]$)", lambda m: m.group(1).upper(), s)
    return s


# Roots whose initial s is retroflexed after a prefix ending in i or u
# (A. 8.3.65 ff.), with the prefixes that do it where the rule names them.
_SATVA_ANY = frozenset({"su", "sU", "so", "stu", "stuB", "sTA", "siD", "sic", "saYj", "svaYj",
                        "sad", "stamB"})
_SATVA_AFTER = {
    "sev": ("pari", "ni", "vi"), "siv": ("pari", "ni", "vi"), "sah": ("pari", "ni", "vi"),
    "syand": ("anu", "vi", "pari", "aBi", "ni"), "skamB": ("vi",), "svan": ("vi",),
}
# After pra, pari, ..., the prefix ni becomes Ri only before these roots (A. 8.4.17).
_NI_NATVA_ROOTS = frozenset({"gad", "nad", "pat", "pad", "dA", "DA", "de", "do", "De", "mA", "so",
                             "han", "yA", "vA", "drA", "psA", "vap", "vah", "Sam", "ci", "dih"})
_R_PREFIXES = frozenset({"pra", "pari", "parA", "nis", "dus"})
# Roots that may take an s between certain prefixes and themselves (saṃskṛ, pariṣkṛ, upaskṛ).
_SUT = {"kf": ("sam", "pari", "upa"), "kF": ("apa", "prati", "upa")}


def canonical_prefixes(prefixes: Iterable[str]) -> tuple[str, ...]:
    """vidyut's prefix spellings (``AN``, ``nir``, ``nir anu``) as citation forms."""
    out = []
    for p in prefixes:
        out.extend(PREFIX_CANON.get(x, x) for x in p.split())
    return tuple(out)


_UPASARGAS = frozenset(PREFIX_GLOSS) | frozenset(PREFIX_CANON)
# The roots each gati word goes with (A. 1.4.61 ff.); antar goes with any.
_GATI_ROOTS = {
    "alam": ("kf",), "namas": ("kf",), "Avis": ("kf", "BU", "as"), "prAdus": ("kf", "BU", "as"),
    "tiras": ("kf", "DA", "BU"), "sat": ("kf",), "sAkzAt": ("kf", "BU"),
    "astam": ("gam", "i", "yA"), "puras": ("kf", "DA"), "Srat": ("DA",),
}
_VOICED = frozenset("gGjJqQdDbBnmNYRyrlvh") | VOWELS


def _join_gati(gati: str, rest: str) -> str:
    """A gati word (alam, namas, Avis, a stem in -I / -U) joined to the verb after it.

    alaMkf, namaskf (A. 8.3.40), Avizkf, prAduzkf (8.3.41), AvirBU, tiroDA,
    antarDA, antaHkf, satkf, sAkzAdBU, astaMgam, svIkf.
    """
    c = rest[0]
    if gati[-1] == "m":
        return gati[:-1] + ("m" if c in VOWELS else "M") + rest
    if gati[-1] == "s":
        body = gati[:-1]
        if c in "kKpP":
            if gati in ("namas", "puras", "tiras"):
                return gati + rest
            return body + ("z" if body[-1] in "iu" else "H") + rest
        if c in _VOICED:
            if body[-1] == "a":
                return (body if c in VOWELS else body[:-1] + "o") + rest
            return body + "r" + rest
        return body + {"c": "S", "C": "S", "t": "s", "T": "s"}.get(c, "H") + rest
    if gati == "antar":
        if c in "kKpP":
            return "antaH" + rest
        return "anta" + {"c": "S", "C": "S", "t": "s", "T": "s"}.get(c, "r") + rest
    if gati[-1] == "t" and c in _VOICED:
        return gati[:-1] + ("n" if c in "nmNYR" else "d") + rest
    return gati + rest


def _join_one(prefix: str, rest: str, from_a: bool) -> tuple[str, bool]:
    """Join one prefix to what follows; ``from_a`` says ``rest`` begins with A + i/u."""
    c = rest[0]
    if prefix not in _UPASARGAS:
        return _join_gati(prefix, rest), False
    if prefix in ("nis", "dus"):
        base = prefix[:2]
        if c not in _VOICELESS:
            if c == "r":
                return base[0] + base[1].upper() + rest, False
            return base + "r" + rest, False
        if c in "kKpP":
            return base + ("H" if rest[1:2] in ("S", "z", "s") else "z") + rest, False
        if c in "wW":
            return base + "z" + rest, False
        if c in "cC":
            return base + "S" + rest, False
        if c in "tT":
            return base + "s" + rest, False
        return base + "H" + rest, False
    if prefix == "sam":
        return ("sam" if c in VOWELS else "saM") + rest, False
    if prefix == "ud":
        if c in VOWELS or c in "gGdDbByrv":
            return "ud" + rest, False
        if c == "h":
            return "udD" + rest[1:], False
        if c == "S":
            return "ucC" + rest[1:], False
        if c == "s" and rest[1:2] in ("t", "T"):
            return "ut" + rest[1:], False
        assimilated = {"c": "c", "C": "c", "j": "j", "J": "j", "w": "w", "W": "w", "q": "q",
                       "Q": "q", "l": "l", "n": "n", "m": "n"}.get(c, "t")
        return "u" + assimilated + rest, False
    if c not in VOWELS:
        return prefix + ("c" if c == "C" else "") + rest, False
    head, last = prefix[:-1], prefix[-1]
    if last in "aA":
        if c in "aA":
            return head + "A" + rest[1:], False
        if c in "iI":
            return head + "e" + rest[1:], prefix == "A"
        if c in "uU":
            return head + "o" + rest[1:], prefix == "A"
        if c in "fF":
            return head + "Ar" + rest[1:], False
        # a root's own e / o, and one made by A, swallow the prefix vowel
        return head + rest, from_a and c in "eo"
    if last in "iI":
        if c in "iI":
            return head + "I" + rest[1:], False
        return head + "y" + rest, False
    if c in "uU":
        return head + "U" + rest[1:], False
    return head + "v" + rest, False


def join_prefixes(prefixes: Iterable[str], root: str, aupadeshika: str = "",
                  sut: bool = False) -> str:
    """Prefixes joined to a root as dictionaries list the verb.

    ``sam+ava+i`` gives ``samave``, ``anu+i`` ``anvi``, ``ud+sTA`` ``utTA``,
    ``ni+sad`` ``nizad``, ``pra+nam`` ``praRam``, ``sam+gam`` ``saMgam``.
    With ``sut`` the s of ``saMskf`` / ``parizkf`` / ``upaskf`` is inserted.
    """
    prefixes = canonical_prefixes(prefixes)
    if not prefixes:
        return root
    inner = prefixes[-1]
    cur = root
    marker_free = aupadeshika.replace("\\", "")
    for marker in ("Yi", "wu", "qu"):
        if marker_free.startswith(marker):
            marker_free = marker_free[2:]
            break
    if sut and inner in _SUT.get(root, ()):
        cur = ("z" if inner == "pari" else "s") + cur
    elif cur.startswith("s") and inner[-1] in "iu" and (
            (root in _SATVA_ANY and not (root == "sad" and inner == "prati"))
            or inner in _SATVA_AFTER.get(root, ())):
        cur = "z" + {"t": "w", "T": "W", "n": "R"}.get(cur[1:2], cur[1:2]) + cur[2:]
    elif root == "stamB" and inner == "ava":
        cur = "zw" + cur[2:]
    elif marker_free.startswith("R") and cur.startswith("n"):
        # n of a root taught with R is retroflexed by an r in the prefixes
        before = "".join(prefixes)
        for ch in reversed(before.replace("nis", "nir").replace("dus", "dur")):
            if ch == "r":
                cur = "R" + cur[1:]
                break
            if ch not in _NATVA_TRANSPARENT:
                break
    if root == "an" and inner == "pra":
        prefixes, cur = prefixes[:-1], "prAR"
    from_a = False
    for i in range(len(prefixes) - 1, -1, -1):
        p = prefixes[i]
        if p == "ni" and i > 0 and prefixes[i - 1] in _R_PREFIXES and root in _NI_NATVA_ROOTS:
            p = "Ri"
        if root == "eD" and cur == root and p[-1] in "aA" and p in _UPASARGAS:
            # vṛddhi, not pararūpa, before edh (A. 6.1.89): prEDate, upEDate
            cur = p[:-1] + "E" + cur[1:]
            continue
        cur, from_a = _join_one(p, cur, from_a)
    if root == "ay" and "r" in cur[:-2]:
        # the r of a prefix becomes l before ay (palAyate)
        i = cur[:-2].rindex("r")
        cur = cur[:i] + "l" + cur[i + 1:]
    return cur


def natva(before: str, suffix: str) -> str:
    """Retroflex the first n of ``suffix`` when ``before`` conditions it (A. 8.4.2)."""
    i = suffix.find("n")
    if i < 0:
        return suffix
    for ch in reversed(before + suffix[:i]):
        if ch in "rfFz":
            return suffix[:i] + "R" + suffix[i + 1:]
        if ch not in _NATVA_TRANSPARENT:
            break
    return suffix


def _common_prefix(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def _nasal_neutral(s: str) -> str:
    """Make anusvara and class nasals before a consonant compare equal."""
    return re.sub(r"[NYRnmM](?=[^aAiIuUfFxXeEoO])", "M", s)


_PEEL_VOCALIC = (
    ("pra", "pra"), ("parA", "parA"), ("apa", "apa"), ("ava", "ava"), ("upa", "upa"),
    ("A", "AN"), ("anu", "anu"), ("su", "su"), ("aDi", "aDi"), ("api", "api"), ("ati", "ati"),
    ("aBi", "aBi"), ("prati", "prati"), ("pari", "pari"), ("vi", "vi"), ("ni", "ni"),
)


def peel_prefix(pada: str) -> list[tuple[str, str]]:
    """Ways to read ``pada`` as one prefix joined to a shorter word.

    Returns (prefix as vidyut names it, remainder) pairs; the remainder is the
    word as it would stand without the prefix, with the junction sandhi and
    the retroflexion the prefix causes undone. Nothing is checked against a
    dictionary here.
    """
    out: list[tuple[str, str]] = []
    n = len(pada)
    if n < 5:
        return out

    def add(raw: str, rest: str) -> None:
        if len(rest) < 2:
            return
        out.append((raw, rest))
        if rest[0] == "R":
            out.append((raw, "n" + rest[1:]))
        elif rest[0] == "z":
            out.append((raw, "s" + {"w": "t", "W": "T", "R": "n"}.get(rest[1], rest[1]) + rest[2:]))
        elif rest[:2] == "cC":
            out.append((raw, rest[1:]))

    if pada.startswith("sa") and pada[2] in "mMNYRn":
        if (pada[3] in VOWELS) == (pada[2] == "m") or (pada[2] == "m" and pada[3] in "pPbBm"):
            add("sam", pada[3:])
    if pada[0] == "u" and pada[1] in "dtcjwqln":
        add("ud", pada[2:])
        if pada[1:3] in ("tT", "tt"):
            add("ud", "s" + pada[2:])
        elif pada[1:3] == "dD":
            add("ud", "h" + pada[3:])
        elif pada[1:3] == "cC":
            add("ud", "S" + pada[3:])
    for base, raw in (("ni", "nis"), ("du", "dus")):
        if pada.startswith(base) and pada[2] in "rSzsH":
            add(raw, pada[3:])
        elif pada.startswith(base[0] + base[1].upper() + "r"):
            add(raw, pada[2:])
    for prefix, raw in _PEEL_VOCALIC:
        head, last = prefix[:-1], prefix[-1]
        if not pada.startswith(head) or n < len(prefix) + 2:
            continue
        after = pada[len(head):]
        c, tail = after[0], after[1:]
        if c == last and tail[0] not in VOWELS:
            add(raw, tail)
        if last in "aA":
            for merged, parts in (("A", "aA"), ("e", "iIe"), ("o", "uUo"), ("E", "eE"), ("O", "oO")):
                if c == merged:
                    for part in parts:
                        add(raw, part + tail)
            if after.startswith("Ar"):
                add(raw, "f" + after[2:])
        elif last == "i":
            if c == "y" and tail[0] in VOWELS:
                add(raw, tail)
            elif c == "I":
                add(raw, "i" + tail)
                add(raw, "I" + tail)
        elif c == "v" and tail[0] in VOWELS:
            add(raw, tail)
        elif c == "U":
            add(raw, "u" + tail)
            add(raw, "U" + tail)
    return out


def peel_gati(pada: str) -> list[tuple[str, str]]:
    """Ways to read ``pada`` as a gati word (alam, Avis, namas ...) joined to a verb form.

    Returns (gati word, remainder) pairs whose junction is the one `join_prefixes`
    makes (``alaMkaroti`` -> ``("alam", "karoti")``, ``tirodaDe`` ->
    ``("tiras", "daDe")``).
    """
    out: list[tuple[str, str]] = []
    plain = _nasal_neutral(pada)
    for gati in GATI_WORDS:
        body = gati[:-1]
        if not pada.startswith(gati[:-2]):
            continue
        for cut in range(len(body), min(len(gati) + 1, len(pada) - 2) + 1):
            rest = pada[cut:]
            if len(rest) >= 2 and _nasal_neutral(_join_gati(gati, rest)) == plain:
                out.append((gati, rest))
    return out


def peel_cvi(pada: str) -> list[tuple[str, str]]:
    """Ways to read ``pada`` as a noun in -I / -U (cvi) before a form of kf or BU.

    ``svIkaroti`` -> ``("svI", "karoti")``, ``BasmIBavati`` -> ``("BasmI", "Bavati")``.
    Whether the noun exists is left to the caller. cvi with as is rare and not tried.
    """
    out = []
    for i in range(2, len(pada) - 3):
        if pada[i] in "IU" and pada[i + 1] in "kcBb":
            out.append((pada[:i + 1], pada[i + 1:]))
    return out


_ANUSVARA = re.compile(r"M(?=[kKgGNcCjJYwWqQRtTdDnpPbBm])")


def lookup_forms(word: str) -> tuple[str, ...]:
    """The kosha spellings a typed word may stand for.

    A final visarga is tried as ``s`` and ``r``, a final anusvara as ``m``; an
    anusvara before a stop is also tried as the nasal of that stop's class
    (``saMGa`` as ``saNGa``), which is how the kosha spells it.
    """
    if word.endswith("H"):
        forms: tuple[str, ...] = (word[:-1] + "s", word[:-1] + "r")
    elif word.endswith("M"):
        forms = (word[:-1] + "m",)
    else:
        forms = (word,)
    if "M" in forms[0]:
        forms += tuple(
            nasal for nasal in (
                _ANUSVARA.sub(lambda m, f=f: _HOMORGANIC[f[m.end()]], f) for f in forms)
            if nasal not in forms)
    return forms


# --- closed classes ----------------------------------------------------------------------

# Stems declined pronominally. The kosha records one gender for most of them
# although they are used in all three.
PRONOUNS = frozenset("""
    asmad yuzmad tad etad idam adas yad kim tyad ena Bavat sarva viSva anya anyatara itara
    katara katama eka ekatara uBa uBaya sva para pUrva apara avara dakziRa uttara aDara
    antara tva tvat nema sama sima
""".split())
_CORE_PRONOUNS = frozenset(
    "asmad yuzmad tad etad idam adas yad kim sarva anya eka uBa".split())
# Unaccented short forms of the personal pronouns; each has a commoner homonym or two.
_ENCLITICS = frozenset("me te nas vas mA tvA nO vAm".split())
NUMERALS = frozenset("dvi tri catur paYcan zaz saptan azwan navan daSan tisf catasf".split())
# Words without a gender of their own: the personal pronouns and the numerals from five up.
_GENDERLESS = frozenset("asmad yuzmad paYcan zaz saptan azwan navan daSan kati".split())
# Nouns used in the plural only.
_PLURAL_ONLY = frozenset({"ap"})
# Genders the kosha records wrongly.
# Where a stem has two, the usual one comes first (go "cow" before "ox").
_LINGA_OVERRIDE = {"mAtf": ("f",), "ap": ("f",), "SrI": ("f",), "BU": ("f",), "DI": ("f",),
                   "hrI": ("f",), "BI": ("f",), "go": ("f", "m"), "div": ("f", "m"),
                   "dyo": ("f", "m")}
# Root nouns that are everyday words on their own; the others close compounds (-kft, -jit).
_ROOT_NOUNS = frozenset("""
    vAc diS kzuD yuD mud ruc tviz dfS viS sraj ruj Suc tfz tvac gir pur Dur BU DI SrI hrI BI
    dviz ap nf pad mAs Apad sampad vipad saMsad parizad upanizad samiD saMvid pratipad Sarad
    samrAj fc yuj Buj
""".split())
_ROOT_NOUN = -1.0
_FROZEN = -1.0
_UNRECORDED_NEUTER = -0.5
_EXTRA_PREFIX = -0.3
_CORE_PARTICLES = frozenset("""
    ca vA na eva api tu hi iti iva atra tatra yatra kutra atas tatas yatas kutas itas aTa
    yadi yadA tadA kadA sadA yaTA taTA kaTam evam iha adya punar saha vinA mA sma ha vE kila
    Kalu nanu nUnam ced cet uta aho he Bos prati anu upari aDas antar bahis atIva
    itTam idAnIm aDunA sarvatra sarvadA ekadA purA tAvat yAvat svayam miTas prAyas alam
    nAma namas svasti kva tarhi yarhi sakft muhur SaSvat pratyuta
    kintu kiYca aTavA yadyapi taTApi sahasA sAkzAt satatam bata hanta Dik aNga aye ayi are
    re Am om svAhA svaDA pUrvam paScAt puras puratas pfzWatas agre ciram cirAt JaWiti sapadi
    sadyas Svas hyas prAtar sAyam divA naktam nityam prAk UrDvam tiryak samyak pfTak
    nAnA mfzA miTyA vfTA muDA tUzRIm anyatra ekatra amutra paratra anyaTA sarvaTA
    sarvatas samantAt paritas aBitas uBayatas anyatas tadAnIm antarA
    antareRa fte sArDam sAkam aDastAt uparizwAt purastAt parastAt arvAk uccEs nIcEs
    SanEs ekaDA dviDA bahuDA SataSas kramaSas prAyaSas bahuSas sarvaSas asakft yugapat dvis
    tris akasmAt aTo no nahi cana cit svid nu u drAk Izat manAk kimu kimuta utAho
""".split())
# Indeclinables that readily stand first in a compound.
_COMPOUND_PARTICLES = frozenset("""
    a an su dus dur nis nir sa saha ku kad aDas antar bahis punar yaTA taTA sadA svayam prati
    anu ati aDi upa apa ava ud pari aBi ni pra vi sam A parA miTas sAkzAt alam evam itTam
    itas tatas atas tatra atra anyatra sarvatra upari puras tiras Avis prAdus divA naktam
    ciram
""".split())
# Short stems that are real words.
_SHORT_STEMS = frozenset("go nO rE DI BU BI nf Ka ap dyo dyu".split())

# Everyday neuters in -as, -is, -us. The kosha lists a rare a-stem beside most of them
# (mana beside manas), and a derived stem on some (manasA, cakzuza).
_COMMON_S_STEMS = frozenset("""
    manas tapas tejas yaSas Siras vacas tamas rajas namas vayas saras naBas ojas cetas payas
    uras Sreyas BUyas Candas medas retas srotas enas aMhas amBas arRas rahas sadas rakzas
    vakzas varcas ayas Agas eDas cakzus Danus Ayus vapus yajus havis jyotis arcis sarpis barhis
""".split())
_S_STEM_BYFORMS = frozenset(
    (stem if stem.endswith("as") else stem[:-1] + "z") + suffix
    for stem in _COMMON_S_STEMS for suffix in ("a", "A", "in"))
_COMMON_NOUN = 0.2
_BYFORM = -1.0
_GENDER_ORDER = {None: 0, "m": 0, "n": 1, "f": 2}

# Roots in everyday use, each with the classes it is usually conjugated in,
# most usual first. A reading from another class of the same root, or from a
# root that is not listed, is ranked lower (see `Morph._root_prior`).
_COMMON_ROOTS = {
    root: tuple(int(g) for g in ganas.split(","))
    for root, _, ganas in (item.partition(":") for item in """
    kf:8 BU:1 as:2,4 gam:1 vac:2 dA:3,1 dfS:1 sTA:1 i:2 yA:2 vid:2,6,4 jYA:9 Sru:1 han:2 nI:1
    grah:9 brU:2 vad:1 pat:1 man:4,8 laB:1 ji:1 tyaj:1 yuj:7,4 Ap:5 As:2 vas:1,2 car:1 hf:1
    smf:1 pA:1,2 DA:3 muc:6 kzip:6,4 viS:6 ruD:7 Bid:7 Cid:7 Buj:7,6 tan:8 krI:9 banD:9 su:5
    Sak:5 ci:5 vf:5,9 Bf:3,1 hu:3 hA:3 sev:1 BAz:1 Ikz:1 SuB:1 Df:1,6 sf:1 sfp:1 kram:1
    Bram:1,4 ram:1 ruh:1 tF:1 yaj:1 pac:1 sad:1,6 vah:1 vft:1 vfD:1 sfj:6,4 iz:6,4 pracC:6
    spfS:6 liK:6 tud:6 diS:6 lip:6 sic:6 mf:6 kF:6 gF:6,9 aS:9,5 stu:2 SI:2 SAs:2 duh:2 rud:2
    svap:2 Svas:2 dviz:2 ad:2 pU:9,1 lU:9 muz:9 manT:9,1 kliS:9,4 stf:5 stF:9 mA:2,3,4
    div:4 jan:4 pad:4 nft:4 tuz:4 puz:4,9 naS:4 kup:4 kruD:4 muh:4 yuD:4 buD:4,1 siD:4,1
    Sam:4 dam:4 snih:4 dIp:4 tfp:4 tras:4 duz:4 Suz:4 Sram:4 hfz:4,1 mad:4 kzuB:4,1 luB:4
    vyaD:4 Sliz:4 kzam:1,4 tam:4 SuD:4 ruz:4,1 nah:4 druh:4 lup:6,4 kfS:4 qI:4,1
    cur:10 cint:10 kaT:10 gaR:10 pUj:10 Bakz:10 taq:10 pAl:10 BUz:10 lakz:10 mantr:10 arT:10
    daRq:10 varR:10 rac:10 pIq:10 kzal:10 tul:10 spfh:10 mfg:10 gavez:10 Gaww:10 cud:10
    Cad:10 tark:10 sUc:10 mArg:10 kIrt:10 pUr:10,4 sAntv:10 kal:10 mAn:10,1 cUrR:10 KaRq:10
    tantr:10 yantr:10 kuts:10 guRW:10 duHK:10 carc:10 Barts:10 kumAr:10
    kfp:1 kam:1 ruc:1 mud:1 yat:1 vand:1 Sikz:1 kamp:1 BAs:1 dyut:1 has:1 jIv:1 rakz:1
    nind:1 gE:1 DyE:1 hve:1 ve:1 jval:1 cal:1 Pal:1 kzar:1 tvar:1 vraj:1 aw:1 arh:1 arc:1
    arj:1 Uh:1 eD:1 kAS:1,4 krIq:1 kruS:1 KAd:1 guh:1 Guz:1 cumb:1 jalp:1 tap:1,4 dah:1
    nand:1 nam:1 paW:1 bAD:1 Baj:1 BaR:1 Bikz:1 yAc:1 raw:1 rAj:1 lap:1 lamb:1 laz:1 loc:1
    lok:1,10 vap:1 vam:1 vfz:1 vep:1 vyaT:1 SaMs:1 SaNk:1 Sap:1,4 Suc:1 Sri:1 SlAG:1 sah:1
    sPur:6 sraMs:1 sru:1 svad:1 svan:1 hiMs:7,10 hlAd:1 hras:1 kzi:1,5,6 gad:1 gal:1 gAh:1
    gup:1 GrA:1 cezw:1 cyu:1 jF:4,9 jfmB:1 day:1 dal:1 du:5 dF:9 dru:1 DAv:1 DU:5,9 DmA:1
    Dvan:1 DvaMs:1 nard:1 nud:6 pF:3,9 pyE:1 praT:1 prI:9,4 plu:1 bfMh:1 BaYj:7 BI:3
    BraMS:1,4 majj:6 mil:6 miz:6 mI:9,4 mIl:1 mfd:9 mfS:6 mfz:4 mlE:1 yam:1 yas:4 yu:2
    raYj:4,1 raB:1 rAD:5,4 ric:7 ru:2 ruj:6 laNG:1,10 lajj:6 las:1 lA:2 lih:2 lI:4,9 luW:1
    luRW:1,10 vaYc:1,10 vA:2 vAYC:1 vij:6,7 vI:2 vfj:7 vraSc:6 Sad:1 Siz:7 SF:9 So:4 Svi:1
    zWiv:1,4 saYj:1 sAD:5 siv:4 sU:2,4 skand:1 stamB:9,1 snA:2 spand:1 sparD:1 sPuw:6,1 smi:1
    syand:1 svaYj:1 svid:4,1 heq:1 hrI:3 hval:1 aYj:7 aYc:1 an:2 am:1 av:1 fD:5,4 f:1,3
    fz:6 ej:1 Ir:2 IS:2 Ih:1 kANkz:1 kUj:1 kUrd:1 kft:6,7 kfz:1,6 klam:4 klid:4 kvaT:1 kzuD:4
    Kan:1 Kid:4,6,7 KyA:2 garj:1 garh:1 gfD:4 granT:9 glE:1 carv:1 cyut:1 jap:1 jAgf:2 juz:6
    tarj:1 tfz:4 trE:1 dAS:1 dih:2 dIkz:1 df:6 dfp:4 do:4 drA:2 cakz:2 mfj:2 vaS:2
    nij:3 piz:7 inD:7 san:8 kzaR:8 krand:1 Kel:1 guYj:1 gras:1 GUrR:1,6 cit:1 jvar:1 takz:1
    trap:1 nad:1 paR:1 pyAy:1 mUrC:1 lag:1 val:1 valg:1 vAS:4 sKal:1 stan:1 sPAy:1 hez:1
    kas:1 kuc:6,1 kaz:1 cam:1 tviz:1 dakz:1 De:1 Dfz:5,10 luYc:1 Brajj:6 Cfd:7 tfh:7
    """.split())
}
# The first of these are listed most frequent first, which settles ties (vakzyati is vac
# before it is vah).
_ROOT_RANK = {root: rank for rank, root in enumerate(list(_COMMON_ROOTS)[:40])}
# Roots of class 10 whose dhātupāṭha form is not how dictionaries cite them.
_ROOT_OVERRIDE = {"kFta~": "kIrt", "mleCa~": "mlecC"}

_CASE_PRIOR = {"nom": 0.0, "acc": -0.1, "gen": -0.4, "ins": -0.6, "loc": -0.6, "dat": -1.0,
               "abl": -1.0, "voc": -1.5}
# The dual and the benedictive as rare as the corpus has them: DCS has 47,855 dual nominals
# to 1,815,990 singular (log -3.6; finite verbs 9,635 to 430,666, -3.8), and 602
# benedictives (Mood=Prec) to 207,997 present indicatives (log -5.8).
_NUMBER_PRIOR = {"sg": 0.0, "pl": -0.5, "du": -3.6}
_TENSE_PRIOR = {"lat": 0.0, "lan": -0.4, "lit": -0.5, "vidhilin": -0.5, "lot": -0.4, "lrt": -0.6,
                "lun": -1.2, "lut": -2.5, "lrn": -3.0, "ashirlin": -5.8, "let": -6.0}
_PRESENT_SYSTEM = frozenset({"lat", "lan", "lot", "vidhilin"})
_PERSON_PRIOR = {"3": 0.0, "1": -1.1, "2": -1.0}
_SECONDARY_PRIOR = {"causative": -0.7, "desiderative": -2.5, "intensive": -3.5,
                    "denominative": -2.0}
_SHADOWED = -0.8
# A finite form of an everyday root is likelier than a rare noun that looks the same.
_COMMON_VERB = 0.5
# Readings this far below the best one are not reported.
_MARGIN = 5.0
# The gender of action nouns made with these suffixes.
_KRT_GENDER = {"GaY": "m", "ap": "m", "naN": "m", "nan": "m", "aTuc": "m", "ki": "m",
               "lyuw": "n", "ktin": "f", "a": "f", "aN": "f", "ani": "f", "ni": "f"}
_KIND_ORDER = {"I": 0, "B": 1, "T": 2, "A": 3, "K": 4}
# Suffixes whose stems end in -in and lose the n before another compound member.
# Roots that borrow their forms outside the present from another root. A borrowed form
# is read under the root it comes from, where dictionaries list it.
_SUPPLETIVE = {("as", 2): ("BU", 1), ("brU", 2): ("vac", 2)}

_LENDERS = {lender: borrower for borrower, lender in _SUPPLETIVE.items()}

_IN_KRTS = frozenset({"Rini", "ini", "GinuR"})
# A participle whose stem the kosha also lists as a plain noun or adjective
# stands in for that entry; the listing only confirms that the form is in use.
_SUPERSEDES_BASIC = frozenset({"kta", "ktavatu", "tavya", "anIyar"})

# kṛt suffixes whose stems go into the inventory of compound members.
STEM_KRTS = frozenset({
    "kta", "ktavatu", "Satf", "SAnac", "tavya", "anIyar", "yat", "Ryat", "kyap",
    "lyuw", "GaY", "tfc", "Rvul", "ktin", "ac", "ap", "Rini",
})

# Compound forms the kosha cannot supply: compound form -> (stem, is indeclinable, score).
_EXTRA_STEMS = {
    **{form: (stem, False, 0.0) for form, stem in (
        ("mad", "asmad"), ("asmad", "asmad"), ("tvad", "yuzmad"), ("yuzmad", "yuzmad"),
        ("tad", "tad"), ("etad", "etad"), ("yad", "yad"), ("kim", "kim"), ("idam", "idam"),
        ("adas", "adas"), ("Bavat", "Bavat"), ("mahA", "mahat"), ("sva", "sva"),
        ("sarva", "sarva"), ("anya", "anya"), ("eka", "eka"), ("uBaya", "uBaya"))},
    **{form: (stem, True, 0.0) for form, stem in (
        ("a", "a"), ("an", "a"), ("su", "su"), ("dus", "dus"), ("nis", "nis"), ("sa", "sa"),
        ("ku", "ku"), ("kad", "ku"))},
    **{form: (stem, False, -1.0) for form, stem in (
        ("dvA", "dvi"), ("azwA", "azwan"), ("ahar", "ahan"), ("ahas", "ahan"),
        ("mAtA", "mAtf"), ("pitA", "pitf"), ("pum", "puMs"), ("vidvat", "vidvas"))},
    # numerals in -an, which the kosha does not list as stems
    **{form: (form + "n", False, 0.0) for form in ("paYca", "sapta", "azwa", "nava", "daSa")},
}


# Inflected forms the kosha lacks: pada -> (stem, gender, case, number) readings.
def _supplement_table() -> dict[str, list[tuple[str, str, str, str]]]:
    table: dict[str, list[tuple[str, str, str, str]]] = {}
    rows = """
    ena m enam:acc.sg enO:acc.du enAn:acc.pl enena:ins.sg enayos:gen.du enayos:loc.du
    ena f enAm:acc.sg ene:acc.du enAs:acc.pl enayA:ins.sg enayos:gen.du enayos:loc.du
    ena n enat:acc.sg enad:acc.sg ene:acc.du enAni:acc.pl enena:ins.sg enayos:gen.du enayos:loc.du
    puMs m pumAn:nom.sg puman:voc.sg pumAMsam:acc.sg pumAMsO:nom.du pumAMsO:acc.du pumAMsas:nom.pl
    asmad - mattas:abl.sg asmattas:abl.pl
    yuzmad - tvattas:abl.sg yuzmattas:abl.pl
    idam n imAni:nom.pl imAni:acc.pl
    tad m sa:nom.sg
    etad m eza:nom.sg
    paYcan - paYca:nom.pl paYca:acc.pl paYcaBis:ins.pl paYcaByas:dat.pl paYcaByas:abl.pl
    paYcan - paYcAnAm:gen.pl paYcasu:loc.pl
    ap f Apas:nom.pl apas:acc.pl adBis:ins.pl adByas:dat.pl adByas:abl.pl apAm:gen.pl apsu:loc.pl
    """
    for row in rows.strip().splitlines():
        stem, gender, *forms = row.split()
        for item in forms:
            pada, _, features = item.partition(":")
            case, number = features.split(".")
            table.setdefault(pada, []).append((stem, gender.strip("-"), case, number))
    # monosyllabic feminines in I and U, which take iy / uv before a vowel
    endings = """am:acc.sg O:nom.du O:acc.du as:nom.pl as:acc.pl A:ins.sg e:dat.sg E:dat.sg
                 as:abl.sg As:abl.sg as:gen.sg As:gen.sg os:gen.du os:loc.du Am:gen.pl
                 i:loc.sg Am:loc.sg""".split()
    for stem in ("SrI", "DI", "hrI", "BI", "BU"):
        weak = stem[:-1] + ("iy" if stem.endswith("I") else "uv")
        for item in endings:
            ending, _, features = item.partition(":")
            case, number = features.split(".")
            table.setdefault(weak + ending, []).append((stem, "f", case, number))
    return table


_SUPPLEMENT = _supplement_table()
# vat: the suffix of likeness (vati, A. 5.1.115), which the corpus writes as a word of its own
_SUPPLEMENT_AVYAYA = frozenset("SanEs JaWiti vat".split())
# The sacred syllable as transliterators render the sign ॐ (vidyut gives AUM, looked up
# as AUm).
_OM_SPELLINGS = frozenset({"AUm"})

# kaScit, kenacit, kadAcana: an interrogative with the particle that makes it indefinite.
_INDEFINITE = re.compile(r"(cit|cid|cana)$")
INDEFINITE_BASES = frozenset("kim kva kadA kaTam kutas kutra kati karhi".split())


def split_indefinite(pada: str) -> Optional[tuple[str, str]]:
    """``kaScit`` -> ``("kas", "cit")``, undoing the sandhi before the particle."""
    m = _INDEFINITE.search(pada)
    if m is None or m.start() == 0:
        return None
    left = pada[:m.start()]
    if left.endswith("MS"):
        left = left[:-2] + "n"
    elif left[-1] == "S":
        left = left[:-1] + "s"
    elif left[-1] in "MY":
        left = left[:-1] + "m"
    return left, m.group(1)


def _natva_variant(pada: str) -> Optional[str]:
    """The word with its last n / R exchanged, for texts that misspell the retroflex."""
    i = max(pada.rfind("n"), pada.rfind("R"))
    if i < 1:
        return None
    return pada[:i] + ("R" if pada[i] == "n" else "n") + pada[i + 1:]
# Strong masculine forms of comparatives in -Iyas / -yas, which the kosha declines like manas.
_COMPARATIVE = {
    "yAn": (("nom", "sg"),), "yan": (("voc", "sg"),), "yAMsam": (("acc", "sg"),),
    "yAMsO": (("nom", "du"), ("acc", "du")), "yAMsas": (("nom", "pl"),),
}


class RootInfo(NamedTuple):
    """What `Morph` knows about one vidyut dhātu (root with prefixes and derived-stem suffixes)."""

    root: str                    # bare root, "gam"
    upadesha: str                # "ga\\mx~"
    gana: Optional[int]
    prefixes: tuple[str, ...]    # citation forms, outermost first
    secondary: tuple[str, ...]
    lemma: str                   # prefixes joined to the root
    lemma_sut: Optional[str]     # the same with an inserted s (saMskf), where that exists
    ident: tuple                 # roots with equal ident are the same root for the reader
    prior: float
    artha: str                   # English meaning from the dhātupāṭha, may be empty
    usage: int = 0               # prefix combinations the kosha lists for the bare root
    common: bool = False         # an everyday root in its usual class


class Derived(NamedTuple):
    """`Analysis.raw` of a reading that `Morph` builds itself instead of finding it in the kosha.

    ``kind`` is "taddhita" (a secondary derivative, ``guhyatama``), "injunctive"
    (an aorist without its augment, after mā) or "denominative" (``putrIyati``).
    """

    kind: str
    base: str                # taddhita / denominative: the nominal base; injunctive: the
                             # augmented form
    piece: str = ""          # taddhita: key of `labels.TADDHITA_INFO`; denominative: the sanādi
    entry: object = None     # what vidyut derives the word from (a kosha entry or a `Pada`)
    cut: int = 0             # taddhita: length of the base as it stands in the word


INJUNCTIVE = "injunctive (augmentless, after mā)"
# A finite form in the voice the root does not take, as the epics use it (yudhyet).
EPIC_VOICE = ", epic usage (irregular voice)"
EPIC_VOICE_SA = ", ārṣa prayoga (padavyatyaya)"
_EPIC_VOICE_PRIOR = -1.5
_AUGMENTED = frozenset({"la~N", "lu~N", "lf~N"})


_TAILS: dict[str, frozenset[str]] = {}


def _taddhita_tails(fast: Vyakarana) -> dict[str, frozenset[str]]:
    """What may follow the base in a word with each secondary suffix, in every case,
    number and gender the suffix makes (``tvAt``, ``tayA``, ``vantam``, ``inam``).

    Taken from vidyut's declension of model words (deva-tva, deva-tA, dev-in ...),
    with the n of the ending also as R (A. 8.4.2). A word whose end is none of
    these is not tried, which spares the stem lookups for most strings.
    """
    if not _TAILS:
        for key, info in TADDHITA_INFO.items():
            if info.pos == "indeclinable":
                continue
            # matup after a stem in -a is vatup (A. 8.2.9): the model of -mat ends in -i
            model, cut = {"in": ("deva", 3), "mat": ("Sakti", 5)}.get(key, ("deva", 4))
            found: set[str] = set()
            try:
                stem = Pratipadika.taddhitanta(Pratipadika.basic(model),
                                               getattr(Taddhita, info.name))
                if key == "tA":
                    stem = Pratipadika.basic(model + "ta")    # see `Morph._taddhita_table`
                for gender in info.genders:
                    for vib in _VVIBHAKTI.values():
                        for vac in _VVACANA.values():
                            word = Pada.Subanta(pratipadika=stem, linga=_VLINGA[gender],
                                                vibhakti=vib, vacana=vac)
                            for p in fast.derive(word):
                                if p.text.startswith(model[:cut]):
                                    tail = p.text[cut:]
                                    found.add(tail)
                                    found.add(natva("r", tail))
            except Exception:
                pass
            if key == "maya":                       # feminine in -mayI (A. 4.1.15)
                found |= {t for t in _TAILS_MAYI}
            _TAILS[key] = frozenset(found)
    return _TAILS


# Body-part words that end a bahuvrIhi with a feminine in -I (A. 4.1.54 svANgAc
# copasarjanAd asaMyogopaDAt, and 4.1.55 nAsikodarOzWajaNGAdantakarRaSfNgAc ca with the
# vArttika's aNga, gAtra, kaRWa), keyed by their first three letters (`Morph._feminine_rows`).
_SVANGA: dict[str, tuple[str, ...]] = {}
for _w in ("muKa", "aNga", "keSa", "naKa", "nAsika", "udara", "ozWa", "jaNGa", "danta", "karRa",
           "SfNga", "gAtra", "kaRWa", "nayana", "vadana", "locana", "Anana", "lalAwa", "kapola",
           "stana", "jaGana", "nitamba", "Uru", "BAla", "kawa", "puccCa"):
    if _w.endswith("a"):
        _SVANGA.setdefault(_w[:3], ())
        _SVANGA[_w[:3]] += (_w,)
del _w
_SVANGA_PRIOR = -1.0     # such a feminine stands only at the end of a compound
# The feminine of -maya, which vidyut declines from -mayI (`Morph._feminine_rows`).
_TAILS_MAYI = frozenset("""mayI mayIm mayyA mayyE mayyAs mayyAm mayi mayyO mayyas mayIs mayIBis
    mayIByAm mayIByas mayInAm mayIzu mayyos""".split())


def _prefixes_ok(prefixes: list[str]) -> bool:
    """False for a chain with one preverb twice in a row (A A), which the language never has."""
    canon = canonical_prefixes(prefixes)
    return all(p != q for p, q in zip(canon, canon[1:]))


def _voice_swaps() -> tuple[tuple[str, str, str, str, str, str], ...]:
    """(ending, the other voice's ending, lakara, person, number, voice of the ending).

    Thematic endings of the present system and the optative, in both
    directions: yuDyet (P) is looked up as yuDyeta (A), paSyasva (A) as paSya.
    """
    rows = """
    la~w ati ate 3 sg | anti ante 3 pl | asi ase 2 sg | Ami e 1 sg | Amas Amahe 1 pl
    la~w atas ete 3 du | aTas eTe 2 du | Avas Avahe 1 du | aTa aDve 2 pl
    la~N at ata 3 sg | an anta 3 pl | as aTAs 2 sg | am e 1 sg | Ama Amahi 1 pl
    lo~w atu atAm 3 sg | antu antAm 3 pl | a asva 2 sg | Ani E 1 sg | Ama AmahE 1 pl
    viDili~N et eta 3 sg | eyus eran 3 pl | es eTAs 2 sg | eyam eya 1 sg | ema emahi 1 pl
    """
    out = []
    for line in rows.strip().splitlines():
        lakara, first = line.split(None, 1)
        for cell in first.split("|"):
            p_end, a_end, person, number = cell.split()
            out.append((p_end, a_end, lakara, person, number, "P"))
            out.append((a_end, p_end, lakara, person, number, "A"))
    # longest ending first, so that -anti is not taken for -ti
    return tuple(sorted(out, key=lambda row: -len(row[0])))


_VOICE_SWAPS: dict[str, tuple] = {}
for _row in _voice_swaps():
    _VOICE_SWAPS.setdefault(_row[0][-1], ())
    _VOICE_SWAPS[_row[0][-1]] += (_row,)
# An augmentless aorist is far rarer than the forms it can be mistaken for.
_INJUNCTIVE_PRIOR = -1.0
# A secondary derivative the kosha does not list, built here.
_TADDHITA_PRIOR = -0.5
_VATI_LIFT = 1.0      # -vat "like" against the adjective in -vat (DCS: pUrvavat 845 IND, 4 nom.)
# ... on a base that is a compound of two stems the kosha does not list as one.
_COMPOUND_BASE_PRIOR = -3.0
# A basic stem the corpus never (or hardly ever) uses as a lemma: kurI, cakru, mahatA.
_UNUSED_STEM = -1.0
_UNUSED_COUNT = 3
# A nominal reading is an artefact of the kosha when its stem is used as a nominal lemma
# less than this share of the times the word itself occurs (the word must occur this often).
_ARTEFACT_RATIO = 0.25
_ARTEFACT_MIN_FORM = 50
# ... and a compound member is real when the corpus has it as a member this often (asi-).
_ARTEFACT_MIN_MEMBER = 20
# A word of a stem the kosha lacks, from the corpus supplement (see `build_stem_cache`).
_SUPPLEMENT_PRIOR = -0.3
# Bounds of the corpus odds between a lexicalised kṛdanta noun and the participle.
_LEXICAL_RANGE = 2.5
# Below these odds the noun is too rare beside the participle to be shown (gata, ukta).
_LEXICAL_FLOOR = -4.0


class _Reading:
    """An analysis under construction, with what ranking and pruning need."""

    __slots__ = ("a", "kind", "key", "order", "lingas", "features", "krt_class", "krt_prior",
                 "variant", "usage", "hidden", "listed", "hinted")

    def __init__(self, a: Analysis, kind: str, key: tuple, order: int):
        self.a = a
        self.kind = kind          # I(ndeclinable) B(asic) T(inanta) K(rdanta) A(bsolutive etc.)
        self.key = key
        self.order = order
        self.lingas: tuple[str, ...] = ()
        self.features = (a.gender, a.case, a.number)
        self.krt_class = ""
        self.krt_prior = 0.0
        self.variant = False
        self.listed = False       # a zero-suffix root noun the kosha also has as a plain noun
        self.hinted = False       # lingas come from a dictionary or `_LINGA_OVERRIDE`, best first
        self.usage = 0
        # how much of the root shows in the word: jigamizati is gam before it is i
        self.hidden = -len(a.root) if a.root and a.root in a.pada else 0


_MORPHS: "WeakSet[Morph]" = WeakSet()      # those that have opened their kosha


def open_kosha(path: Path) -> Optional[Kosha]:
    """The kosha at ``path`` if a living `Morph` has it open. One takes 240 MB."""
    for morph in list(_MORPHS):
        if morph._kosha is not None and morph.vidyut_dir / "kosha" == Path(path):
            return morph._kosha
    return None


class StemIndex:
    """The inventory of compound-member stems: compound form -> the kosha's stem entries.

    What a `Kosha` of the same stems would answer, from one indexed file
    (`sktwords.freq.DiskTable`) instead of the 65 MB a `Kosha` keeps in
    memory. The value of a form is one line per entry, in the order of the
    inventory:

    ``B`` text, 0 | 1 (indeclinable) | 2 (feminine in A or I), genders
    ``K`` number of the root entry, kṛt suffix, prayoga, lakāra

    Root entries are under the keys ``#<number>``: upadeśa, gaṇa, antargaṇa,
    preverbs (joined by +), sanādi suffixes, clean text and the Sanskrit, English and Hindi
    meanings. A field that is None is ``-``, a text is preceded by ``=``.
    """

    def __init__(self, table: DiskTable):
        self._table = table
        self._root = lru_cache(maxsize=1024)(self._root_uncached)

    def __contains__(self, form: str) -> bool:
        return form in self._table and not form.startswith("#")

    def get(self, form: str) -> list[PratipadikaEntry]:
        """The stem entries of a compound form; [] when it is not a stem."""
        lines = None if form.startswith("#") else self._table.get(form)
        return [self._entry(line) for line in lines.split("\n")] if lines else []

    def _entry(self, line: str) -> PratipadikaEntry:
        kind, *fields = line.split("\t")
        if kind == "B":
            text, sort, lingas = fields
            prati = (Pratipadika.nyap(text) if sort == "2"
                     else Pratipadika.basic(text, is_avyaya=sort == "1"))
            return PratipadikaEntry.Basic(pratipadika=prati,
                                          lingas=[_LINGA_ENUM[g] for g in lingas])
        root, krt, prayoga, lakara = fields
        return PratipadikaEntry.Krdanta(
            dhatu_entry=self._root(root), krt=getattr(Krt, krt),
            prayoga=None if prayoga == "-" else getattr(Prayoga, prayoga),
            lakara=None if lakara == "-" else getattr(VLakara, lakara))

    def _root_uncached(self, number: str) -> DhatuEntry:
        aup, gana, antargana, prefixes, sanadi, clean, *arthas = (
            self._table.get("#" + number).split("\t"))
        dhatu = Dhatu.mula(
            aup, getattr(Gana, gana),
            antargana=None if antargana == "-" else getattr(Antargana, antargana),
            prefixes=prefixes.split("+") if prefixes else [],
            sanadi=[getattr(Sanadi, x) for x in sanadi.split()])
        sa, en, hi = (None if x == "-" else x[1:] for x in arthas)
        return DhatuEntry(dhatu=dhatu, clean_text=clean, artha_sa=sa, artha_en=en, artha_hi=hi)

    @staticmethod
    def items(kosha: Kosha, forms: Iterable[str]) -> dict[str, str]:
        """The items of the table for ``forms``, read from a `Kosha` of the inventory."""
        def name(x) -> str:
            return "-" if x is None else x.name

        roots: dict[str, int] = {}
        out: dict[str, str] = {}
        for form in forms:
            if form in out:
                continue
            lines = []
            for entry in kosha.get(form):
                pe = entry.pratipadika_entry
                if isinstance(pe, _Basic):
                    prati = pe.pratipadika
                    sort = "1" if prati.is_avyaya else "2" if prati.is_nyap else "0"
                    lines.append(f"B\t{prati.text}\t{sort}\t"
                                 + "".join(_LINGA_KEY[x.name] for x in pe.lingas))
                    continue
                de = pe.dhatu_entry
                d = de.dhatu
                root = "\t".join(
                    [d.aupadeshika, d.gana.name, name(d.antargana), "+".join(d.prefixes),
                     " ".join(x.name for x in d.sanadi), de.clean_text]
                    + ["-" if x is None else "=" + x
                       for x in (de.artha_sa, de.artha_en, de.artha_hi)])
                number = roots.setdefault(root, len(roots))
                lines.append(f"K\t{number}\t{pe.krt.name}\t{name(pe.prayoga)}\t{name(pe.lakara)}")
            out[form] = "\n".join(lines)
        out.update((f"#{number}", root) for root, number in roots.items())
        return out


class Morph:
    """Analyses of single words, backed by vidyut's kosha.

    ``data_dir`` is the directory that holds ``vidyut/``; by default
    `paths.data_dir()`.

    ``gender_hint``, if given, is a callable that returns, for a nominal stem,
    the genders a dictionary records for it (``{"n"}`` for ``jala``; an empty
    result means "unknown"), such as `sktwords.lexicon.Lexicon.genders`. The
    kosha records many neuters as masculine only; with the hint a reading in a
    recorded gender is added where the form allows it, a reading in a gender
    the dictionary does not record is dropped beside it, and the recorded
    gender is ranked first. Without it the kosha's genders are used.
    """

    def __init__(self, data_dir: Optional[os.PathLike | str] = None, cache_size: int = 10000,
                 gender_hint: Optional[Callable[[str], Iterable[str]]] = None):
        self._data_dir = Path(data_dir) if data_dir else None
        self._gender_hint = gender_hint
        self._hints: dict[str, tuple[str, ...]] = {}
        self._lemma_counts: Optional[Callable[[str], int]] = None
        self._form_counts: Optional[Callable[[str], int]] = None
        self._nominal_counts: Optional[Callable[[str], int]] = None
        self._artefact_stems: dict[str, bool] = {}
        self._member_counts: Optional[Callable[[str], int]] = None
        self._nama_tails: Optional[dict[str, list[tuple]]] = None
        self._taddhita_cache: dict[tuple, tuple] = {}
        self._base_cache: dict[tuple, bool] = {}
        self._kosha: Optional[Kosha] = None
        self._stems: Optional[StemIndex] = None
        self._supplement_kosha: Optional[Kosha] = None
        self._lexicalised: Optional[dict[str, tuple[int, int]]] = None
        self._bases: Optional[dict] = None
        self._root_ganas: dict[str, set] = {}
        self._compounds: dict[tuple, int] = {}
        self._best_compounds: dict[tuple, int] = {}
        self._usual: dict[str, object] = {}
        self._roots: dict[tuple, RootInfo] = {}
        self._krt_stems: dict[tuple, tuple[str, ...]] = {}
        self._cache: OrderedDict[tuple, tuple[Analysis, ...]] = OrderedDict()
        self._cache_size = cache_size
        self._lingas: dict[str, tuple[str, ...]] = {}
        self._fast = Vyakarana(log_steps=False, nlp_mode=True)

    def trim_caches(self) -> None:
        """Forget what the word caches hold once one is full; only time is lost."""
        caches = (self._hints, self._artefact_stems, self._base_cache, self._roots,
                  self._krt_stems, self._lingas, self._taddhita_cache)
        if max(map(len, caches)) > 2 * self._cache_size:
            for cache in caches:
                cache.clear()

    # --- resources -----------------------------------------------------------------------

    @property
    def data_dir(self) -> Path:
        return self._data_dir if self._data_dir else paths.data_dir()

    @property
    def vidyut_dir(self) -> Path:
        return self._data_dir / "vidyut" if self._data_dir else paths.vidyut_dir()

    @property
    def kosha(self) -> Kosha:
        if self._kosha is None:
            path = self.vidyut_dir / "kosha"
            if not path.is_dir():
                raise FileNotFoundError(
                    f"vidyut kosha not found at {path}; run `skt setup` or set SKTWORDS_DATA")
            self._kosha = open_kosha(path) or Kosha(str(path))
            _MORPHS.add(self)
        return self._kosha

    @property
    def stem_cache_dir(self) -> Path:
        return self.data_dir / "cache" / "stems"

    @property
    def stems(self) -> StemIndex:
        """The inventory of compound-member stems, built on first use."""
        if self._stems is None:
            path = self.stem_cache_dir
            if not _stem_cache_ok(path):
                # once per data directory; it takes a while, so say so (on stderr)
                sys.stderr.write(f"skt: building the stem cache in {path} "
                                 "(once, about 20 seconds)...\n")
                sys.stderr.flush()
                build_stem_cache(self.data_dir if self._data_dir else None, morph=self)
            self._stems = StemIndex(DiskTable.open(path / STEM_INDEX, _stem_signature()))
        return self._stems

    @property
    def supplement(self) -> Kosha:
        """Words of the stems the corpus uses and the kosha lacks (see `build_stem_cache`)."""
        if self._supplement_kosha is None:
            self.stems
            self._supplement_kosha = Kosha(str(self.stem_cache_dir / "supplement"))
        return self._supplement_kosha

    @property
    def lexicalised(self) -> dict[str, tuple[int, int]]:
        """Stem -> (uses as a nominal lemma, uses of all its forms) for nouns the kosha derives.

        yuddha "battle", hita "benefit", jīvita "life" beside the participles of
        yudh, dhā, jīv; from the DCS training portion (`build_stem_cache`).
        """
        if self._lexicalised is None:
            self.stems
            try:
                raw = json.loads((self.stem_cache_dir / "lexicalised.json").read_text())
                self._lexicalised = {k: (int(v[0]), int(v[1])) for k, v in raw.items()}
            except (OSError, ValueError, TypeError, IndexError):
                self._lexicalised = {}
        return self._lexicalised

    def _base_roots(self) -> dict:
        """(upadeśa, gaṇa, antargaṇa) -> (clean text, English, Sanskrit meaning) of bare roots.

        Also counts, per root, the prefix combinations the kosha lists for it:
        the only sign in vidyut's data of how much a root is in use.
        """
        if self._bases is None:
            bases = {}
            entries = {}
            ganas: dict[str, set] = {}
            compounds: dict[tuple, int] = {}
            for de in self.kosha.dhatus():
                d = de.dhatu
                if d.sanadi:
                    continue
                gana = str(d.gana)
                key = (d.aupadeshika, gana, str(d.antargana))
                if d.prefixes:
                    compounds[key] = compounds.get(key, 0) + 1
                    continue
                if key in bases:
                    continue
                root = _root_text(d.aupadeshika, gana, de.clean_text)
                bases[key] = (root, de.artha_en or "", de.artha_sa or "")
                entries[key] = de
                ganas.setdefault(root, set()).add(GANA.get(gana))
            best: dict[tuple, int] = {}
            usual: dict[str, tuple[int, object]] = {}
            for key, (root, _, _) in bases.items():
                gana = GANA.get(key[1])
                used = compounds.get(key, 0)
                best[(root, gana)] = max(best.get((root, gana), 0), used)
                ranks = _COMMON_ROOTS.get(root)
                if ranks and ranks[0] == gana and used >= usual.get(root, (0, None))[0]:
                    usual[root] = (used, entries[key])
            self._bases, self._root_ganas = bases, ganas
            self._compounds, self._best_compounds = compounds, best
            self._usual = {root: entry for root, (_, entry) in usual.items()}
        return self._bases

    # --- roots ---------------------------------------------------------------------------

    def root_info(self, dhatu_entry) -> RootInfo:
        """Bare root, class, prefixes and dictionary form of a vidyut `DhatuEntry`."""
        d = dhatu_entry.dhatu
        aup = d.aupadeshika
        gana_sa = str(d.gana)
        raw_prefixes = tuple(d.prefixes)
        sanadi = tuple(str(s) for s in d.sanadi)
        antargana = str(d.antargana)
        key = (aup, gana_sa, raw_prefixes, sanadi, antargana)
        info = self._roots.get(key)
        if info is not None:
            return info
        base = self._base_roots().get((aup, gana_sa, antargana))
        if base is None:
            root = _root_text(aup, gana_sa, bare_root(aup, gana_sa == "curAdi"))
            artha_en, artha_sa = dhatu_entry.artha_en or "", dhatu_entry.artha_sa or ""
        else:
            root, artha_en, artha_sa = base
        gana = GANA.get(gana_sa)
        prefixes = canonical_prefixes(raw_prefixes)
        secondary = tuple(dict.fromkeys(
            SANADI_INFO[s].secondary for s in sanadi if s in SANADI_INFO))
        if gana is None and "denominative" not in secondary:
            secondary += ("denominative",)
        lemma = join_prefixes(prefixes, root, aup)
        lemma_sut = None
        if prefixes and prefixes[-1] in _SUT.get(root, ()):
            lemma_sut = join_prefixes(prefixes, root, aup, sut=True)
        usual = self._root_prior(root, gana, (aup, gana_sa, antargana), bool(prefixes))
        prior = usual + _EXTRA_PREFIX * max(0, len(prefixes) - 1)
        info = RootInfo(
            root=root, upadesha=aup, gana=gana, prefixes=prefixes, secondary=secondary,
            lemma=lemma, lemma_sut=lemma_sut, ident=(root, gana, artha_sa), prior=prior,
            artha=artha_en, usage=self._compounds.get((aup, gana_sa, antargana), 0),
            common=usual == 0.0 and root in _COMMON_ROOTS,
        )
        self._roots[key] = info
        return info

    def _root_prior(self, root: str, gana: Optional[int], key: tuple, prefixed: bool) -> float:
        """How usual a root is, from 0 (everyday) down to -2 (a rare homonym of a common root)."""
        used = self._compounds.get(key, 0)
        ranks = _COMMON_ROOTS.get(root)
        if ranks:
            if root == "as" and prefixed:
                ranks = (4, 2)
            if gana not in ranks:
                return -2.0
            prior = -0.5 * min(ranks.index(gana), 2)
            # dhātupāṭha doublets of the same root and class that are hardly used
            if used * 4 < self._best_compounds.get((root, gana), 0):
                prior -= 0.5
            return prior
        if gana == 10 and len(self._root_ganas.get(root, ())) > 1 and not used:
            return -1.5
        if used >= 8:
            return -0.2
        return -0.5 if used else -1.0

    @staticmethod
    def _pick_lemma(info: RootInfo, pada: str) -> str:
        """Choose between ``saMkf`` and ``saMskf`` by what the word itself shows."""
        if info.lemma_sut is None:
            return info.lemma
        n = len(info.lemma) - len(info.root)
        with_s = _nasal_neutral(info.lemma_sut[:n + 2])
        return info.lemma_sut if _nasal_neutral(pada).startswith(with_s) else info.lemma

    # --- derivations -----------------------------------------------------------------------

    def _pada_type(self, entry, dhatu, pada: str) -> Optional[str]:
        """P or A according to the ending the word actually has."""
        args = dict(dhatu=dhatu, prayoga=entry.prayoga, lakara=entry.lakara,
                    purusha=entry.purusha, vacana=entry.vacana)
        try:
            if any(p.text == pada for p in self._fast.derive(
                    Pada.Tinanta(dhatu_pada=DhatuPada.Parasmaipada, **args))):
                return "P"
            if any(p.text == pada for p in self._fast.derive(
                    Pada.Tinanta(dhatu_pada=DhatuPada.Atmanepada, **args))):
                return "A"
        except Exception:
            return None
        return None

    def krdanta_stems(self, pratipadika_entry, info: RootInfo, krt: str,
                      tense: Optional[str], voice: Optional[str]) -> tuple[str, ...]:
        """All nominal stems a kṛdanta entry can have ("gata"; "jagmivas", "jaganvas").

        vidyut's Python derivation ignores the tense and voice recorded on an
        entry, so future and passive participles are built from the matching
        finite verb instead.
        """
        d = pratipadika_entry.dhatu_entry.dhatu
        key = (info.upadesha, info.gana, d.antargana, tuple(d.prefixes), tuple(d.sanadi),
               krt, tense, voice)
        stems = self._krt_stems.get(key)
        if stems is not None:
            return stems
        try:
            if tense == "lrt" or voice == "passive":
                stems = self._tense_participle_stems(d, krt, tense, voice)
            else:
                stems = tuple(dict.fromkeys(
                    p.text for p in self._fast.derive(pratipadika_entry)))
        except Exception:
            stems = ()
        self._krt_stems[key] = stems
        return stems

    def finite_forms(self, dhatu, tense: Optional[str], voice: Optional[str],
                     pada_type: str) -> tuple[str, ...]:
        """3rd sg. forms of the tense and voice a participle is built on."""
        lakara = VLakara.Lrt if tense == "lrt" else VLakara.Lat
        prayoga = Prayoga.Karmani if voice == "passive" else Prayoga.Kartari
        dhatu_pada = DhatuPada.Parasmaipada if pada_type == "P" else DhatuPada.Atmanepada
        return tuple(dict.fromkeys(p.text for p in self._fast.derive(Pada.Tinanta(
            dhatu=dhatu, prayoga=prayoga, lakara=lakara, purusha=Purusha.Prathama,
            vacana=Vacana.Eka, dhatu_pada=dhatu_pada))))

    def _tense_participle_stems(self, dhatu, krt: str, tense, voice) -> tuple[str, ...]:
        out = []
        if krt == "Satf":
            for form in self.finite_forms(dhatu, tense, voice, "P"):
                if form.endswith("ati"):
                    out.append(form[:-1])
        else:
            for form in self.finite_forms(dhatu, tense, voice, "A"):
                if form.endswith("ate"):
                    base = form[:-2]
                    out.append(base + natva(base, "mAna"))
        return tuple(dict.fromkeys(out))

    # --- analysis --------------------------------------------------------------------------

    def is_pada(self, pada: str, *, derive: bool = False) -> bool:
        """True if the kosha knows ``pada`` as an inflected word.

        With ``derive`` the slower check of `analyze` is used for words the
        kosha lacks, which also accepts verb forms with a prefix + root
        combination the kosha does not list.
        """
        kosha = self.kosha
        supplement = self.supplement
        for form in lookup_forms(pada):
            if (form in kosha or form in supplement or form in _SUPPLEMENT
                    or form in _SUPPLEMENT_AVYAYA or form in _CORE_PARTICLES
                    or form in _OM_SPELLINGS):
                return True
        voiced = _PAUSA_VOICED.get(pada[-1:])
        if voiced is not None and len(pada) >= 3 and (pada[:-1] + voiced) in kosha:
            # the pausa form of an indeclinable in -d (svit): only if it is one
            if self._pausa_avyaya(pada, [], False):
                return True
        return derive and bool(self.analyze(pada))

    def analyze(self, pada: str, *, full: bool = False) -> list[Analysis]:
        """All readings of one un-sandhied word (SLP1), best first.

        ``Analysis.pada`` is the word as the kosha spells it: a final visarga
        restored to ``s`` or ``r``, a final anusvara to ``m``, an anusvara
        before a stop to the nasal of its class. A word with no reading is
        tried as an interrogative + ``cit`` / ``cana`` (``kaScit``), as a
        secondary derivative of a known stem (``guhyatama``, ``AScaryavat``,
        ``avivekitA``, ``kramaSas``) and with its last ``n`` / ``R`` exchanged.
        A word without a finite-verb reading is also tried as an aorist
        without its augment after prohibitive mā (``mA BUs``) and as a
        denominative (``putrIyati``, ``SabdAyate``).

        By default readings that only reflect how the kosha was generated are
        left out: genders a stem does not have, zero-suffix root nouns beside a
        real reading, alternative suffixes that yield the same stem. ``full``
        keeps them, at the bottom of the list.
        """
        key = (pada, full)
        cached = self._cache.get(key)
        if cached is None:
            found: list[Analysis] = []
            forms = lookup_forms(pada)
            for form in forms:
                found.extend(self._analyze_form(form, full))
            found.extend(self._pausa_avyaya(pada, found, full))
            found.extend(self._vati(pada, found))
            if not found:
                found.extend(self._indefinite(forms[0]))
            if not any(a.pos == "verb" for a in found):
                for form in forms:
                    found.extend(self._injunctive(form, full))
                    found.extend(self._denominative(form))
            if not found:
                for form in forms:
                    found.extend(self._taddhita(form))
            if not found:
                for form in forms:
                    for variant in spelling_variants(form):
                        if variant not in forms:
                            found.extend(self._analyze_form(variant, full))
            if not found:
                for form in forms:
                    variant = _natva_variant(form)
                    if variant is not None:
                        found.extend(self._analyze_form(variant, full))
            if len(found) > 1:
                found.sort(key=lambda a: -a.score)
                found = _distinct(found)
            cached = tuple(found)
            self._cache[key] = cached
            if len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)
        return [replace(a, glosses=[], morphemes=[]) for a in cached]

    def _vati(self, pada: str, found: list[Analysis]) -> list[Analysis]:
        """The indeclinable in -vat "like ..." (vati, A. 5.1.115) of a known nominal stem
        (brAhmaRavat, anDavat), also where the kosha lists the word as an adjective in -vat."""
        if len(pada) < 6 or not pada.endswith(("vat", "vad")) or any(
                a.pos == "indeclinable" for a in found):
            return []
        if pada.endswith("vad"):
            pada = pada[:-1] + "t"
        if not self._taddhita_bases(pada[:-3], "vati"):
            return []
        made = self._taddhita(pada)
        if not found:
            return made             # with the adjectives in -vat (matup) the kosha lacks
        return [a for a in made if a.raw is not None and a.raw.piece == "vati"]

    def _pausa_avyaya(self, pada: str, found: list[Analysis], full: bool) -> list[Analysis]:
        """Indeclinables the kosha spells with a final voiced stop, read in their pausa
        form (svit for svid, kadAcit for kadAcid: A. 8.4.56 vAvasAne)."""
        voiced = _PAUSA_VOICED.get(pada[-1:])
        if voiced is None or len(pada) < 3:
            return []
        have = {a.lemma for a in found if a.pos == "indeclinable"}
        out = []
        for a in self._analyze_form(pada[:-1] + voiced, full):
            if a.pos == "indeclinable" and a.lemma not in have:
                have.add(a.lemma)
                out.append(replace(a, pada=pada))
        return out

    def _analyze_form(self, pada: str, full: bool) -> list[Analysis]:
        listed = self.kosha.get(pada)
        entries = listed + self.supplement.get(pada)
        readings: dict[tuple, _Reading] = {}
        for order, entry in enumerate(entries):
            try:
                if isinstance(entry, _Tinanta):
                    self._read_tinanta(entry, pada, order, readings)
                else:
                    pe = entry.pratipadika_entry
                    if isinstance(pe, _Basic):
                        if order >= len(listed):
                            before = set(readings)
                            self._read_basic(entry, pe, pada, order, readings)
                            for key in set(readings) - before:
                                readings[key].a.score += _SUPPLEMENT_PRIOR
                        else:
                            self._read_basic(entry, pe, pada, order, readings)
                    else:
                        self._read_krdanta(entry, pe, pada, order, readings)
            except (KeyError, ValueError):
                continue
        if not any(r.kind in "TA" or r.a.pos == "participle" for r in readings.values()):
            self._unlisted(pada, readings, len(entries))
        if not any(r.kind in "TA" or r.a.pos == "participle" for r in readings.values()):
            self._gati(pada, readings, len(entries))
        self._supplement(pada, readings, len(entries))
        if not readings:
            return []
        self._complete(pada, readings)
        self._lend(pada, readings)
        self._regender(pada, readings)
        kept = self._prune(list(readings.values()), full, pada)
        kept.sort(key=lambda r: (-r.a.score, _KIND_ORDER[r.kind], r.hidden,
                                 _ROOT_RANK.get(r.a.root, 99), -r.usage,
                                 _gender_rank(r), r.order))
        return _distinct([r.a for r in kept])

    def _indefinite(self, pada: str) -> list[Analysis]:
        """Readings of an interrogative written together with cit or cana."""
        split = split_indefinite(pada)
        if split is None:
            return []
        left, particle = split
        note = iast(particle)
        # kadAcit, kvacit, kaTaMcit are words of their own in the dictionaries; the
        # declined kim keeps its stem as lemma (kaScit, kenacit)
        return [
            replace(a, pada=pada, label_en=f"{a.label_en}, indefinite with {note}",
                    label_sa=f"{a.label_sa} + {note}",
                    lemma=pada if a.pos == "indeclinable" else a.lemma)
            for a in self.analyze(left)
            if a.lemma in INDEFINITE_BASES and a.pos in ("nominal", "indeclinable")]

    def _supplement(self, pada: str, readings: dict, order: int) -> None:
        """Readings for the few common forms the kosha does not have."""
        core = pada in _CORE_PARTICLES
        if pada in _OM_SPELLINGS and ("I", "om") not in readings:
            a = Analysis(pada=pada, pos="indeclinable", lemma="om", score=0.0,
                         label_en="indeclinable", label_sa="avyaya")
            readings[("I", "om")] = _Reading(a, "I", ("I", "om"), order)
        if (core or pada in _SUPPLEMENT_AVYAYA) and ("I", pada) not in readings:
            a = Analysis(pada=pada, pos="indeclinable", lemma=pada, score=0.0 if core else -1.2,
                         label_en="indeclinable", label_sa="avyaya")
            readings[("I", pada)] = _Reading(a, "I", ("I", pada), order)
        rows = list(_SUPPLEMENT.get(pada, ()))
        for ending, features in _COMPARATIVE.items():
            if pada.endswith(ending) and len(pada) > len(ending) + 1:
                stem = pada[:-len(ending)] + "yas"
                listed = any(
                    not isinstance(e, _Tinanta) and isinstance(e.pratipadika_entry, _Basic)
                    and e.pratipadika_entry.pratipadika.text == stem
                    for e in self.kosha.get(stem + "A"))
                if listed:
                    rows.extend((stem, "m", case, number) for case, number in features)
        feminine = self._feminine_rows(pada)
        rows.extend(feminine)
        svanga = self._svanga_rows(pada)
        rows.extend(svanga)
        for stem, gender, case, number in rows:
            key = ("B", stem, gender or None, case, number)
            if key in readings:
                continue
            closed = stem in PRONOUNS or stem in NUMERALS
            score = (0.0 if closed else -1.0) + _CASE_PRIOR[case]
            if stem not in NUMERALS and stem not in _PLURAL_ONLY:
                score += _NUMBER_PRIOR[number]
            a = Analysis(pada=pada, pos="nominal", lemma=stem, stem=stem, gender=gender or None,
                         case=case, number=number, score=score,
                         label_en=nominal_label_en(case, number, gender),
                         label_sa=nominal_label_sa(case, number, gender))
            if (stem, gender, case, number) in svanga:
                a.score += _SVANGA_PRIOR
                a.label_en += ", feminine in -ī (body-part word ending a bahuvrīhi)"
            readings[key] = _Reading(a, "B", key, order)
            if (stem, gender, case, number) in feminine or (stem, gender, case, number) in svanga:
                readings[key].lingas = ("f",)

    def _svanga_rows(self, pada: str) -> list[tuple[str, str, str, str]]:
        """A body-part word ending a bahuvrIhi makes its feminine in -I (A. 4.1.54-55:
        candramuKI, avanatANgi voc., tanUdarI); the word is read so only as such a final."""
        rows: list[tuple[str, str, str, str]] = []
        for stem in _SVANGA.get(pada[:3], ()):
            base = stem[:-1]
            if not pada.startswith((base + "I", base + "i", base + "y")) or len(pada) > len(base) + 4:
                continue
            fem = Pratipadika.nyap(base + "I")
            for case, vib in _VVIBHAKTI.items():
                for number, vac in _VVACANA.items():
                    try:
                        word = Pada.Subanta(pratipadika=fem, linga=VLinga.Stri, vibhakti=vib,
                                            vacana=vac)
                        if any(p.text == pada for p in self._fast.derive(word)):
                            rows.append((stem, "f", case, number))
                    except Exception:
                        continue
        return rows

    def _feminine_rows(self, pada: str) -> list[tuple[str, str, str, str]]:
        """Feminines in -I of listed comparatives in -yas and adjectives in -maya.

        garIyasI, BUyasIm, tejomayI (A. 4.1.6, 4.1.15): the kosha declines the
        stems like neuters only. The feminine is derived with vidyut.
        """
        rows: list[tuple[str, str, str, str]] = []
        for marker, cut in (("yas", 3), ("may", 4)):
            j = pada.find(marker, 2)
            if j < 0:
                continue
            stem = pada[:j + cut] if marker == "yas" else pada[:j + 3] + "a"
            rest = pada[j + 3:]
            if not rest or rest[0] not in "Iy":
                continue
            listed = any(
                not isinstance(e, _Tinanta) and isinstance(e.pratipadika_entry, _Basic)
                and e.pratipadika_entry.pratipadika.text == stem
                for e in self.kosha.get(stem + ("A" if marker == "yas" else "ena")))
            if not listed:
                continue
            fem = Pratipadika.nyap(stem[:-1] + "I" if marker == "may" else stem + "I")
            for case, vib in _VVIBHAKTI.items():
                for number, vac in _VVACANA.items():
                    try:
                        word = Pada.Subanta(pratipadika=fem, linga=VLinga.Stri, vibhakti=vib,
                                            vacana=vac)
                        if any(p.text == pada for p in self._fast.derive(word)):
                            rows.append((stem, "f", case, number))
                    except Exception:
                        continue
        return rows

    def _is_feminine_form(self, prati, pada: str, entry) -> bool:
        """True if ``pada`` is the feminine of ``prati`` in the case and number of ``entry``."""
        try:
            word = Pada.Subanta(pratipadika=prati, linga=VLinga.Stri, vibhakti=entry.vibhakti,
                                vacana=entry.vacana)
            return any(p.text == pada for p in self._fast.derive(word))
        except Exception:
            return False

    def _unlisted(self, pada: str, readings: dict, order: int) -> None:
        """Verbal readings with a prefix + root combination the kosha does not list.

        The word is tried as each prefix joined to a verb form the kosha does
        have; a reading is added only if vidyut derives exactly this word from
        the prefixed root.
        """
        splits = peel_prefix(pada)
        self._grow(pada, splits, readings, order)
        if self._has_verbal(readings):
            return
        # two preverbs (sam-pari-vArya, sam-A-tizWet)
        kosha = self.kosha
        deeper = [((raw, raw2), rest2) for raw, rest in splits if rest not in kosha
                  for raw2, rest2 in peel_prefix(rest)]
        if deeper:
            self._grow(pada, deeper, readings, order)
            if self._has_verbal(readings):
                return
        self._other_voice(pada, [((), pada)] + [((raw,), rest) for raw, rest in splits]
                          + [(raws, rest) for raws, rest in deeper], readings, order)

    @staticmethod
    def _has_verbal(readings: dict) -> bool:
        return any(r.kind in "TA" or r.a.pos == "participle" for r in readings.values())

    def _other_voice(self, pada: str, splits: list[tuple[tuple[str, ...], str]],
                     readings: dict, order: int) -> None:
        """Finite forms in the voice the kosha does not list for the root.

        The ending is exchanged for that of the other voice (yuDyet for
        yuDyeta, sampfcCeTAs for pfcCet); a verb form the kosha has with the
        same tense, person and number gives the root. If vidyut derives the
        word with the prefixes, the voice is regular (sam + pracch takes the
        middle, A. 1.3.29). Otherwise, in the present system and the optative,
        the reading is kept as the epic use of one voice for the other, with
        the label suffix `EPIC_VOICE` and `_EPIC_VOICE_PRIOR` added to the score.
        """
        kosha = self.kosha
        seen: set[tuple] = set()
        bare = not readings          # the epic reading only for a word without any other
        for raws, rest in splits:
            for ending, other, lakara, person, number, voice in _VOICE_SWAPS.get(rest[-1:], ()):
                if not rest.endswith(ending) or len(rest) <= len(ending) + 1:
                    continue
                alt = rest[:-len(ending)] + other
                for entry in kosha.get(alt):
                    if (not isinstance(entry, _Tinanta) or str(entry.lakara) != lakara
                            or PURUSHA[str(entry.purusha)].key != person
                            or VACANA[str(entry.vacana)].key != number
                            or str(entry.prayoga) != "kartari"):
                        continue
                    given = entry.dhatu_entry
                    d = given.dhatu
                    if not _prefixes_ok(list(raws) + list(d.prefixes)):
                        continue
                    mark = (raws, d.aupadeshika, str(d.gana), tuple(d.prefixes), tuple(d.sanadi),
                            lakara, person, number)
                    if mark in seen:
                        continue
                    seen.add(mark)
                    try:
                        grown = DhatuEntry(dhatu=d.with_prefixes(list(raws) + list(d.prefixes)),
                                           clean_text=given.clean_text, artha_sa=given.artha_sa,
                                           artha_en=given.artha_en)
                        twin = PadaEntry.Tinanta(
                            dhatu_entry=grown, prayoga=entry.prayoga, lakara=entry.lakara,
                            purusha=entry.purusha, vacana=entry.vacana)
                        regular = any(p.text == pada for p in self._fast.derive(twin))
                    except Exception:
                        continue
                    if regular and raws:
                        self._read_tinanta(twin, pada, order, readings)
                        continue
                    if regular or not bare or LAKARA[lakara].key not in _PRESENT_SYSTEM:
                        continue
                    if raws and not self._prefix_fits(pada, raws, rest):
                        continue
                    before = set(readings)
                    self._read_tinanta(twin, pada, order, readings)
                    for key in set(readings) - before:
                        a = readings[key].a
                        a.pada_type = voice
                        a.score += _EPIC_VOICE_PRIOR
                        a.label_en = verb_label_en(a.tense, a.person, a.number, a.voice, voice,
                                                   a.secondary) + EPIC_VOICE
                        a.label_sa = verb_label_sa(a.tense, a.person, a.number,
                                                   PRAYOGA[str(entry.prayoga)].sa, voice,
                                                   a.secondary) + EPIC_VOICE_SA

    def _prefix_fits(self, pada: str, raws: tuple[str, ...], rest: str) -> bool:
        """True if the prefixes joined to ``rest`` by the grammar's sandhi give ``pada``."""
        try:
            return _nasal_neutral(join_prefixes(raws, rest)) == _nasal_neutral(pada)
        except Exception:
            return False

    def _gati(self, pada: str, readings: dict, order: int) -> None:
        """Verbal readings with a gati word before the verb (alaMkaroti, AvirBUta, svIkftya).

        The gati words of `labels.GATI_WORDS` and nominal stems in -I / -U (cvi,
        A. 5.4.50) before kf, BU and as are tried like prefixes; vidyut must
        derive exactly this word from the root with the gati word prefixed.
        """
        for gati, rest in peel_gati(pada):
            self._grow(pada, [(gati, rest)], readings, order, roots=_GATI_ROOTS.get(gati))
        cvi = [(g, rest) for g, rest in peel_cvi(pada) if self._cvi_base(g)]
        if cvi:
            self._grow(pada, cvi, readings, order, roots=("kf", "BU"))

    def _cvi_base(self, gati: str) -> bool:
        """``svI``, ``BasmI``, ``stamBI``: the cvi form of a noun the kosha knows."""
        body, last = gati[:-1], gati[-1]
        if len(body) < 2:
            return False
        if last == "I":
            if body.endswith("r"):
                candidates = (body + "i", body + "a", body[:-1] + "f")
            else:
                candidates = (body + "a", body + "i", body + "an", body + "in", body + "as")
        else:
            candidates = (body + "u",)
        try:
            return any(self._known_stem(c) for c in candidates)
        except Exception:
            return False

    def _grow(self, pada: str, splits: list[tuple[str, str]], readings: dict, order: int,
              roots: Optional[tuple[str, ...]] = None) -> None:
        """Readings of ``pada`` as a prefix joined to a verb form the kosha has (see `_unlisted`)."""
        tried: set[tuple] = set()
        kosha = self.kosha
        for raw, rest in splits:
            raws = [raw] if isinstance(raw, str) else list(raw)
            entries = kosha.get(rest)
            if rest.endswith("ya"):
                # the absolutive in -ya is not built on that in -tvA: find the root through
                # other forms of the same weak stem
                base = rest[:-2]
                probes = [base + "yate", base + "tvA", base + "itvA", base + "tum"]
                if base.endswith("t"):
                    probes.append(base + "vA")
                entries = entries + [e for probe in probes for e in kosha.get(probe)]
            for entry in entries:
                finite = isinstance(entry, _Tinanta)
                pe = None if finite else entry.pratipadika_entry
                if pe is not None and isinstance(pe, _Basic):
                    continue
                given = entry.dhatu_entry if finite else pe.dhatu_entry
                d = given.dhatu
                if roots is not None and (d.prefixes or self.root_info(given).root not in roots):
                    continue
                if len(raws) > 1 and not _prefixes_ok(raws + list(d.prefixes)):
                    continue
                root = (tuple(raws), d.aupadeshika, str(d.gana), tuple(d.prefixes),
                        tuple(d.sanadi))
                try:
                    grown = DhatuEntry(
                        dhatu=d.with_prefixes(raws + list(d.prefixes)),
                        clean_text=given.clean_text, artha_sa=given.artha_sa,
                        artha_en=given.artha_en)
                    if finite:
                        twin = PadaEntry.Tinanta(
                            dhatu_entry=grown, prayoga=entry.prayoga, lakara=entry.lakara,
                            purusha=entry.purusha, vacana=entry.vacana)
                        if any(p.text == pada for p in self._fast.derive(twin)) or (
                                roots is not None and str(entry.lakara) in _AUGMENTED):
                            # vidyut puts the augment before a gati word (aprAdurAsIt);
                            # the gati is joined to the augmented verb (prAdurAsIt), as
                            # `peel_gati` has checked
                            self._read_tinanta(twin, pada, order, readings)
                    elif KRT_INFO[pe.krt.name].pos != "nominal":
                        mark = (root, pe.krt.name, str(pe.lakara), str(pe.prayoga),
                                str(entry.linga), str(entry.vibhakti), str(entry.vacana))
                        if mark not in tried:
                            tried.add(mark)
                            stem = PratipadikaEntry.Krdanta(
                                dhatu_entry=grown, krt=pe.krt, prayoga=pe.prayoga,
                                lakara=pe.lakara)
                            twin = PadaEntry.Subanta(
                                pratipadika_entry=stem, linga=entry.linga,
                                vibhakti=entry.vibhakti, vacana=entry.vacana)
                            if any(p.text == pada for p in self._fast.derive(twin)):
                                self._read_krdanta(twin, stem, pada, order, readings)
                    if pada.endswith("ya") and root not in tried:
                        # the absolutive of a prefixed root is not built on the simple one
                        tried.add(root)
                        stem = PratipadikaEntry.Krdanta(dhatu_entry=grown, krt=Krt.ktvA)
                        twin = PadaEntry.Subanta(pratipadika_entry=stem)
                        if any(p.text == pada for p in self._fast.derive(twin)):
                            self._read_krdanta(twin, stem, pada, order, readings)
                except Exception:
                    continue

    def _complete(self, pada: str, readings: dict) -> None:
        """Add the usual root where the kosha lists a form only under a rare homonym.

        The kosha has the aorist of ``kf`` only for the class 5 root "to hurt",
        although the class 8 root "to do" forms it identically.
        """
        for reading in list(readings.values()):
            if reading.kind != "T":
                continue
            a = reading.a
            usual = self._usual.get(a.root)
            if usual is None or a.gana == GANA.get(str(usual.dhatu.gana)):
                continue
            entry = a.raw
            given = entry.dhatu_entry.dhatu
            dhatu = usual.dhatu
            try:
                if given.prefixes:
                    dhatu = dhatu.with_prefixes(list(given.prefixes))
                if given.sanadi:
                    dhatu = dhatu.with_sanadi(list(given.sanadi))
                twin = PadaEntry.Tinanta(
                    dhatu_entry=DhatuEntry(dhatu=dhatu, clean_text=usual.clean_text,
                                           artha_sa=usual.artha_sa, artha_en=usual.artha_en),
                    prayoga=entry.prayoga, lakara=entry.lakara, purusha=entry.purusha,
                    vacana=entry.vacana)
                info = self.root_info(twin.dhatu_entry)
                key = ("T", info.ident, info.prefixes, info.secondary, a.tense, a.person,
                       a.number, a.voice)
                if key in readings or not any(
                        p.text == pada for p in self._fast.derive(twin)):
                    continue
            except Exception:
                continue
            self._read_tinanta(twin, pada, reading.order, readings)

    def _lend(self, pada: str, readings: dict) -> None:
        """Re-read a borrowed form under the root that lends it (A. 2.4.52 f.).

        brū has no forms outside the present system: uvAca, Uce, aByuvAca are
        forms of vac; as borrows from BU likewise. The kosha lists some of them
        under the borrower; they are read again under the lender, where the
        dictionaries list them, and kept only if vidyut derives the word so.
        """
        for key, reading in list(readings.items()):
            a = reading.a
            if reading.kind not in "TKA" or (a.root, a.gana) not in _SUPPLETIVE:
                continue
            if reading.kind == "T" and a.tense in _PRESENT_SYSTEM:
                continue
            if reading.kind == "K" and reading.krt_class in ("Satf", "SAnac"):
                continue
            lender_root, _ = _SUPPLETIVE[(a.root, a.gana)]
            usual = self._usual.get(lender_root)
            entry = a.raw
            if usual is None or entry is None:
                continue
            try:
                given = (entry.dhatu_entry if reading.kind == "T"
                         else entry.pratipadika_entry.dhatu_entry).dhatu
                dhatu = usual.dhatu
                if given.prefixes:
                    dhatu = dhatu.with_prefixes(list(given.prefixes))
                if given.sanadi:
                    dhatu = dhatu.with_sanadi(list(given.sanadi))
                grown = DhatuEntry(dhatu=dhatu, clean_text=usual.clean_text,
                                   artha_sa=usual.artha_sa, artha_en=usual.artha_en)
                if reading.kind == "T":
                    twin = PadaEntry.Tinanta(
                        dhatu_entry=grown, prayoga=entry.prayoga, lakara=entry.lakara,
                        purusha=entry.purusha, vacana=entry.vacana)
                else:
                    pe = entry.pratipadika_entry
                    stem = PratipadikaEntry.Krdanta(dhatu_entry=grown, krt=pe.krt,
                                                    prayoga=pe.prayoga, lakara=pe.lakara)
                    if entry.is_avyaya:
                        twin = PadaEntry.Subanta(pratipadika_entry=stem)
                    else:
                        twin = PadaEntry.Subanta(pratipadika_entry=stem, linga=entry.linga,
                                                 vibhakti=entry.vibhakti, vacana=entry.vacana)
                derived = any(p.text == pada for p in self._fast.derive(twin))
            except Exception:
                derived = False
            if derived:
                del readings[key]
                if reading.kind == "T":
                    self._read_tinanta(twin, pada, reading.order, readings)
                else:
                    self._read_krdanta(twin, twin.pratipadika_entry, pada, reading.order,
                                       readings)
                continue
            # vidyut keeps the lender to its own pada (vac has no middle); the grammar keeps
            # the borrower's: Uce is the middle of brU, made with vac
            lender = self.root_info(usual)
            a.root, a.gana, a.root_upadesha = lender.root, lender.gana, lender.upadesha
            a.lemma = join_prefixes(a.prefixes, lender.root, lender.upadesha)

    def _hint(self, stem: str) -> tuple[str, ...]:
        """Genders the ``gender_hint`` gives for a stem, in m, n, f order; () when unknown."""
        if self._gender_hint is None or not stem:
            return ()
        found = self._hints.get(stem)
        if found is None:
            try:
                given = set(self._gender_hint(stem) or ())
            except Exception:
                given = set()
            found = tuple(g for g in ("m", "n", "f") if g in given)
            self._hints[stem] = found
        return found

    def _regender(self, pada: str, readings: dict) -> None:
        """Give basic stems the genders a dictionary records for them.

        The genders are those of `_LINGA_OVERRIDE`, else those of the
        ``gender_hint``; a hint naming all three genders (an adjective) says
        nothing and is ignored. A recorded gender the kosha has no reading in
        is added when vidyut declines the stem in it to this very word (jalena
        as a neuter, SrIs as a feminine); `_prune` then drops the readings in
        genders the stem is not recorded with beside them.
        """
        groups: dict[str, list[_Reading]] = {}
        for r in readings.values():
            if r.kind == "B" and r.a.gender and r.a.stem not in PRONOUNS \
                    and r.a.stem not in NUMERALS:
                groups.setdefault(r.a.stem, []).append(r)
        for stem, group in groups.items():
            target = _LINGA_OVERRIDE.get(stem)
            if target is None:
                hint = self._hint(stem)
                if not hint or len(hint) == 3:
                    continue
                target = hint
            have = {(r.a.gender, r.a.case, r.a.number) for r in group}
            for r in group:
                r.lingas, r.hinted = target, True
            slots = {(r.a.case, r.a.number) for r in group}
            for gender in target:
                for case, number in slots:
                    if (gender, case, number) in have:
                        continue
                    try:
                        word = Pada.Subanta(
                            pratipadika=Pratipadika.basic(stem), linga=_VLINGA[gender],
                            vibhakti=_VVIBHAKTI[case], vacana=_VVACANA[number])
                        if not any(p.text == pada for p in self._fast.derive(word)):
                            continue
                    except Exception:
                        continue
                    model = next(r for r in group if (r.a.case, r.a.number) == (case, number))
                    a = replace(model.a, gender=gender, raw=word,
                                label_en=nominal_label_en(case, number, gender),
                                label_sa=nominal_label_sa(case, number, gender))
                    key = ("B", stem, gender, case, number)
                    fresh = _Reading(a, "B", key, model.order)
                    fresh.lingas, fresh.hinted = target, True
                    readings[key] = fresh
                    have.add((gender, case, number))

    def _injunctive(self, pada: str, full: bool) -> list[Analysis]:
        """An aorist without its augment, as after prohibitive mā (A. 6.4.74): mA BUs, mA SucaH."""
        if len(pada) < 2 or pada[0] in VOWELS:
            return []
        if not any(isinstance(e, _Tinanta) and str(e.lakara) == "lu~N"
                   for e in self.kosha.get("a" + pada)):
            return []
        out = []
        for a in self._analyze_form("a" + pada, full):
            if a.pos != "verb" or a.tense != "lun" or a.prefixes:
                continue
            out.append(replace(
                a, pada=pada, score=a.score + _INJUNCTIVE_PRIOR,
                label_en=f"{a.label_en}, {INJUNCTIVE}",
                label_sa=f"{a.label_sa}, aḍabhāva (māṅyoga)",
                raw=Derived("injunctive", "a" + pada, "", a.raw)))
        return out

    def _known_stem(self, stem: str) -> bool:
        """True if the kosha has ``stem`` as a nominal stem (in any form a compound uses)."""
        if len(stem) < 2:
            return False
        form = compound_form(stem) or stem
        try:
            return self.is_stem(form) and any(a.lemma == stem and a.stem == stem
                                              for a in self.stem_analyses(form))
        except Exception:
            return False

    def _tails(self) -> dict[str, list[tuple]]:
        """Endings after the -y- of a denominative stem, with the tiṅ features they stand for."""
        if self._nama_tails is None:
            tails: dict[str, list[tuple]] = {}
            for base, sanadi, head in (("putra", Sanadi.kyac, "putrIy"),
                                       ("Sabda", Sanadi.kyaN, "SabdAy")):
                dhatu = Dhatu.nama(Pratipadika.basic(base), nama_sanadi=sanadi)
                for lakara in (VLakara.Lat, VLakara.Lot, VLakara.VidhiLin, VLakara.Lrt):
                    for purusha in (Purusha.Prathama, Purusha.Madhyama, Purusha.Uttama):
                        for vacana in (Vacana.Eka, Vacana.Dvi, Vacana.Bahu):
                            for dp in (DhatuPada.Parasmaipada, DhatuPada.Atmanepada):
                                args = (lakara, purusha, vacana, dp)
                                try:
                                    found = self._fast.derive(Pada.Tinanta(
                                        dhatu=dhatu, prayoga=Prayoga.Kartari, lakara=lakara,
                                        purusha=purusha, vacana=vacana, dhatu_pada=dp))
                                except Exception:
                                    continue
                                for p in found:
                                    if p.text.startswith(head):
                                        combos = tails.setdefault(p.text[len(head):], [])
                                        if args not in combos:
                                            combos.append(args)
            self._nama_tails = tails
        return self._nama_tails

    def _denominative(self, pada: str) -> list[Analysis]:
        """A verb made from a noun with kyac or kyaN (putrIyati, namasyati, SabdAyate).

        The noun must be a stem the kosha knows, and vidyut must derive the
        word from it. Only the tenses without an augment are tried.
        """
        tails = self._tails()
        out: list[Analysis] = []
        seen: set[tuple] = set()
        for marker, sanadi, finals in (("Iy", Sanadi.kyac, ("a", "A", "i", "I")),
                                       ("Ay", Sanadi.kyaN, ("a", "A")),
                                       ("y", Sanadi.kyac, ("",))):
            start = 2
            while True:
                j = pada.find(marker, start)
                if j < 0:
                    break
                start = j + 1
                combos = tails.get(pada[j + len(marker):])
                if not combos:
                    continue
                body = pada[:j]
                if marker == "y" and (not body or body[-1] in VOWELS):
                    continue
                for final in finals:
                    base = body + final
                    if (base, str(sanadi)) in seen or not self._known_stem(base):
                        continue
                    seen.add((base, str(sanadi)))
                    try:
                        dhatu = Dhatu.nama(Pratipadika.basic(base), nama_sanadi=sanadi)
                    except Exception:
                        continue
                    for lakara, purusha, vacana, dp in combos:
                        word = Pada.Tinanta(dhatu=dhatu, prayoga=Prayoga.Kartari, lakara=lakara,
                                            purusha=purusha, vacana=vacana, dhatu_pada=dp)
                        try:
                            if not any(p.text == pada for p in self._fast.derive(word)):
                                continue
                        except Exception:
                            continue
                        out.append(self._nama_reading(pada, base, str(sanadi), body + marker,
                                                      word, lakara, purusha, vacana, dp))
        return out

    def _nama_reading(self, pada: str, base: str, sanadi: str, lemma: str, word, lakara,
                      purusha, vacana, dp) -> Analysis:
        tense = LAKARA[str(lakara)].key
        person = PURUSHA[str(purusha)].key
        number = VACANA[str(vacana)].key
        pada_type = "A" if dp == DhatuPada.Atmanepada else "P"
        secondary = ("denominative",)
        score = (-1.0 + _TENSE_PRIOR[tense] + _PERSON_PRIOR[person] + _NUMBER_PRIOR[number]
                 + _SECONDARY_PRIOR["denominative"])
        return Analysis(
            pada=pada, pos="verb", lemma=lemma, root=lemma, secondary=secondary, tense=tense,
            person=person, number=number, voice="active", pada_type=pada_type, score=score,
            label_en=verb_label_en(tense, person, number, "active", pada_type, secondary),
            label_sa=verb_label_sa(tense, person, number, "kartari", pada_type, secondary),
            raw=Derived("denominative", base, sanadi, word))

    def _taddhita_bases(self, body: str, key: str) -> list[str]:
        """Nominal stems the part of a word before a secondary suffix may stand for."""
        if key == "in":
            cands = [body + "a", body + "A"]
        else:
            cands = [body]
            if body.endswith("o"):
                cands.append(body[:-1] + "as")            # tejomaya, yaSovat
            if body.endswith(("ir", "ur")):
                cands.append(body[:-1] + "s")             # haviSmat (havir-)
            if body[-1] in "ai":
                cands.append(body + "n")                  # karmatva, avivekitA
            if body[-1] in "gdqb":
                cands.append(body[:-1] + {"g": "k", "d": "t", "q": "w", "b": "p"}[body[-1]])
            if body[-1] in "kg":
                cands.append(body[:-1] + "c")             # vAGmaya is rare; vAkpati
        out = []
        abstract = key in ("tva", "tA")
        for c in cands:
            if self._base_known(c, abstract):
                out.append(c)
            elif c[:1] == "a" and len(c) > 4 and self._base_known(
                    c[2:] if c[1] == "n" and c[2] in VOWELS else c[1:], abstract):
                out.append(c)                             # a-vivekin, a-prApti-tva
        return out

    def _base_known(self, base: str, abstract: bool) -> bool:
        """``base`` can carry a secondary suffix: a known stem, a compound of two, or
        (for -tva / -tA) an indeclinable whose final vowel stays (miTyA-tva).

        Cached, the negative answers included: the splitter asks for many strings.
        """
        key = (base, abstract)
        found = self._base_cache.get(key)
        if found is None:
            found = self._known_stem(base)
            if not found and abstract and base[-1] in VOWELS:
                found = self._indeclinable_base(base)
            if not found and abstract and self._shortened_base(base):
                found = True
            if not found and abstract and len(base) >= 6:
                # two known stems side by side, without sandhi (rAja-putra-tva); only for
                # the abstracts, as other suffixes would read compounds ending in -latA,
                # -vAsin as derivatives
                for j in range(3, len(base) - 2):
                    if self.is_stem(base[:j]) and self._known_stem(base[j:]):
                        found = True
                        break
            if len(self._base_cache) > 50000:
                self._base_cache.clear()
            self._base_cache[key] = found
        return found

    def _indeclinable_base(self, base: str) -> bool:
        """``base`` is an indeclinable the kosha lists (miTyA, sAkzAt)."""
        return self.is_stem(base) and any(
            a.lemma == base and a.stem is None and a.pos == "stem"
            for a in self.stem_analyses(base))

    def _shortened_base(self, base: str) -> Optional[str]:
        """The indeclinable in a long vowel that ``base`` spells with the vowel shortened
        before -tva / -tA (miTya-tva for miTyA-tva, an attested spelling), or None."""
        if len(base) < 4 or base[-1] not in "aiu" or self._known_stem(base):
            return None
        long = base[:-1] + {"a": "A", "i": "I", "u": "U"}[base[-1]]
        return long if self._indeclinable_base(long) else None

    def _taddhita(self, pada: str) -> list[Analysis]:
        """A secondary derivative of a known stem that the kosha does not list.

        -tva, -tA, -tara, -tama, -vat, -mat, -maya, -in are confirmed by
        deriving the word with vidyut (``guhyatamam``, ``AScaryavat``,
        ``avivekitA``, ``tejomayI``); -tas and -Sas make indeclinables
        (``Darmatas``, ``kramaSas``) and need only a known stem before them.
        """
        out: list[Analysis] = []
        seen: set[tuple] = set()
        if len(pada) < 5:
            return out
        tails = _taddhita_tails(self._fast)
        for key, info in TADDHITA_INFO.items():
            if info.pos == "indeclinable":
                suffix = info.stem
                if pada.endswith(suffix) and len(pada) > len(suffix) + 2:
                    bases = self._taddhita_bases(pada[:-len(suffix)], key)
                    if bases:
                        out.append(Analysis(
                            pada=pada, pos="indeclinable", lemma=pada,
                            # the corpus has -vat "like" (3,600 times as vat) far more than
                            # the nom. / acc. n. of the adjective in -vat: vati leads them
                            score=-1.2 + _TADDHITA_PRIOR + (_VATI_LIFT if key == "vati" else 0.0),
                            label_en=f"indeclinable, {info.en}",
                            label_sa=iast(f"{info.name} avyaya"),
                            raw=Derived("taddhita", bases[0], key, None,
                                        len(pada) - len(suffix))))
                continue
            probe = {"vat": "v", "mat": "m", "in": "", "tA": "t"}.get(key, key[:2])
            # what follows the base is the suffix and an ending: a few letters at most
            for i in range(max(2, len(pada) - len(key) - 7), len(pada) - 1):
                if key == "in":
                    if pada[i] not in "iI":
                        continue
                elif not pada.startswith(probe, i):
                    continue
                if pada[i:] not in tails[key]:
                    continue                    # not an ending of the derived stem
                body = pada[:i]
                for base in self._taddhita_bases(body, key):
                    if (base, key) in seen:
                        continue
                    seen.add((base, key))
                    out.extend(self._taddhita_readings(pada, base, key, i))
        return out

    def _taddhita_table(self, base: str, key: str, pada: str) -> tuple[str, dict]:
        """The stem a secondary suffix makes from ``base`` and its declension, cached.

        Returns (derived stem, {word: [(gender, case, number, Pada)]}). The
        declension is only built once a word that begins like the stem asks for it.
        """
        cache_key = (base, key)
        found = self._taddhita_cache.get(cache_key)
        if found is None:
            info = TADDHITA_INFO[key]
            try:
                stem = Pratipadika.taddhitanta(Pratipadika.basic(base),
                                               getattr(Taddhita, info.name))
                derived = [p.text for p in self._fast.derive(stem)
                           if p.text.endswith(info.stem)]
            except Exception:
                stem, derived = None, []
            found = [derived[0] if derived else "", None, stem]
            if len(self._taddhita_cache) > 5000:
                self._taddhita_cache.clear()
            self._taddhita_cache[cache_key] = found
        lemma, table, stem = found
        if not lemma or not pada.startswith(lemma[:-2]):
            return lemma, {}
        if table is None:
            table = {}
            # vidyut declines the stem in -tA (tal) wrongly (ins. sg. -tAyA); its forms are
            # those of any feminine in -A (A. 4.1.4), taken here from the a-stem's feminine
            declined = Pratipadika.basic(lemma[:-1] + "a") if key == "tA" else stem
            for gender in TADDHITA_INFO[key].genders:
                for case, vib in _VVIBHAKTI.items():
                    for number, vac in _VVACANA.items():
                        word = Pada.Subanta(pratipadika=declined, linga=_VLINGA[gender],
                                            vibhakti=vib, vacana=vac)
                        try:
                            texts = {p.text for p in self._fast.derive(word)}
                        except Exception:
                            continue
                        for text in texts:
                            table.setdefault(text, []).append((gender, case, number, word))
            found[1] = table
        return lemma, table

    def _taddhita_readings(self, pada: str, base: str, key: str, cut: int) -> list[Analysis]:
        info = TADDHITA_INFO[key]
        lemma, table = self._taddhita_table(base, key, pada)
        out = []
        found = table.get(pada, ())
        compound = False
        if found and key in ("tva", "tA") and not self._known_stem(base):
            body = base[2:] if base[:2] == "an" and base[2:3] in VOWELS else base[1:]
            compound = not (base[:1] == "a" and self._known_stem(body)) and not any(
                a.lemma == base and a.stem is None for a in self.stem_analyses(base))
        variant = ""
        if found and key in ("tva", "tA"):
            core = base[2:] if base[:2] == "an" and base[2:3] in VOWELS else (
                base[1:] if base[:1] == "a" and not self._known_stem(base) else base)
            long = self._shortened_base(core)
            if long:
                compound = False
                variant = f", from {iast(long)} (final vowel shortened before the suffix)"
        for gender, case, number, word in found:
            score = -1.0 + _TADDHITA_PRIOR + _CASE_PRIOR[case] + _NUMBER_PRIOR[number]
            if compound:
                # rAjaputra-tva: the splitter should rather cut rAja + putratva
                score += _COMPOUND_BASE_PRIOR
            out.append(Analysis(
                pada=pada, pos="nominal", lemma=lemma, stem=lemma, gender=gender,
                case=case, number=number, score=score,
                label_en=f"{nominal_label_en(case, number, gender)}, {info.en}{variant}",
                label_sa=f"{iast(info.name)}-anta {nominal_label_sa(case, number, gender)}",
                raw=Derived("taddhita", base, key, word, cut)))
        return out

    def _read_tinanta(self, entry, pada: str, order: int, readings: dict) -> None:
        dhatu_entry = entry.dhatu_entry
        info = self.root_info(dhatu_entry)
        if info.prefixes and not _initial_fits(pada, info.prefixes[0]):
            return
        tense = LAKARA[str(entry.lakara)]
        person = PURUSHA[str(entry.purusha)].key
        number = VACANA[str(entry.vacana)].key
        prayoga = PRAYOGA[str(entry.prayoga)]
        voice = prayoga.key
        key = ("T", info.ident, info.prefixes, info.secondary, tense.key, person, number, voice)
        if key in readings:
            return
        pada_type = "A" if voice == "passive" else self._pada_type(entry, dhatu_entry.dhatu, pada)
        score = (-1.0 + _TENSE_PRIOR[tense.key] + _PERSON_PRIOR[person] + _NUMBER_PRIOR[number]
                 + (0.0 if voice != "passive" else -0.3 if tense.key in _PRESENT_SYSTEM else -1.0)
                 + info.prior
                 + (_COMMON_VERB if info.common else 0.0)
                 + sum(_SECONDARY_PRIOR[s] for s in info.secondary))
        a = Analysis(
            pada=pada, pos="verb", lemma=self._pick_lemma(info, pada), root=info.root,
            root_upadesha=info.upadesha, gana=info.gana, prefixes=info.prefixes,
            secondary=info.secondary, tense=tense.key, person=person, number=number,
            voice=voice, pada_type=pada_type, score=score,
            label_en=verb_label_en(tense.key, person, number, voice, pada_type, info.secondary),
            label_sa=verb_label_sa(tense.key, person, number, prayoga.sa, pada_type,
                                   info.secondary),
            raw=entry,
        )
        reading = _Reading(a, "T", key, order)
        reading.usage = info.usage
        readings[key] = reading

    def _read_basic(self, entry, pe, pada: str, order: int, readings: dict) -> None:
        prati = pe.pratipadika
        stem = prati.text
        if prati.is_avyaya:
            key = ("I", stem)
            if key in readings:
                return
            score = 0.0 if stem in _CORE_PARTICLES else -1.2
            a = Analysis(pada=pada, pos="indeclinable", lemma=stem, score=score,
                         label_en="indeclinable", label_sa="avyaya", raw=entry)
            readings[key] = _Reading(a, "I", key, order)
            return
        gender: Optional[str] = LINGA[str(entry.linga)].key
        case = VIBHAKTI[str(entry.vibhakti)].key
        number = VACANA[str(entry.vacana)].key
        if stem in _GENDERLESS:
            gender = None
        if stem in NUMERALS or stem in _PLURAL_ONLY:
            # the kosha declines these in all three numbers
            if number != ("du" if stem == "dvi" else "pl"):
                return
        if gender == "n" and stem[-1:] in "AIUF" and stem not in PRONOUNS:
            # A neuter stem never ends in a long vowel (A. 1.2.47 hrasvo napuMsake
            # prAtipadikasya). Where the kosha's "neuter" row of such a stem is the
            # feminine form (DfzwatayA), it is read as the feminine; where it is no
            # form at all (tarkayAm, cintayAm) it is dropped.
            if not self._is_feminine_form(prati, pada, entry):
                return
            gender = "f"
        key = ("B", stem, gender, case, number)
        if key in readings:
            return
        closed = stem in _CORE_PRONOUNS or stem in NUMERALS
        score = (0.0 if closed else -1.0) + _CASE_PRIOR[case]
        if stem not in NUMERALS and stem not in _PLURAL_ONLY:
            score += _NUMBER_PRIOR[number]
        if not closed and len(stem) <= 2 and stem not in _SHORT_STEMS:
            score += -4.0 if len(stem) == 1 else -2.5
        if gender is None and pada in _ENCLITICS:
            score -= 0.2
        if stem in _COMMON_S_STEMS and gender == "n":
            score += _COMMON_NOUN
        elif stem in _S_STEM_BYFORMS:
            score += _BYFORM
        if not closed and stem not in PRONOUNS and self._lemma_count(stem) < _UNUSED_COUNT:
            score += _UNUSED_STEM
        a = Analysis(pada=pada, pos="nominal", lemma=stem, stem=stem, gender=gender, case=case,
                     number=number, score=score,
                     label_en=nominal_label_en(case, number, gender),
                     label_sa=nominal_label_sa(case, number, gender), raw=entry)
        reading = _Reading(a, "B", key, order)
        if stem not in PRONOUNS and stem not in NUMERALS:
            reading.lingas = _LINGA_OVERRIDE.get(stem) or tuple(
                LINGA[str(x)].key for x in pe.lingas)
            i = _common_prefix(stem, pada)
            # an old spelling with a doubled consonant (karttavya) listed beside the usual one
            reading.variant = 0 < i < len(stem) and stem[i] == stem[i - 1] and stem[i] not in VOWELS
        readings[key] = reading

    def _read_krdanta(self, entry, pe, pada: str, order: int, readings: dict) -> None:
        info = self.root_info(pe.dhatu_entry)
        if info.prefixes and not _initial_fits(pada, info.prefixes[0]):
            return
        krt = pe.krt.name
        kinfo = KRT_INFO[krt]
        secondary_prior = sum(_SECONDARY_PRIOR[s] for s in info.secondary)
        common = dict(
            pada=pada, lemma=self._pick_lemma(info, pada), root=info.root,
            root_upadesha=info.upadesha, gana=info.gana, prefixes=info.prefixes,
            secondary=info.secondary, raw=entry,
        )
        suffix_sa = secondary_label_sa(info.secondary)
        if entry.is_avyaya or kinfo.pos in ("absolutive", "infinitive"):
            if krt == "ktvA" and info.prefixes and pada.endswith("ya"):
                krt = "lyap"
            key = ("A", info.ident, info.prefixes, info.secondary, krt)
            if key in readings:
                return
            if kinfo.pos == "absolutive":
                label_en = "absolutive in " + ("-ya" if krt == "lyap" else "-tvā")
                label_sa = iast("lyabanta avyaya" if krt == "lyap" else "ktvAnta avyaya")
            elif kinfo.pos == "infinitive":
                label_en, label_sa = "infinitive", iast("tumunanta avyaya")
            else:
                label_en, label_sa = kinfo.en, iast(krt + " avyaya")
            if info.secondary:
                label_en += ", " + " ".join(info.secondary)
                label_sa += " " + suffix_sa
            a = Analysis(pos=kinfo.pos if kinfo.pos != "nominal" else "indeclinable", krt=krt,
                         score=-0.5 + KRT_INFO[krt].prior + info.prior + secondary_prior,
                         label_en=label_en, label_sa=label_sa, **common)
            reading = _Reading(a, "A", key, order)
            reading.usage = info.usage
            readings[key] = reading
            return
        tense = LAKARA[str(pe.lakara)].key if pe.lakara is not None else None
        voice = PRAYOGA[str(pe.prayoga)].key if pe.prayoga is not None else None
        if krt == "cAnaS":
            # -Ana "habit, age, ability" (3.2.129) makes the same words as the present
            # middle participle; a text means the participle (caramARa, also from a root
            # that is parasmaipada in grammar), so it is read as one
            krt, tense, voice = "SAnac", "lat", "active"
        krt_class = KRT_ALIAS.get(krt, krt)
        gender = LINGA[str(entry.linga)].key
        case = VIBHAKTI[str(entry.vibhakti)].key
        number = VACANA[str(entry.vacana)].key
        stems = self.krdanta_stems(pe, info, krt, tense, voice)
        stem = max(stems, key=lambda s: _common_prefix(s, pada)) if stems else None
        key = ("K", info.ident, info.prefixes, info.secondary, krt_class, tense, voice, stem,
               gender, case, number)
        old = readings.get(key)
        if old is not None and old.krt_prior >= kinfo.prior:
            return
        score = (-1.0 + kinfo.prior + _CASE_PRIOR[case] + _NUMBER_PRIOR[number] + info.prior
                 + secondary_prior + (-1.5 if tense == "lrt" else 0.0)
                 + (-0.3 if voice == "passive" else 0.0))
        name = krt_label(krt, tense, voice)
        label_en = f"{nominal_label_en(case, number, gender)}, {name}"
        label_sa = f"{iast(krt)} {nominal_label_sa(case, number, gender)}"
        if info.secondary:
            label_en += ", " + " ".join(info.secondary)
            label_sa += " " + suffix_sa
        a = Analysis(pos=kinfo.pos, stem=stem, krt=krt,
                     tense=tense if krt_class in ("Satf", "SAnac", "kvasu", "kAnac") else None,
                     voice=voice, gender=gender, case=case, number=number, score=score,
                     label_en=label_en, label_sa=label_sa, **common)
        reading = _Reading(a, "K", key, old.order if old is not None else order)
        reading.krt_class = krt_class
        reading.krt_prior = kinfo.prior
        reading.usage = info.usage
        readings[key] = reading

    def _lemma_count(self, stem: str) -> int:
        """How often the corpus uses ``stem`` as a lemma (`sktwords.freq`); large if unknown."""
        if self._lemma_counts is None:
            try:
                from .freq import get_freq
                freq = get_freq(self._data_dir)
                freq.lemma_count("deva")
                self._lemma_counts = freq.lemma_count
            except Exception:          # tables missing: no penalty for anybody
                self._lemma_counts = lambda stem: _UNUSED_COUNT
        return self._lemma_counts(stem)

    def _listed_lingas(self, stem: str) -> tuple[str, ...]:
        """Genders of a consonant stem the kosha lists as an underived noun, else ()."""
        found = self._lingas.get(stem)
        if found is None:
            found = ()
            for entry in self.kosha.get(stem + "A"):
                pe = None if isinstance(entry, _Tinanta) else entry.pratipadika_entry
                if isinstance(pe, _Basic) and pe.pratipadika.text == stem:
                    found = _LINGA_OVERRIDE.get(stem) or tuple(
                        LINGA[str(x)].key for x in pe.lingas)
                    break
            self._lingas[stem] = found
        return found

    # --- pruning ---------------------------------------------------------------------------

    def _prune(self, readings: list[_Reading], full: bool, pada: str = "") -> list[_Reading]:
        if len(readings) < 2:
            return readings
        dropped: set[int] = set()

        # Nominal readings of a word that is overwhelmingly a verb form, a particle or a
        # pronoun form (dadAti, iti, aham as "aha").
        if pada and self._closed_reading(readings):
            for r in readings:
                if self._artefact(r, pada):
                    dropped.add(id(r))

        # Genders the stem is not recorded with.
        by_stem: dict[str, list[_Reading]] = {}
        for r in readings:
            if r.kind == "B":
                by_stem.setdefault(_nasal_neutral(r.a.stem), []).append(r)
        for group in by_stem.values():
            lingas = next((r.lingas for r in group if r.lingas), ())
            if not lingas:
                continue
            recorded = {(r.a.case, r.a.number) for r in group
                        if r.a.gender in lingas or r.a.gender in r.lingas}
            for r in group:
                if r.a.gender in lingas or r.a.gender in r.lingas:
                    continue
                if (r.a.gender == "n" and "m" in lingas and r.a.stem.endswith("a")
                        and (r.a.case, r.a.number) not in recorded):
                    # many neuters and adjectives are recorded as masculine only (suKa, mitra)
                    r.a.score += _UNRECORDED_NEUTER
                    continue
                r.a.score += -2.5 if "f" in (r.a.gender, *lingas) else -1.5
                if recorded:
                    dropped.add(id(r))

        # A feminine listed in its own right (senA) beside the feminine of an a-stem (sena),
        # and beside the feminine of a participle (hatA beside hata).
        feminines = {(r.a.stem, r.a.case, r.a.number) for r in readings
                     if r.a.gender == "f" and r.a.stem and r.kind == "B"}
        participles: dict[tuple, list[_Reading]] = {}
        for r in readings:
            if r.a.gender == "f" and r.kind == "K" and r.krt_class in _SUPERSEDES_BASIC:
                participles.setdefault((r.a.stem, r.a.case, r.a.number), []).append(r)
        for r in readings:
            if r.kind != "B" or r.a.gender != "f" or r.a.stem in PRONOUNS:
                continue
            stem, rest = r.a.stem, (r.a.case, r.a.number)
            if stem.endswith("a") and ((stem[:-1] + "A", *rest) in feminines
                                       or (stem[:-1] + "I", *rest) in feminines):
                dropped.add(id(r))
            elif stem.endswith("A") and (stem[:-1] + "a", *rest) in participles:
                lift = self._lexical_lift(stem)
                if stem in self.lexicalised and self._lexical_odds(stem) > _LEXICAL_FLOOR:
                    # a feminine noun in its own right (sutA "daughter", muktA "pearl")
                    group = participles[(stem[:-1] + "a", *rest)]
                    scores = _rank_lexical(r.a.score, [k.a.score for k in group], lift, any(
                        k.a.root in _COMMON_ROOTS for k in group))
                    r.a.score = scores[0]
                    for k, score in zip(group, scores[1:]):
                        k.a.score = score
                else:
                    dropped.add(id(r))

        # Root nouns: the ones that are words on their own are read as plain nouns.
        zero = [r for r in readings
                if r.kind == "K" and r.a.stem and KRT_INFO[r.a.krt].prior <= -5.5
                and not r.a.secondary and r.a.stem[-1] not in VOWELS]
        if zero:
            stems = {r.a.stem for r in zero}
            plain = set()
            for r in readings:
                if r.kind == "B" and r.a.stem in stems:
                    plain.add(r.a.stem)
                    if r.a.stem not in _ROOT_NOUNS and r.a.stem not in PRONOUNS:
                        r.a.score += _ROOT_NOUN
            for r in zero:
                stem = r.a.stem
                lingas = () if stem in plain else self._listed_lingas(stem)
                if not lingas:
                    continue
                if r.a.gender in lingas:
                    r.a.score = (-1.0 + _CASE_PRIOR[r.a.case] + _NUMBER_PRIOR[r.a.number]
                                 + (0.0 if stem in _ROOT_NOUNS else _ROOT_NOUN))
                    r.listed = True
                else:
                    dropped.add(id(r))

        # Derivatives whose stem is also an underived entry.
        basic = {(_nasal_neutral(r.a.stem), *r.features): r for r in readings
                 if r.kind == "B" and id(r) not in dropped}
        superseded: dict[int, tuple[_Reading, list[_Reading]]] = {}
        lexical: dict[int, tuple[_Reading, list[_Reading]]] = {}
        misgendered: list[_Reading] = []
        for r in readings:
            if r.kind != "K" or r.a.stem is None:
                continue
            nominal = KRT_INFO[r.a.krt].pos == "nominal"
            stem = _nasal_neutral(r.a.stem)
            twin = basic.get((stem, *r.features))
            if (twin is not None and not nominal and twin.a.stem in self.lexicalised
                    and self._lexical_odds(twin.a.stem) > _LEXICAL_FLOOR):
                # a noun in its own right (yuddha "battle"): both readings stay
                lexical.setdefault(id(twin), (twin, []))[1].append(r)
            elif nominal and _KRT_GENDER.get(r.a.krt, r.a.gender) != r.a.gender:
                # action nouns have one gender; the kosha declines them in all three
                r.a.score -= 1.5
                misgendered.append(r)
            elif twin is None:
                if nominal and stem in by_stem:
                    # a gender the listed noun does not have
                    r.a.score -= 2.5
                    dropped.add(id(r))
            elif (r.krt_class in _SUPERSEDES_BASIC and twin.a.stem not in PRONOUNS
                  and r.a.root in _COMMON_ROOTS):
                superseded.setdefault(id(twin), (twin, []))[1].append(r)
            elif nominal:
                r.a.score += _SHADOWED
        for twin, group in superseded.values():
            lift = twin.a.score - max(r.a.score for r in group)
            if lift > 0:
                for r in group:
                    r.a.score += lift
            dropped.add(id(twin))
        for twin, group in lexical.values():
            scores = _rank_lexical(twin.a.score, [r.a.score for r in group],
                                   self._lexical_lift(twin.a.stem), any(
                                       r.krt_class in _SUPERSEDES_BASIC
                                       and r.a.root in _COMMON_ROOTS for r in group))
            twin.a.score = scores[0]
            for r, score in zip(group, scores[1:]):
                r.a.score = score
        if len(misgendered) < len(readings) - len(dropped):
            dropped.update(id(r) for r in misgendered)

        # Forms a defective root borrows, beside the same form under the lending root.
        def shape(r: _Reading, root: str, gana: Optional[int]) -> tuple:
            a = r.a
            return (r.kind, root, gana, a.prefixes, a.secondary, a.krt, a.stem, a.tense,
                    a.person, a.number, a.voice, *r.features)

        verbal = {shape(r, r.a.root, r.a.gana) for r in readings if r.kind in "KTA"}
        for r in readings:
            lender = _SUPPLETIVE.get((r.a.root, r.a.gana)) if r.kind in "KTA" else None
            if lender is not None and shape(r, *lender) in verbal:
                dropped.add(id(r))

        # Readings that differ only in the suffix or the derived stem assumed.
        best: dict[tuple, _Reading] = {}
        for r in readings:
            if id(r) in dropped or r.kind not in "KTA":
                continue
            a = r.a
            if r.kind == "K":
                same = ("K", a.root, a.gana, a.prefixes, a.stem, a.tense, a.voice, *r.features)
            elif r.kind == "T":
                same = ("T", r.key[1], a.prefixes, a.tense, a.person, a.number, a.voice)
            else:
                same = ("A", r.key[1], a.prefixes, a.krt)
            old = best.get(same)
            if old is None:
                best[same] = r
            elif r.kind != "K" and len(a.secondary) == len(old.a.secondary):
                continue
            elif (a.score, -r.order) > (old.a.score, -old.order):
                dropped.add(id(old))
                best[same] = r
            else:
                dropped.add(id(r))

        # Indeclinables the kosha also has as an absolutive, or as a case form of a noun
        # (kAle, nAmnA).
        absolutive = any(r.kind == "A" for r in readings)
        oblique = any(r.kind == "B" and id(r) not in dropped
                      and r.a.case not in ("nom", "acc", "voc") for r in readings)
        for r in readings:
            if r.kind == "I" and r.a.score < 0.0:
                if absolutive:
                    dropped.add(id(r))
                elif oblique:
                    r.a.score += _FROZEN

        # Zero-suffix root nouns, Vedic forms and spelling variants beside anything better.
        if any(id(r) not in dropped and not _is_exotic(r) for r in readings):
            for r in readings:
                if _is_exotic(r):
                    dropped.add(id(r))

        if full:
            for r in readings:
                if id(r) in dropped:
                    r.a.score = min(r.a.score, -6.0) - 1.0
            return readings
        kept = [r for r in readings if id(r) not in dropped]
        floor = max(r.a.score for r in kept) - _MARGIN
        return [r for r in kept if r.a.score >= floor]

    def _form_count(self, form: str) -> int:
        """How often the corpus has ``form`` as a word (`sktwords.freq`); 0 if unknown."""
        if self._form_counts is None:
            try:
                from .freq import get_freq
                freq = get_freq(self._data_dir)
                freq.form_count("ca")
                self._form_counts = freq.form_count
            except Exception:          # tables missing: nothing is an artefact
                self._form_counts = lambda form: 0
        return self._form_counts(form)

    @staticmethod
    def _closed_reading(readings: Iterable[_Reading]) -> bool:
        """True if one reading is a finite verb, a common particle or a pronoun form."""
        return any(r.kind == "T" or (r.kind == "I" and r.a.lemma in _CORE_PARTICLES)
                   or (r.kind == "B" and r.a.stem in _CORE_PRONOUNS) for r in readings)

    def _artefact(self, r: _Reading, word: str) -> bool:
        """A nominal reading of ``word`` that the corpus all but never has (see `_prune`).

        The kosha lists stems that are really inflected words or particles
        (dadAti, asti, iti, eva) and root nouns in -a that shadow a pronoun
        form (aha for aham). Such a reading is an artefact when the corpus uses
        its stem as a nominal lemma less than `_ARTEFACT_RATIO` times as often as
        it has ``word`` itself; real homographs (kara, Bava, jaya, agre) stay.
        """
        if r.kind == "B":
            stem = r.a.stem
        elif r.kind == "K" and KRT_INFO[r.a.krt].pos == "nominal":
            stem = r.a.stem
        else:
            return False
        if not stem or stem in PRONOUNS or stem in NUMERALS:
            return False
        seen = self._form_count(word)
        if seen < _ARTEFACT_MIN_FORM:
            return False
        return self._nominal_count(stem) < _ARTEFACT_RATIO * seen

    def _nominal_count(self, stem: str) -> int:
        """Uses of ``stem`` as a nominal lemma in the corpus; large if the tables are missing."""
        if self._nominal_counts is None:
            try:
                from .freq import get_freq
                freq = get_freq(self._data_dir)
                freq.lemma_count("deva", "nominal")
                self._nominal_counts = lambda s: freq.lemma_count(s, "nominal")
            except Exception:
                self._nominal_counts = lambda s: 10 ** 9
        return self._nominal_counts(stem)

    def _closed_word(self, form: str) -> bool:
        """True if the corpus has ``form`` often as a word, with a finite-verb, particle
        or pronoun reading (dadAti, asti, iti, aham)."""
        found = self._artefact_stems.get(form)
        if found is None:
            found = (self._form_count(form) >= _ARTEFACT_MIN_FORM
                     and self._closed_reading(self._word_readings(form)))
            self._artefact_stems[form] = found
        return found

    def _artefact_stem(self, form: str, stem: str) -> bool:
        """True if the compound-member reading of ``form`` with nominal stem ``stem`` is an
        artefact of the kosha, by the measure of `_artefact`.

        `stem_analyses` drops such readings, and `is_stem` rejects ``form``
        unless another reading remains (iti and asti keep their indeclinable).
        """
        return (self._closed_word(form)
                and self._nominal_count(stem) < _ARTEFACT_RATIO * self._form_count(form)
                and self._member_count(form) < _ARTEFACT_MIN_MEMBER)

    def _member_count(self, form: str) -> int:
        """How often the corpus has ``form`` as a non-final compound member; large if unknown."""
        if self._member_counts is None:
            try:
                from .freq import get_freq
                freq = get_freq(self._data_dir)
                freq.stem_count("deva")
                self._member_counts = freq.stem_count
            except Exception:
                self._member_counts = lambda form: 10 ** 9
        return self._member_counts(form)

    def _word_readings(self, pada: str) -> list[_Reading]:
        """The kosha's readings of ``pada`` before pruning, for `_artefact_stem`."""
        readings: dict[tuple, _Reading] = {}
        for order, entry in enumerate(self.kosha.get(pada)):
            try:
                if isinstance(entry, _Tinanta):
                    self._read_tinanta(entry, pada, order, readings)
                elif isinstance(entry.pratipadika_entry, _Basic):
                    self._read_basic(entry, entry.pratipadika_entry, pada, order, readings)
            except (KeyError, ValueError):
                continue
        self._supplement(pada, readings, 0)
        return list(readings.values())

    def _lexical_lift(self, stem: str) -> float:
        """How much likelier the noun reading of a lexicalised kṛdanta stem is than the other.

        The log of (uses of the stem as a nominal lemma) over (the remaining
        uses of its forms), from `lexicalised`, within +-`_LEXICAL_RANGE`; 0 for
        other stems. yuddha comes out well above the participle of yudh, mata
        "opinion" below the participle of man.
        """
        return max(-_LEXICAL_RANGE, min(_LEXICAL_RANGE, self._lexical_odds(stem)))

    def _lexical_odds(self, stem: str) -> float:
        """Unbounded log odds of `_lexical_lift`; -inf for a stem not in `lexicalised`."""
        found = self.lexicalised.get(stem)
        if found is None:
            return -math.inf
        noun, mass = found
        return math.log((noun + 1) / (max(mass - noun, 0) + 1))

    # --- compound members --------------------------------------------------------------------

    def is_stem(self, stem: str) -> bool:
        """True if ``stem`` can stand as a non-final member of a compound.

        The stem is given in its compound form: ``rAja`` for ``rAjan``,
        ``yogi`` for ``yogin``, ``vAk`` for ``vAc``, ``mahA`` for ``mahat``.
        A final voiced stop, visarga or anusvara is accepted for the pada
        form (``tad`` / ``tat``, ``manaH`` / ``manas``). Other spellings
        (`spelling_variants`: saNgrAma for the kosha's saMgrAma, patra for
        pattra) are not: the splitter tries those itself; `stem_analyses`
        does read them.

        A string the corpus has often as a verb form, a particle or a
        pronoun form, whose stem readings are artefacts of the kosha
        (dadAti, aha for aham; see `Morph._artefact`), is rejected unless an
        indeclinable reading remains (iti, asti).
        """
        stems = self.stems
        for form in _stem_forms(stem):
            if form in _EXTRA_STEMS:
                return True
            if form in stems:
                return not self._closed_word(form) or bool(self.stem_analyses(stem))
        return False

    def stem_analyses(self, stem: str) -> list[Analysis]:
        """Readings of a bare stem standing as a non-final compound member, best first."""
        key = (stem, "stem")
        cached = self._cache.get(key)
        if cached is None:
            found: dict[tuple, Analysis] = {}
            for form in _stem_forms(stem):
                self._stem_readings(form, found)
            for variant in spelling_variants(stem):
                for form in _stem_forms(variant):
                    self._stem_readings(form, found)
            for slot in [k for k, a in found.items() if a.stem is not None and (
                    a.krt is None or KRT_INFO[a.krt].pos == "nominal")]:
                a = found[slot]
                if (a.stem not in PRONOUNS and a.stem not in NUMERALS
                        and self._artefact_stem(a.pada, a.stem)):
                    del found[slot]
            cached = tuple(sorted(found.values(), key=lambda a: -a.score))
            self._cache[key] = cached
            if len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)
        return [replace(a, glosses=[], morphemes=[]) for a in cached]

    def _stem_readings(self, form: str, found: dict) -> None:
        extra = _EXTRA_STEMS.get(form)
        if extra is not None:
            stem, avy, score = extra
            found[("I" if avy else "B", stem)] = Analysis(
                pada=form, pos="stem", lemma=stem, stem=None if avy else stem, score=score,
                label_en="compound member" + (", indeclinable" if avy else ""),
                label_sa=iast("pUrvapada"))
        basics: set[str] = set()
        derived: dict[str, list[tuple[tuple, Analysis, str]]] = {}
        for pe in self.stems.get(form):
            if isinstance(pe, _Basic):
                prati = pe.pratipadika
                stem = prati.text
                if prati.is_avyaya:
                    if ("I", stem) not in found:
                        found[("I", stem)] = Analysis(
                            pada=form, pos="stem", lemma=stem,
                            score=-0.5 if stem in _COMPOUND_PARTICLES else -2.0,
                            label_en="compound member, indeclinable",
                            label_sa=iast("pUrvapada"), raw=pe)
                    continue
                basics.add(stem)
                if ("B", stem) in found:
                    continue
                closed = stem in _CORE_PRONOUNS or stem in NUMERALS
                score = 0.0 if closed else -1.0
                if not closed and len(stem) <= 2 and stem not in _SHORT_STEMS:
                    score += -4.0 if len(stem) == 1 else -2.5
                found[("B", stem)] = Analysis(
                    pada=form, pos="stem", lemma=stem, stem=stem, score=score,
                    label_en="compound member", label_sa=iast("pUrvapada"), raw=pe)
                continue
            info = self.root_info(pe.dhatu_entry)
            krt = pe.krt.name
            kinfo = KRT_INFO[krt]
            stem = form + "n" if krt in _IN_KRTS else form
            passive = pe.prayoga is not None and str(pe.prayoga) != "kartari"
            key = ("K", info.root, info.gana, info.prefixes, stem, passive)
            lender = _SUPPLETIVE.get((info.root, info.gana))
            if lender is not None and ("K", *lender, *key[3:]) in found:
                continue
            borrower = _LENDERS.get((info.root, info.gana))
            if borrower is not None:
                found.pop(("K", *borrower, *key[3:]), None)
            score = (-1.0 + kinfo.prior + info.prior + (-0.3 if passive else 0.0)
                     + sum(_SECONDARY_PRIOR[x] for x in info.secondary))
            old = found.get(key)
            if old is not None and old.score >= score:
                continue
            tense = "lat" if krt in ("Satf", "SAnac") else None
            voice = ("passive" if passive else "active") if tense else None
            label_en = "compound member, " + krt_label(krt, tense, voice)
            if info.secondary:
                label_en += ", " + " ".join(info.secondary)
            a = Analysis(
                pada=form, pos="stem", lemma=self._pick_lemma(info, form), stem=stem,
                root=info.root, root_upadesha=info.upadesha, gana=info.gana,
                prefixes=info.prefixes, secondary=info.secondary, krt=krt, tense=tense,
                voice=voice, score=score, label_en=label_en,
                label_sa=iast(krt + " pUrvapada"), raw=pe)
            found[key] = a
            derived.setdefault(stem, []).append((key, a, KRT_ALIAS.get(krt, krt)))
        # the same interplay of listed stems and derivatives as for inflected words
        for stem, group in derived.items():
            group = [item for item in group if found.get(item[0]) is item[1]]
            if stem not in basics or not group:
                continue
            twin = found.get(("B", stem))
            verbal = [a for _, a, _ in group if KRT_INFO[a.krt].pos != "nominal"]
            if (twin is not None and verbal and stem in self.lexicalised
                    and self._lexical_odds(stem) > _LEXICAL_FLOOR):
                # a noun in its own right (yuddha "battle"): both readings stay
                scores = _rank_lexical(twin.score, [a.score for a in verbal],
                                       self._lexical_lift(stem), any(
                                           krt_class in _SUPERSEDES_BASIC
                                           and a.root in _COMMON_ROOTS
                                           for _, a, krt_class in group))
                twin.score = scores[0]
                for a, score in zip(verbal, scores[1:]):
                    a.score = score
                for _, a, krt_class in group:
                    if KRT_INFO[a.krt].pos == "nominal":
                        a.score += _SHADOWED
                continue
            lifted = [a for _, a, krt_class in group
                      if krt_class in _SUPERSEDES_BASIC and a.root in _COMMON_ROOTS]
            if lifted and twin is not None and stem not in PRONOUNS:
                lift = twin.score - max(a.score for a in lifted)
                if lift > 0:
                    for a in lifted:
                        a.score += lift
                del found[("B", stem)]
            for _, a, krt_class in group:
                if krt_class not in _SUPERSEDES_BASIC and KRT_INFO[a.krt].pos == "nominal":
                    a.score += _SHADOWED


# --- helpers ---------------------------------------------------------------------------------


def _root_text(aupadeshika: str, gana: str, clean: str) -> str:
    """The bare root as a dictionary cites it, from vidyut's clean text where that is one."""
    if aupadeshika in _ROOT_OVERRIDE:
        return _ROOT_OVERRIDE[aupadeshika]
    if aupadeshika == "kamu~\\":
        return "kam"
    if gana == "curAdi":
        return bare_root(aupadeshika, adanta=True) or clean
    if clean.endswith("a"):
        return bare_root(aupadeshika)
    return clean


_PAUSA_VOICED = {"t": "d", "k": "g", "w": "q", "p": "b"}
_VLINGA = {"m": VLinga.Pum, "f": VLinga.Stri, "n": VLinga.Napumsaka}
_VVIBHAKTI = {"nom": VVibhakti.Prathama, "acc": VVibhakti.Dvitiya, "ins": VVibhakti.Trtiya,
              "dat": VVibhakti.Caturthi, "abl": VVibhakti.Panchami, "gen": VVibhakti.Sasthi,
              "loc": VVibhakti.Saptami, "voc": VVibhakti.Sambodhana}
_VVACANA = {"sg": Vacana.Eka, "du": Vacana.Dvi, "pl": Vacana.Bahu}


def _rank_lexical(noun: float, verbal: list[float], lift: float,
                  lift_verbal: bool = False) -> list[float]:
    """Scores of a lexicalised noun and of the kṛdanta readings of the same form.

    The better of the two uses keeps the best score either had; the other is
    put at least ``|lift|`` below it, each kṛdanta reading keeping its distance
    from the best of them. With ``lift_verbal`` the kṛdanta readings are first
    raised to the noun's score, as a participle of an everyday root that the
    kosha also lists is (`_SUPERSEDES_BASIC`).
    """
    best = max(verbal)
    if lift_verbal and noun > best:
        verbal = [v + noun - best for v in verbal]
        best = noun
    top = max(best, noun)
    if lift >= 0:
        return [top] + [min(v, v - best + top - lift) for v in verbal]
    return [min(noun, top + lift)] + list(verbal)


def _gender_rank(r: _Reading) -> int:
    """Order of genders among otherwise equal readings: the recorded ones first, as listed."""
    if r.hinted and r.a.gender in r.lingas:
        return r.lingas.index(r.a.gender)
    return _GENDER_ORDER[r.a.gender] + (3 if r.hinted else 0)


def _distinct(found: list[Analysis]) -> list[Analysis]:
    """The readings without those that read the same to the learner as an earlier one.

    dhātupāṭha doublets of one root and class (cint / citi, hA "go" / hA "leave"),
    and one word reached through two kosha spellings, are shown once.
    """
    out: list[Analysis] = []
    seen: set[tuple] = set()
    for a in found:
        shown = (a.pos, a.lemma, a.root, a.gana, a.prefixes, a.secondary, a.krt, a.stem,
                 a.tense, a.person, a.number, a.voice, a.pada_type, a.gender, a.case,
                 a.label_en)
        if shown not in seen:
            seen.add(shown)
            out.append(a)
    return out


def _initial_fits(pada: str, prefix: str) -> bool:
    """A prefixed form begins with its outermost prefix; the kosha has entries that do not."""
    first = pada[0]
    if first == prefix[0]:
        return True
    return prefix == "A" and first in "eEoO"


def _is_exotic(r: _Reading) -> bool:
    if r.kind in ("K", "A"):
        return KRT_INFO[r.a.krt].prior <= -5.5 and not r.listed
    return r.variant


_CLASS_NASAL = re.compile(r"[NYRnm](?=[kKgGcCjJwWqQtTdDnpPbBm])")
_SINGLE_T = re.compile(r"(?<=[aAiIuUfFeEoO])t(?=[rv])")


def spelling_variants(word: str) -> tuple[str, ...]:
    """Other spellings of ``word`` that never tell two words apart.

    The kosha writes some stems with anusvara before a stop (saMgrAma,
    oMkAra) and others with the nasal of the stop's class; texts and the DCS
    write either. ``tr`` / ``tv`` after a vowel are also tried as ``ttr`` /
    ``ttv`` (pattra, sattva) and the reverse.
    """
    out: list[str] = []
    for variant in (
            _CLASS_NASAL.sub(lambda m: "M" if _HOMORGANIC.get(word[m.end()]) == m.group() else m.group(),
                             word),
            _ANUSVARA.sub(lambda m: _HOMORGANIC[word[m.end()]], word)):
        if variant != word and variant not in out:
            out.append(variant)
    for base in (word, *out):
        if "ttr" in base or "ttv" in base:
            doubled = base.replace("ttr", "tr").replace("ttv", "tv")
        else:
            doubled = _SINGLE_T.sub("tt", base)
        if doubled != base and doubled != word and doubled not in out:
            out.append(doubled)
    return tuple(out)


def _stem_forms(stem: str) -> tuple[str, ...]:
    """Spellings under which a compound member may be stored."""
    if not stem:
        return ()
    last = stem[-1]
    if last in _DEVOICE:
        return (stem, stem[:-1] + _DEVOICE[last])
    if last in _VOICE:
        return (stem, stem[:-1] + _VOICE[last])
    if last == "H":
        return (stem[:-1] + "s", stem[:-1] + "r")
    if last == "r":
        return (stem, stem[:-1] + "s")
    if last == "M":
        return (stem[:-1] + "m",)
    return (stem,)


# --- the stem inventory ------------------------------------------------------------------------

STEM_INDEX = "stems.tab"

def _stem_cache_ok(path: Path) -> bool:
    try:
        meta = json.loads((path / "meta.json").read_text())
        DiskTable.open(path / STEM_INDEX, _stem_signature()).close()
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return (meta.get("version") == STEM_CACHE_VERSION
            and meta.get("resources") == _resource_signature()
            and (path / "supplement" / "padas.fst").is_file())


def _stem_signature() -> str:
    """What the stem index must have been made from: this version and these tables."""
    return f"stems {STEM_CACHE_VERSION} {_resource_signature()}"


def compound_form(stem: str) -> Optional[str]:
    """Compound form of a stem where a rule gives it; None for consonant stems that need deriving."""
    if stem[-1] in VOWELS:
        return stem
    if len(stem) > 2 and stem.endswith(("an", "in")):
        return stem[:-1]
    return None


def _resource_signature() -> str:
    """Sizes and digests of the bundled tables the supplement is built from."""
    parts = []
    for name in _SUPPLEMENT_SOURCES:
        try:
            parts.append(file_signature(paths.RESOURCES / name))
        except OSError:
            parts.append(f"{name}:-")
    return " ".join(parts)


def _fold(word: str) -> str:
    """A spelling key that ignores what `sktwords.freq.fold_spelling` ignores, and final voicing."""
    from .freq import fold_spelling
    if word and word[-1] in _DEVOICE:
        word = word[:-1] + _DEVOICE[word[-1]]
    return fold_spelling(word)


class _Lexeme(NamedTuple):
    """A stem the corpus uses as a lemma, as the supplement records it."""

    stem: str                     # spelled as the kosha spells stems (saMkalikA, Cattra)
    lingas: tuple[str, ...]       # m, n, f; () for an indeclinable
    avyaya: bool
    count: int                    # uses as a lemma in the DCS training portion
    derived: bool                 # the kosha derives the stem as a kṛdanta (yudDa, gAmin)
    listed: bool = False          # ... and also lists it as a basic stem (BUta, hita)


def _corpus_lexemes(basic_folded: set[str], derived_folded: set[str],
                    roots: frozenset[str] = frozenset()) -> list[_Lexeme]:
    """Stems the DCS uses as nominal or indeclinable lemmas that the kosha lacks as such.

    Read from ``freq_lemma`` (counts from the training portion) and the DCS
    dictionary (spelling and gender). A lemma is taken when it is used at least
    `SUPPLEMENT_MIN` times (`LEXICALISED_MIN` for a stem the kosha only derives),
    has at least three letters, is not a basic stem of the kosha in any
    spelling, not a closed-class word or suffix this module handles itself, and
    is not an interrogative + cit / cana (`split_indefinite`), not a bare root
    in ``roots`` (sthā) and not the feminine in -ā / -ī of a listed a-stem
    (nāgā, īśvarā: the kosha declines the a-stem in the feminine) that the
    corpus uses less than the a-stem, and not a possessive in -in used less
    than `_RARE_DERIVATIVE` as often as its base (devin). Consonant stems
    are taken only as nouns, not as adjectives (those are root nouns closing
    compounds: -jit, -bhṛt). Genders are those of the dictionary entries
    holding at least 5 % of the key's uses; an adjective has all three.
    """
    from .lexicon import tag_genders, tag_pos
    entries: dict[str, list[tuple[str, str, int, str]]] = {}
    try:
        with gzip.open(paths.RESOURCES / "dcs_dictionary.tsv.gz", "rt", encoding="utf-8") as f:
            for line in f:
                if line.startswith("#") or line.startswith("key\t"):
                    continue
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 6 or cols[3]:
                    continue
                key, head, gram, _, count, flags = cols[:6]
                pos = tag_pos(gram)
                if pos not in ("nominal", "indeclinable") or "g" in flags or gram == "pron":
                    continue
                entries.setdefault(key, []).append((head or key, gram, int(count or 0), pos))
    except OSError:
        return []
    closed = (PRONOUNS | NUMERALS | _CORE_PARTICLES | _SUPPLEMENT_AVYAYA | frozenset(_EXTRA_STEMS)
              | frozenset(TADDHITA_INFO) | frozenset(GATI_WORDS) | frozenset(_UPASARGAS))
    closed_folded = {_fold(w) for w in closed}
    out: list[_Lexeme] = []
    try:
        f = gzip.open(paths.RESOURCES / "freq_lemma.tsv.gz", "rt", encoding="utf-8")
    except OSError:
        return []
    with f:
        rows = []
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) != 3 or line.startswith("#") or cols[0] == "lemma":
                continue
            rows.append((cols[0], cols[1], int(cols[2])))
    nominal = {lemma: count for lemma, pos, count in rows if pos == "nominal"}
    for lemma, pos, count in rows:
        if count < SUPPLEMENT_MIN:
            break
        if pos not in ("nominal", "indeclinable") or len(lemma) < 3:
            continue
        key = _fold(lemma)
        listed = key in basic_folded
        if listed and (pos != "nominal" or count < LEXICALISED_MIN):
            continue
        if key in closed_folded or split_indefinite(lemma):
            continue
        if not listed and (
                (lemma[-1] in "AI" and _fold(lemma[:-1] + "a") in basic_folded
                 and nominal.get(lemma[:-1] + "a", 0) >= count)
                or (lemma[-1] == "a" and lemma[-2] not in VOWELS
                    and _fold(lemma[:-1]) in basic_folded)
                or (lemma.endswith("in")
                    and count < _RARE_DERIVATIVE * nominal.get(lemma[:-2] + "a", 0))
                or lemma in roots):
            continue                # a feminine of a listed a-stem; an a-extended
                                    # byform of a consonant stem (puMsa); a possessive
                                    # in -in far rarer than its base (devin); a root noun
        if not listed and any(
                lemma.endswith(suffix) and len(lemma) > len(suffix) + 3
                and _fold(lemma[:-len(suffix)]) in basic_folded
                and _fold(lemma[:-len(suffix)]) not in closed_folded
                for suffix in _TADDHITA_ENDINGS):
            continue                # a secondary derivative `Morph._taddhita` reads
        found = [e for e in entries.get(lemma, ()) if e[3] == pos]
        if not found:
            continue
        spelling = max(found, key=lambda e: e[2])[0]
        if any(c not in _SLP1_LETTERS for c in spelling):
            continue
        avyaya = pos == "indeclinable"
        derived = not avyaya and key in derived_folded
        if derived and count < LEXICALISED_MIN:
            continue
        lingas: tuple[str, ...] = ()
        if not avyaya:
            total = sum(e[2] for e in found)
            adjective = False
            genders: set[str] = set()
            for _, gram, n, _ in found:
                if n < 0.05 * total and genders:
                    continue
                if gram.startswith("adj"):
                    adjective = True
                genders |= tag_genders(gram)
            if spelling[-1] not in VOWELS and (
                    not genders or (adjective and not spelling.endswith("in"))):
                continue
            lingas = tuple(g for g in ("m", "n", "f") if g in genders)
            if not lingas:
                continue
        out.append(_Lexeme(spelling, lingas, avyaya, count, derived or listed, listed))
    return out


# A possessive in -in used less than this share of its base a-stem (devin beside deva)
# is not added: its forms would shadow the base's (devi).
_RARE_DERIVATIVE = 0.01
# Secondary derivatives that `Morph._taddhita` reads and cuts into base + suffix; a word
# in -in (rUpin) is taken into the supplement, as its other readings keep the fallback off.
_TADDHITA_ENDINGS = ("tva", "tA", "tara", "tama", "maya", "tas", "Sas")
_SLP1_LETTERS = frozenset("aAiIuUfFxXeEoOMHkKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzsh")
_SUPPLEMENT_SOURCES = ("freq_lemma.tsv.gz", "freq_form.tsv.gz", "dcs_dictionary.tsv.gz")
# A stem the corpus uses this often as a lemma is added when the kosha lacks it ...
SUPPLEMENT_MIN = 10
# ... and a stem the kosha has only as a kṛdanta (yuddha, gāmin) gets a nominal reading.
LEXICALISED_MIN = 20
_LINGA_ENUM = {"m": VLinga.Pum, "n": VLinga.Napumsaka, "f": VLinga.Stri}
_LINGA_KEY = {x.name: key for key, x in _LINGA_ENUM.items()}


def _decline(fast: Vyakarana, stem: str, lingas: Iterable[str]) -> list[tuple[str, str, object]]:
    """(word, gender, Pada) for every case and number of ``stem`` in ``lingas`` (kosha spelling)."""
    out = []
    prati = Pratipadika.basic(stem)
    for gender in lingas:
        for vib in _VVIBHAKTI.values():
            for vac in _VVACANA.values():
                word = Pada.Subanta(pratipadika=prati, linga=_LINGA_ENUM[gender], vibhakti=vib,
                                    vacana=vac)
                try:
                    texts = {p.text for p in fast.derive(word)}
                except Exception:
                    continue
                for text in texts:
                    if text:
                        out.append((text, gender, word))
    return out


def _build_supplement(out: Path, lexemes: list[_Lexeme], fast: Vyakarana) -> dict:
    """Write the kosha of supplement words under ``out`` and return the lexicalised table.

    Every lexeme is declined in its genders by vidyut (an indeclinable is
    stored as itself) under a basic stem entry, so that `Morph` reads it like
    any kosha word. The table maps each stem the kosha has only as a kṛdanta
    to ``[uses as a nominal lemma, corpus count of all its declined forms]``;
    their ratio says how often a form of the stem is the noun rather than the
    participle.
    """
    from .freq import get_freq
    try:
        freq = get_freq()
        freq.form_count("ca")
    except Exception:
        freq = None
    items: list[tuple[str, object]] = []
    table: dict[str, list[int]] = {}
    for lex in lexemes:
        if lex.avyaya:
            prati = Pratipadika.basic(lex.stem, is_avyaya=True)
            pe = PratipadikaEntry.Basic(pratipadika=prati, lingas=[])
            items.append((lex.stem, PadaEntry.Subanta(
                pratipadika_entry=pe, linga=VLinga.Pum, vibhakti=VVibhakti.Prathama,
                vacana=Vacana.Eka)))
            continue
        pe = PratipadikaEntry.Basic(pratipadika=Pratipadika.basic(lex.stem),
                                    lingas=[_LINGA_ENUM[g] for g in lex.lingas])
        forms = set()
        for text, gender, word in ([] if lex.listed else _decline(fast, lex.stem, lex.lingas)):
            forms.add(text)
            items.append((text, PadaEntry.Subanta(
                pratipadika_entry=pe, linga=word.linga, vibhakti=word.vibhakti,
                vacana=word.vacana)))
        if lex.derived and freq is not None:
            # the participle has all three genders, and the lemma count takes in
            # the stem's uses as a compound member
            genders = ("f",) if lex.stem[-1] in "AI" else ("m", "n", "f")
            forms.update(text for text, _, _ in _decline(fast, lex.stem, genders))
            mass = sum(freq.form_count(f) for f in forms)
            mass += freq.stem_count(compound_form(lex.stem) or lex.stem)
            table[lex.stem] = [lex.count, max(mass, lex.count)]
    items.sort(key=lambda item: item[0])
    out.mkdir(parents=True, exist_ok=True)
    builder = Builder(str(out))
    for text, entry in items:
        builder.insert(text, entry)
    builder.finish()
    return table


def build_stem_cache(data_dir: Optional[os.PathLike | str] = None, *,
                     morph: Optional[Morph] = None,
                     progress: Optional[Callable[[str], None]] = None) -> dict:
    """Build the inventory of compound-member stems (`StemIndex`).

    Keys are stems in the form they take before another member; values carry
    the kosha's own stem entry. Underived stems come from the kosha as they
    are; stems of the productive kṛt suffixes in `STEM_KRTS` are derived for
    every root, with and without the causative.

    Beside it, in ``supplement/``, a small kosha of the words of stems the
    corpus uses but the kosha lacks (`_corpus_lexemes`: vipra, nija, Cattra,
    and nouns the kosha only derives, such as yuddha), whose stems also join
    the inventory, and in ``lexicalised.json`` the corpus figures that rank a
    lexicalised participle against its noun. Returns the build statistics
    that are also written to ``meta.json`` beside the data.
    """
    started = time.perf_counter()
    morph = morph or Morph(data_dir)
    kosha = morph.kosha
    out = morph.stem_cache_dir
    fast = Vyakarana(log_steps=False)
    say = progress or (lambda message: None)

    items: list[tuple[str, object]] = []
    counts = {"basic": 0, "derived": 0, "consonant": 0}
    seen_derived: set[tuple] = set()
    basic_folded: set[str] = set()
    derived_folded: set[str] = set()
    for pe in kosha.pratipadikas():
        if isinstance(pe, _Basic):
            prati = pe.pratipadika
            stem = prati.text
            if not stem:
                continue
            basic_folded.add(_fold(stem))
            if prati.is_avyaya:
                items.append((stem, pe))
                counts["basic"] += 1
                continue
            form = compound_form(stem)
            if form is None:
                counts["consonant"] += 1
                form = _pada_form(fast, prati, pe.lingas) or stem
                if form[-1] == "r" and form[-2] in "iu":
                    # gir- and gIr-: the vowel is long before a consonant
                    items.append((form[:-2] + form[-2].upper() + "r", pe))
            items.append((form, pe))
            counts["basic"] += 1
            continue
        krt = pe.krt.name
        if krt not in STEM_KRTS:
            continue
        lakara, prayoga = pe.lakara, pe.prayoga
        if lakara is not None and str(lakara) != "la~w":
            continue
        d = pe.dhatu_entry.dhatu
        sanadi = tuple(str(s) for s in d.sanadi)
        if sanadi not in ((), ("Ric",)):
            continue
        try:
            if prayoga is not None and str(prayoga) != "kartari":
                # vidyut cannot derive these; they are built on the passive present
                stems = set(morph._tense_participle_stems(d, krt, "lat", "passive"))
            else:
                stems = {p.text for p in fast.derive(pe)}
        except Exception:
            continue
        for stem in stems:
            if not stem:
                continue
            derived_folded.add(_fold(stem))
            form = stem[:-1] if stem.endswith("in") else stem
            mark = (form, d.aupadeshika, str(d.gana), tuple(d.prefixes), sanadi, krt,
                    str(prayoga))
            if mark in seen_derived:
                continue
            seen_derived.add(mark)
            items.append((form, pe))
            counts["derived"] += 1
        if counts["derived"] % 50000 == 0 and counts["derived"]:
            say(f"{counts['derived']} derived stems")

    tmp = out.with_name(out.name + f".tmp-{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    roots = frozenset(root for root, _, _ in morph._base_roots().values())
    lexemes = _corpus_lexemes(basic_folded, derived_folded, roots)
    say(f"supplement: {len(lexemes)} stems from the corpus")
    lexicalised = _build_supplement(tmp / "supplement", lexemes, Vyakarana(
        log_steps=False, nlp_mode=True))
    (tmp / "lexicalised.json").write_text(json.dumps(lexicalised, sort_keys=True) + "\n")
    for lex in lexemes:
        if lex.listed:
            continue
        pe = PratipadikaEntry.Basic(
            pratipadika=Pratipadika.basic(lex.stem, is_avyaya=lex.avyaya),
            lingas=[_LINGA_ENUM[g] for g in lex.lingas])
        form = lex.stem if lex.avyaya else compound_form(lex.stem)
        if form is None:
            form = _pada_form(fast, pe.pratipadika, pe.lingas) or lex.stem
        items.append((form, pe))
        counts["basic"] += 1
    counts["supplement"] = sum(not lex.listed for lex in lexemes)
    say(f"sorting {len(items)} entries")
    items.sort(key=lambda item: item[0])

    # Through a kosha, which stores a stem once: the first entry given for it is the one kept.
    builder = Builder(str(tmp / "kosha"))
    for form, pe in items:
        builder.insert(form, PadaEntry.Subanta(pratipadika_entry=pe))
    builder.finish()
    (tmp / STEM_INDEX).write_bytes(DiskTable.pack(
        StemIndex.items(Kosha(str(tmp / "kosha")), (form for form, _ in items)),
        _stem_signature()))
    shutil.rmtree(tmp / "kosha")
    size = sum(f.stat().st_size for f in tmp.rglob("*") if f.is_file())
    stats = {
        "version": STEM_CACHE_VERSION,
        "resources": _resource_signature(),
        "entries": len(items),
        "keys": len({form for form, _ in items}),
        "underived": counts["basic"],
        "derived": counts["derived"],
        "supplement": counts["supplement"],
        "lexicalised": len(lexicalised),
        "bytes": size,
        "seconds": round(time.perf_counter() - started, 1),
    }
    (tmp / "meta.json").write_text(json.dumps(stats, indent=1) + "\n")
    shutil.rmtree(out, ignore_errors=True)
    os.replace(tmp, out)
    say(f"wrote {out}")
    return stats


def _pada_form(vyakarana: Vyakarana, pratipadika, lingas) -> Optional[str]:
    """A consonant stem as it stands at the end of a word, from its locative plural."""
    stem = pratipadika.text
    # Root nouns that vidyut, not knowing their suffix, gives a cerebral final.
    if stem == "diS" or stem.endswith(("dfS", "spfS")):
        return stem[:-1] + "k"
    if stem.endswith("rAj"):
        return stem[:-1] + "w"
    if stem.endswith("duh") and len(stem) > 3:
        return stem[:-3] + "Duk"
    if stem.endswith("nah") and len(stem) > 3:
        return stem[:-1] + "t"
    linga = lingas[0] if lingas else VLinga.Pum
    try:
        forms = [p.text for p in vyakarana.derive(Pada.Subanta(
            pratipadika=pratipadika, linga=linga, vibhakti=VVibhakti.Saptami,
            vacana=Vacana.Bahu))]
    except Exception:
        return None
    forms = [f for f in forms if f.endswith(("su", "zu")) and len(f) > 3]
    if not forms:
        return None
    base = max(forms, key=lambda f: _common_prefix(f, stem))[:-2]
    if base.endswith("wt"):
        base = base[:-1]
    if base[-1] in "Hz":
        base = base[:-1] + "s"
    return base
