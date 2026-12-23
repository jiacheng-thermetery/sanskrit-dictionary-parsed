"""Shared data model. Every module exchanges these types and nothing else.

All Sanskrit strings in these types are SLP1 (https://en.wikipedia.org/wiki/SLP1).
Conversion to IAST / Devanagari happens only at the edges (`translit`, `render`).

A *pada* here is an un-sandhied inflected word as vidyut's kosha stores it:
word-final visarga is written as its underlying ``s`` or ``r`` (``rAmas``,
``punar``), and word-final anusvara as ``m``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

# --- Canonical feature values -------------------------------------------------

POS = (
    "verb",          # finite verb (tiṅanta)
    "nominal",       # noun / adjective / pronoun / numeral (subanta)
    "participle",    # declined kṛdanta that is a participle or gerundive
    "absolutive",    # ktvā / lyap (gerund)
    "infinitive",    # tumun
    "indeclinable",  # avyaya: particles, adverbs, prepositions
    "stem",          # bare stem as a non-final compound member (pūrvapada)
)
GENDER = ("m", "f", "n")
CASE = ("nom", "acc", "ins", "dat", "abl", "gen", "loc", "voc")
NUMBER = ("sg", "du", "pl")
PERSON = ("1", "2", "3")  # Western numbering: "3" = prathama-puruṣa
TENSE = (
    "lat",       # present
    "lit",       # perfect
    "lut",       # periphrastic future
    "lrt",       # simple future
    "let",       # Vedic subjunctive (out of scope, kept for completeness)
    "lot",       # imperative
    "lan",       # imperfect
    "vidhilin",  # optative
    "ashirlin",  # benedictive
    "lun",       # aorist
    "lrn",       # conditional
)
VOICE = ("active", "passive")      # kartari / karmaṇi (karmaṇi also covers bhāve)
PADA_TYPE = ("P", "A")             # parasmaipada / ātmanepada endings
SECONDARY = ("causative", "desiderative", "intensive", "denominative")


@dataclass
class Gloss:
    """One dictionary sense for a headword."""

    headword: str            # SLP1 headword as the dictionary has it
    grammar: str             # dictionary's own tag: "m", "adj", "ind", "1. P.", ...
    text: str                # English definition, concise; a Sanskrit word inside it is
                             # SLP1 in braces ("(vocative {BagavaH})"), which `render`
                             # writes in the output script
    source: str              # "dcs" | "mw" | "dhatupatha" | "builtin"


@dataclass
class Morpheme:
    """One piece of a word, in left-to-right order."""

    form: str                # SLP1; what this piece looks like inside the word
    kind: str                # prefix | augment | reduplication | root | stem | member
                             # | vikarana | secondary | krt | taddhita | ending
    label: str               # short technical label, e.g. "upasarga", "kta (past passive participle)"
    gloss: str = ""          # English meaning of the piece, may be empty


@dataclass
class Analysis:
    """One morphological reading of one pada."""

    pada: str                              # the un-sandhied word, SLP1
    pos: str                               # one of POS
    lemma: str                             # dictionary lookup key, SLP1. Nominals: the stem.
                                           # Verbs / verbal derivatives: prefixes joined to the
                                           # root by sandhi, as dictionaries list it (ava+i -> "ave").
    stem: Optional[str] = None             # prātipadika for anything declined ("samaveta")
    root: Optional[str] = None             # bare root without prefixes or markers ("gam")
    root_upadesha: Optional[str] = None    # root with Pāṇinian markers ("ga\\mx~")
    gana: Optional[int] = None             # verb class 1..10
    prefixes: tuple[str, ...] = ()         # upasargas, outermost first ("sam", "ava")
    secondary: tuple[str, ...] = ()        # subset of SECONDARY
    krt: Optional[str] = None              # primary suffix name as vidyut prints it ("kta", "Satf")
    tense: Optional[str] = None            # one of TENSE
    person: Optional[str] = None           # one of PERSON
    number: Optional[str] = None           # one of NUMBER
    voice: Optional[str] = None            # one of VOICE
    pada_type: Optional[str] = None        # one of PADA_TYPE
    gender: Optional[str] = None           # one of GENDER
    case: Optional[str] = None             # one of CASE
    lexical: bool = False                  # lemma (or stem) is attested in a dictionary
    score: float = 0.0                     # log-probability-like; higher is better
    label_en: str = ""                     # "3rd sg. present active", "loc. sg. n."
    label_sa: str = ""                     # "laṭ prathama-puruṣa ekavacana kartari"
    glosses: list[Gloss] = field(default_factory=list)
    morphemes: list[Morpheme] = field(default_factory=list)
    raw: Any = field(default=None, repr=False, compare=False)  # underlying vidyut entry


@dataclass
class Token:
    """One word (or non-final compound member) found in the input."""

    surface: str                 # the slice of normalized input this token covers, SLP1;
                                 # no space inside, except when two printed chunks had to be
                                 # joined to read one word (an e-text that broke a word)
    pada: str                    # restored un-sandhied form, SLP1
    start: int                   # offsets into the normalized SLP1 input
    end: int
    analyses: list[Analysis] = field(default_factory=list)  # best first
    compound_with_next: bool = False   # True for a pūrvapada joined to the following token


@dataclass
class Segmentation:
    """One way of splitting the input into words."""

    tokens: list[Token]
    score: float = 0.0


@dataclass
class Result:
    """Everything the engine knows about one input string."""

    input: str                   # what the user typed
    slp1: str                    # normalized SLP1 the engine actually analyzed
    segmentations: list[Segmentation] = field(default_factory=list)  # best first
