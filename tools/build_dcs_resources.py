#!/usr/bin/env python3
"""Build frequency tables and evaluation sets from the Digital Corpus of Sanskrit.

Input: a checkout of https://github.com/OliverHellwig/sanskrit (CC BY 4.0) with
``dcs/data/conllu`` materialized:

    git clone --filter=blob:none --sparse https://github.com/OliverHellwig/sanskrit data/dcs
    git -C data/dcs sparse-checkout set dcs/data/conllu

Output:

    sktwords/resources/freq_{lemma,form,stem,tag,reading}.tsv.gz   (from TRAIN only)
    eval/dcs_dev.jsonl, eval/dcs_test.jsonl

Run ``python tools/build_dcs_resources.py``. ``--summary FILE`` also writes what
went where (texts, held-out units, counts); ``--report FILE`` writes kosha
coverage figures (needs vidyut's kosha under the data directory).

What the script does, in order:

1. Drops every Vedic text (curated list `VEDIC_TEXTS`) and every chapter that
   carries the dependency layer of the Vedic Treebank.
2. Assigns whole texts, or whole chapters of texts longer than
   `LARGE_TEXT_LINES`, to dev and test by walking the candidate units of each
   genre in the order of the SHA-1 of their names. Nothing else is random.
3. Converts DCS IAST into SLP1 in the conventions of vidyut's kosha
   (`kosha_form`, `kosha_lemma`).
4. Checks every un-sandhied form against the printed line with the sandhi
   rules of `sktwords.evalkit.sandhi_join`. Most DCS forms are reconstructed
   by machine from lemma and features, and that reconstruction has systematic
   faults (wrong n/R, a bare stem for the nominative, the instrumental plural
   for the vocative, one fixed form where the language has two, as ``mama``
   for a printed ``me``). A form that does not reproduce the print is replaced
   by the nearest one that does (`Checker`). A reconstructed form that still
   fails is left out of the form table, and dev/test keep only lines in which
   every form checks out.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sktwords.evalkit import PADA_FINAL, VOWELS, normalize_lemma, sandhi_join  # noqa: E402
from sktwords.freq import canon_form, canon_lemma, fold_spelling, homorganic  # noqa: E402

# --------------------------------------------------------------------------- #
# Corpus selection
# --------------------------------------------------------------------------- #

# Everything DCS dates to its earliest period, plus four later-dated texts that
# are Vedic in language or consist largely of Vedic citations.
VEDIC_TEXTS = frozenset({
    # Samhitas and their supplements
    "Ṛgveda", "Ṛgvedakhilāni", "Atharvaveda (Śaunaka)", "Atharvaveda (Paippalāda)",
    "Maitrāyaṇīsaṃhitā", "Kāṭhakasaṃhitā", "Taittirīyasaṃhitā",
    "Vājasaneyisaṃhitā (Mādhyandina)",
    # Brahmanas
    "Aitareyabrāhmaṇa", "Śatapathabrāhmaṇa", "Jaiminīyabrāhmaṇa", "Pañcaviṃśabrāhmaṇa",
    "Gopathabrāhmaṇa", "Kauṣītakibrāhmaṇa", "Taittirīyabrāhmaṇa", "Ṣaḍviṃśabrāhmaṇa",
    "Sāmavidhānabrāhmaṇa", "Jaiminīya-Upaniṣad-Brāhmaṇa",
    # Aranyakas
    "Aitareya-Āraṇyaka", "Śāṅkhāyanāraṇyaka", "Taittirīyāraṇyaka", "Kaṭhāraṇyaka",
    # Early Upanishads
    "Bṛhadāraṇyakopaniṣad", "Chāndogyopaniṣad", "Aitareyopaniṣad", "Taittirīyopaniṣad",
    "Kauṣītakyupaniṣad", "Kaṭhopaniṣad", "Muṇḍakopaniṣad", "Śvetāśvataropaniṣad",
    # Shrauta sutras
    "Baudhāyanaśrautasūtra", "Āpastambaśrautasūtra", "Āśvālāyanaśrautasūtra",
    "Kātyāyanaśrautasūtra", "Bhāradvājaśrautasūtra", "Vaikhānasaśrautasūtra",
    "Drāhyāyaṇaśrautasūtra", "Jaiminīyaśrautasūtra", "Vārāhaśrautasūtra",
    "Mānavaśrautasūtra", "Hiraṇyakeśiśrautasūtra", "Lāṭyāyanaśrautasūtra",
    "Śāṅkhāyanaśrautasūtra", "Vaitānasūtra",
    # Grhya sutras
    "Kauśikasūtra", "Vārāhagṛhyasūtra", "Gobhilagṛhyasūtra", "Vaikhānasagṛhyasūtra",
    "Jaiminigṛhyasūtra", "Pāraskaragṛhyasūtra", "Hiraṇyakeśigṛhyasūtra",
    "Khādiragṛhyasūtra", "Āpastambagṛhyasūtra", "Āśvalāyanagṛhyasūtra",
    "Bhāradvājagṛhyasūtra", "Baudhāyanagṛhyasūtra", "Śāṅkhāyanagṛhyasūtra",
    "Mānavagṛhyasūtra", "Kāṭhakagṛhyasūtra", "Kauṣītakagṛhyasūtra",
    # Dharma sutras of the Vedic schools
    "Gautamadharmasūtra", "Baudhāyanadharmasūtra", "Āpastambadharmasūtra",
    "Vasiṣṭhadharmasūtra",
    # Vedic ancillary literature
    "Nirukta", "Ṛgvidhāna", "Ṛgvedavedāṅgajyotiṣa", "Atharvavedapariśiṣṭa",
    "Atharvaprāyaścittāni",
    # Later commentaries on a Vedic sutra, full of mantra citations
    "Kauśikasūtradārilabhāṣya", "Kauśikasūtrakeśavapaddhati",
})

# Texts dev and test may draw on, by genre. Everything classical that is not
# picked for dev or test is training data.
EVAL_GENRES = {
    "epic": ("Mahābhārata", "Rāmāyaṇa"),
    "kavya": (
        "Kumārasaṃbhava", "Kirātārjunīya", "Meghadūta", "Ṛtusaṃhāra", "Buddhacarita",
        "Saundarānanda", "Amaruśataka", "Śatakatraya", "Gītagovinda", "Bhallaṭaśataka",
        "Caurapañcaśikā", "Āryāsaptaśatī", "Haṃsadūta", "Kokilasaṃdeśa", "Haṃsasaṃdeśa",
        "Sūryaśataka", "Mukundamālā", "Bhramarāṣṭaka",
    ),
    "shastra": (
        "Manusmṛti", "Yājñavalkyasmṛti", "Nāradasmṛti", "Viṣṇusmṛti", "Arthaśāstra",
        "Kāmasūtra", "Yogasūtra", "Yogasūtrabhāṣya", "Sāṃkhyakārikā",
        "Sāṃkhyakārikābhāṣya", "Tarkasaṃgraha", "Nyāyasūtra", "Vaiśeṣikasūtra",
        "Kāvyādarśa", "Kāvyālaṃkāra", "Nāṭyaśāstra", "Carakasaṃhitā", "Suśrutasaṃhitā",
        "Aṣṭāṅgahṛdayasaṃhitā", "Haṭhayogapradīpikā", "Sūryasiddhānta",
    ),
    # Narrative prose (with the verses it quotes).
    "narrative": (
        "Hitopadeśa", "Tantrākhyāyikā", "Śukasaptati", "Vetālapañcaviṃśatikā",
        "Daśakumāracarita",
    ),
}

LARGE_TEXT_LINES = 1000      # longer texts are split by chapter
GENRE_QUOTA = 740            # corpus lines per genre and split, before filtering
QUOTA_SLACK = 1.12           # a unit may overshoot the quota by this factor
MIN_TOKENS, MAX_TOKENS = 3, 40

# --------------------------------------------------------------------------- #
# Transliteration and kosha conventions
# --------------------------------------------------------------------------- #

_IAST = {
    "a": "a", "ā": "A", "i": "i", "ī": "I", "u": "u", "ū": "U", "ṛ": "f", "ṝ": "F",
    "ḷ": "x", "ḹ": "X", "e": "e", "ai": "E", "o": "o", "au": "O", "ṃ": "M", "ḥ": "H",
    "k": "k", "kh": "K", "g": "g", "gh": "G", "ṅ": "N", "c": "c", "ch": "C", "j": "j",
    "jh": "J", "ñ": "Y", "ṭ": "w", "ṭh": "W", "ḍ": "q", "ḍh": "Q", "ṇ": "R", "t": "t",
    "th": "T", "d": "d", "dh": "D", "n": "n", "p": "p", "ph": "P", "b": "b", "bh": "B",
    "m": "m", "y": "y", "r": "r", "l": "l", "v": "v", "ś": "S", "ṣ": "z", "s": "s",
    "h": "h", "'": "'",
    # DCS writes ḷ and ṝ with these two stray code points (kḷp, prakṝ).
    "\uffb1": "x", "\uffde": "F",
}
_IAST_RE = re.compile("|".join(sorted(map(re.escape, _IAST), key=len, reverse=True)))
_iast_cache: dict[str, str] = {}


def iast_to_slp1(text: str) -> str | None:
    """SLP1 for an IAST word, or None when it holds anything but Sanskrit letters."""
    hit = _iast_cache.get(text)
    if hit is None:
        out, pos = [], 0
        for m in _IAST_RE.finditer(text):
            if m.start() != pos:
                break
            out.append(_IAST[m.group()])
            pos = m.end()
        hit = "".join(out) if pos == len(text) and text else ""
        _iast_cache[text] = hit
    return hit or None


def _double_ch(word: str) -> str:
    """Write ``C`` after a vowel as ``cC``, as the kosha does (DCS has both)."""
    if "C" not in word:
        return word
    out = []
    for i, ch in enumerate(word):
        if ch == "C" and i and word[i - 1] in VOWELS:
            out.append("c")
        out.append(ch)
    return "".join(out)


_DEVOICE = {"d": "t", "g": "k", "q": "w", "b": "p"}
_PRONOUN_LEMMA = {"mad": "asmad", "tvad": "yuzmad", "ka": "kim", "uB": "uBa", "tya": "tyad"}
_NOMINAL_UPOS = frozenset({"NOUN", "ADJ", "PRON", "NUM"})
_LEMMA_POS = {
    "VERB": "verb",
    "NOUN": "nominal", "ADJ": "nominal", "PRON": "nominal", "NUM": "nominal",
}


def kosha_lemma(lemma: str, upos: str) -> str | None:
    """DCS lemma (IAST) in SLP1 as the kosha spells stems and prefixed roots."""
    s = iast_to_slp1(lemma)
    if not s:
        return None
    if s[-1] == "M":
        s = s[:-1] + "m"
    s = _double_ch(homorganic(s))
    if upos == "PRON":
        s = _PRONOUN_LEMMA.get(s, s)
    # DCS lists strong stems for some -vat/-mat/-at words: Bagavant, jagant.
    if upos in _NOMINAL_UPOS and s.endswith("ant") and len(s) > 4:
        s = s[:-3] + "at"
    return s


def kosha_form(uns: str, lemma: str, upos: str, feats: dict, cpd: bool) -> str | None:
    """DCS un-sandhied form (IAST) in SLP1 kosha conventions.

    Final visarga becomes ``s`` or ``r``, final anusvara ``m``, anusvara before
    a stop or nasal the homorganic nasal, ``C`` after a vowel ``cC``; a final
    voiced stop of a full word is devoiced.
    """
    s = iast_to_slp1(uns)
    if not s or "'" in s:
        return None
    last = s[-1]
    if last == "M":
        s = s[:-1] + "m"
    elif last == "H":
        s = s[:-1] + _visarga(s, iast_to_slp1(lemma) or "", upos, feats)
    elif last in _DEVOICE and not cpd:
        s = s[:-1] + _DEVOICE[last]
    return _double_ch(homorganic(s))


def _visarga(form: str, lemma: str, upos: str, feats: dict) -> str:
    """``r`` where the visarga of ``form`` stands for r, else ``s``."""
    body = form[:-1]
    case, number = feats.get("Case"), feats.get("Number")
    if lemma.endswith("r"):
        # punar, antar, prAtar; nominative of r-stems (gIH from gir, dvAH).
        if body + "r" == lemma:
            return "r"
        if case in ("Nom", "Voc") and number == "Sing" and len(body) == len(lemma) - 1:
            return "r"
    if lemma.endswith("f") and number == "Sing":
        stem = lemma[:-1]
        if case == "Voc" and body == stem + "a":
            return "r"                      # pitar, mAtar
        if case in ("Gen", "Abl") and body == stem + "u":
            return "r"                      # pitur, Bartur
    if lemma == "ahan" and body == "aha":
        return "r"
    return "s"


# --------------------------------------------------------------------------- #
# Features
# --------------------------------------------------------------------------- #

_CASE = {"Nom": "nom", "Acc": "acc", "Ins": "ins", "Dat": "dat", "Abl": "abl",
         "Gen": "gen", "Loc": "loc", "Voc": "voc"}
_NUMBER = {"Sing": "sg", "Dual": "du", "Plur": "pl"}
_GENDER = {"Masc": "m", "Fem": "f", "Neut": "n"}
_AORIST = frozenset({"root", "them", "s", "is", "red", "sa", "sis"})


def lakara(feats: dict) -> str | None:
    """The lakāra of a finite DCS verb, in the vocabulary of ``sktwords.types.TENSE``."""
    tense, mood, formation = feats.get("Tense"), feats.get("Mood"), feats.get("Formation")
    if mood == "Opt":
        return "vidhilin"
    if mood == "Imp":
        return "lot"
    if mood == "Prec":
        return "ashirlin"
    if mood == "Cond":
        return "lrn"
    if mood == "Sub":
        return "let"
    if tense == "Pres":
        return "lan" if mood == "Jus" else "lat"
    if tense == "Impf":
        return "lan"
    if tense == "Fut":
        return "lut" if formation == "peri" else "lrt"
    if tense == "Past":
        if mood == "Jus" or formation in _AORIST or feats.get("Voice") == "Pass":
            return "lun"
        return "lit"
    return None


def canon_feats(upos: str, feats: dict) -> dict:
    """DCS features as a dict in the vocabulary of ``sktwords.types``."""
    out: dict[str, str] = {}
    verbform = feats.get("VerbForm")
    case = feats.get("Case")
    if case == "Cpd":
        out["pos"] = "stem"
    elif verbform == "Conv":
        out["pos"] = "absolutive"
    elif verbform == "Inf":
        out["pos"] = "infinitive"
    elif verbform in ("Part", "Gdv"):
        out["pos"] = "participle"
    elif upos == "VERB" and ("Person" in feats or "Mood" in feats):
        out["pos"] = "verb"
    elif upos in _NOMINAL_UPOS or case:
        out["pos"] = "nominal"
    else:
        out["pos"] = "indeclinable"
    if verbform in ("Part", "Gdv"):
        out["participle"] = (
            "gerundive" if verbform == "Gdv"
            else {"Pres": "present", "Fut": "future", "Past": "perfect"}.get(feats.get("Tense"), "past")
        )
    if case in _CASE:
        out["case"] = _CASE[case]
    if feats.get("Number") in _NUMBER:
        out["number"] = _NUMBER[feats["Number"]]
    if feats.get("Gender") in _GENDER:
        out["gender"] = _GENDER[feats["Gender"]]
    if out["pos"] == "verb":
        if feats.get("Person"):
            out["person"] = feats["Person"]
        tense = lakara(feats)
        if tense:
            out["tense"] = tense
    if feats.get("Voice") == "Pass":
        out["voice"] = "passive"
    return out


def coarse_tag(upos: str, feats: dict) -> str | None:
    """Tag of the transition model (see ``sktwords.freq.coarse_tag``)."""
    if not feats and upos in _LEMMA_POS:
        return None                          # un-annotated token
    case = feats.get("Case")
    if case == "Cpd":
        return "CPD"
    verbform = feats.get("VerbForm")
    if verbform == "Conv":
        return "ABS"
    if verbform == "Inf":
        return "INF"
    if case in _CASE:
        return f"{_CASE[case]}.{_NUMBER.get(feats.get('Number'), 'sg')}"
    if upos == "VERB":
        return "V" if ("Person" in feats or "Mood" in feats) else None
    return "IND"


# --------------------------------------------------------------------------- #
# Reading CoNLL-U
# --------------------------------------------------------------------------- #

class Tok:
    __slots__ = ("surface", "lemma", "upos", "feats", "uns", "recon", "form", "klemma", "cpd",
                 "verified", "lemma_id")

    def __init__(self, surface, lemma, upos, feats, uns, recon, lemma_id=""):
        self.surface = surface
        self.lemma = lemma
        self.lemma_id = lemma_id
        self.upos = upos
        self.feats = feats
        self.uns = uns
        self.recon = recon
        self.cpd = feats.get("Case") == "Cpd"
        self.form = kosha_form(uns, lemma, upos, feats, self.cpd) if uns and uns != "_" else None
        self.klemma = kosha_lemma(lemma, upos)
        self.verified = False                # set once the form reproduces the print


class Line:
    __slots__ = ("sent_id", "text", "toks", "chunks", "complete")

    def __init__(self, sent_id, text):
        self.sent_id = sent_id
        self.text = text
        self.toks: list[Tok] = []
        self.chunks: list[tuple[int, int, str]] = []   # first token, last token, surface
        self.complete = False


def _parse_feats(field: str) -> dict:
    if not field or field == "_":
        return {}
    return dict(kv.split("=", 1) for kv in field.split("|") if "=" in kv)


def read_chapter(path: Path) -> tuple[list[Line], bool]:
    """Lines of one chapter file, and whether it carries dependency heads."""
    lines: list[Line] = []
    cur: Line | None = None
    text = None
    has_heads = False
    span_end = -1
    index: dict[str, int] = {}
    with open(path, encoding="utf-8") as f:
        for raw in f:
            raw = raw.rstrip("\n")
            if not raw:
                continue
            if raw[0] == "#":
                if raw.startswith("# text ="):
                    text = raw[8:].strip()
                elif raw.startswith("# sent_id") and text is not None:
                    cur = Line(raw.split("=", 1)[1].strip(), text)
                    lines.append(cur)
                    text = None
                    span_end = -1
                    index = {}
                continue
            if cur is None:
                continue
            col = raw.split("\t")
            if len(col) != 10:
                continue
            if "-" in col[0]:
                first, last = col[0].split("-")
                cur.chunks.append((first, last, col[1]))
                continue
            misc = dict(kv.partition("=")[::2] for kv in col[9].split("|"))
            if col[6] != "_":
                has_heads = True
            index[col[0]] = len(cur.toks)
            cur.toks.append(Tok(col[1], col[2], col[3], _parse_feats(col[5]),
                                misc.get("Unsandhied", ""), "UnsandhiedReconstructed" in misc,
                                misc.get("LemmaId", "")))
            cur.chunks.append((col[0], col[0], None))
    for line in lines:
        _resolve_chunks(line)
        _mark_indeclinable_members(line)
    return lines, has_heads


def _resolve_chunks(line: Line) -> None:
    """Turn the mixed list of multiword ranges and single tokens into chunks."""
    # Token ids are 1-based and consecutive, so id - 1 is the token index.
    chunks = []
    covered_until = -1
    ok = True
    for first, last, surface in line.chunks:
        try:
            a, b = int(first) - 1, int(last) - 1
        except ValueError:
            ok = False
            break
        if surface is None:
            if a <= covered_until:
                continue                     # member of the preceding multiword token
            surface = line.toks[a].surface if a < len(line.toks) else ""
        else:
            covered_until = b
        if b >= len(line.toks) or a > b:
            ok = False
            break
        chunks.append((a, b, surface))
    line.chunks = chunks if ok else []
    line.complete = (
        ok
        and bool(chunks)
        and " ".join(c[2] for c in chunks) == " ".join(line.text.split())
        and all(t.form for t in line.toks)
    )


# Prefixes that are never words of their own, and particles that some editions
# print solid with the next word although they are.
_BOUND_PREFIXES = frozenset({"a", "an", "su", "ku", "dus", "nis", "sa"})
_FREE_PARTICLES = frozenset({
    "na", "iti", "taTA", "ca", "tu", "eva", "api", "nanu", "hi", "vA", "aTa", "tadA",
    "yadA", "kila", "Kalu", "iva", "mA", "sma", "ha", "vE", "u", "uta",
})
_INDECLINABLE_UPOS = frozenset({"PART", "ADV", "ADP", "CONJ", "SCONJ", "INTJ"})


def _mark_indeclinable_members(line: Line) -> None:
    """Mark indeclinable first members of compounds, which DCS leaves unmarked.

    ``a-prApta``, ``sa-pAda``, ``su-kfta``, ``ati-mAtra``: the prefix is a
    token of its own in DCS, tagged as a particle or adverb. It is a compound
    member when it is a bound prefix, or when it ends in a vowel and is
    printed solid with a word that starts with a consonant (two separate
    words would be printed apart).
    """
    toks = line.toks
    for a, b, _ in line.chunks:
        for i in range(a, b):
            t, nxt = toks[i], toks[i + 1]
            if t.cpd or t.upos not in _INDECLINABLE_UPOS or t.feats or not t.form or not nxt.form:
                continue
            solid = t.form[-1] in VOWELS and nxt.form[0] not in VOWELS
            if t.klemma in _BOUND_PREFIXES or (solid and t.klemma not in _FREE_PARTICLES):
                t.cpd = True
                t.feats = {"Case": "Cpd"}


def list_chapters(conllu: Path) -> dict[str, list[Path]]:
    """Chapter files of every text, in file-name order."""
    out = {}
    files = conllu / "files"
    for text_dir in sorted(files.iterdir(), key=lambda p: p.name):
        if text_dir.is_dir():
            out[text_dir.name] = sorted(text_dir.glob("*.conllu"), key=lambda p: p.name)
    return out


def chapter_name(path: Path) -> str:
    """"Hitopadeśa-0001-Hitop, 1-2247.conllu" -> "Hitop, 1"."""
    stem = path.name[: -len(".conllu")]
    m = re.match(r"^.*?-\d{4}-(.*)-\d+$", stem)
    return m.group(1) if m else stem


def scan_chapter(path: Path) -> tuple[int, bool]:
    """Number of lines in a chapter and whether it has dependency heads."""
    n = 0
    heads = False
    with open(path, encoding="utf-8") as f:
        for raw in f:
            if raw.startswith("# text ="):
                n += 1
            elif not heads and raw[:1].isdigit():
                col = raw.split("\t", 7)
                if len(col) > 6 and col[6] != "_":
                    heads = True
    return n, heads


# --------------------------------------------------------------------------- #
# Split
# --------------------------------------------------------------------------- #

def unit_hash(name: str) -> int:
    return int(hashlib.sha1(name.encode("utf-8")).hexdigest(), 16)


def assign_split(sizes: dict[str, dict[str, int]]) -> dict[str, str]:
    """Map unit name -> "dev" | "test" for the held-out units.

    ``sizes[text][chapter file name]`` is the number of corpus lines. A unit is
    a whole text, or one chapter of a text longer than `LARGE_TEXT_LINES`
    (named ``text/chapter file``). Within a genre the units are visited in
    SHA-1 order; the parity of the hash picks the side, and the unit is taken
    if that side's quota still has room for it.
    """
    out: dict[str, str] = {}
    for genre, texts in EVAL_GENRES.items():
        units: dict[str, int] = {}
        for text in texts:
            chapters = sizes.get(text)
            if not chapters:
                continue
            if sum(chapters.values()) > LARGE_TEXT_LINES:
                for fname, n in chapters.items():
                    units[f"{text}/{fname}"] = n
            else:
                units[text] = sum(chapters.values())
        filled = {"dev": 0, "test": 0}
        for name in sorted(units, key=unit_hash):
            side = "dev" if unit_hash(name) % 2 == 0 else "test"
            n = units[name]
            if filled[side] >= GENRE_QUOTA or filled[side] + n > GENRE_QUOTA * QUOTA_SLACK:
                continue
            out[name] = side
            filled[side] += n
    return out


# --------------------------------------------------------------------------- #
# Checking forms against the printed line
# --------------------------------------------------------------------------- #

_R_TO_N = str.maketrans("R", "n")
_LINE_END = tuple("aikgcjwqtdnpbmyrlvSzsh")
_RETROFLEXING = frozenset("rfFz")
# Letters an un-sandhied word can end in (a voiced stop is devoiced afterwards).
_WORD_FINALS = frozenset("aAiIuUfFeEoOkwtpNnmsrgqdb")
_STOP_CLASS = {
    **dict.fromkeys("kgN", "k"), **dict.fromkeys("wqR", "w"),
    **dict.fromkeys("tdn", "t"), **dict.fromkeys("pbm", "p"),
}
# Every form of the two personal pronouns: DCS reconstructs one form per case
# (``mama`` for the genitive) whatever the text prints (``me``).
_PRONOUN_FORMS = {
    "asmad": ("aham", "mAm", "mA", "mayA", "mahyam", "me", "mat", "mama", "mayi",
              "AvAm", "nO", "AvAByAm", "Avayos", "vayam", "asmAn", "nas", "asmABis",
              "asmaByam", "asmat", "asmAkam", "asmAsu"),
    "yuzmad": ("tvam", "tvAm", "tvA", "tvayA", "tuByam", "te", "tvat", "tava", "tvayi",
               "yuvAm", "vAm", "yuvAByAm", "yuvayos", "yUyam", "yuzmAn", "vas",
               "yuzmABis", "yuzmaByam", "yuzmat", "yuzmAkam", "yuzmAsu"),
}


def _loose(s: str) -> str:
    """Comparison key: no avagraha, folded spelling, n and R alike."""
    return fold_spelling(s.replace("'", "")).translate(_R_TO_N)


def _target(surface: str) -> str | None:
    s = iast_to_slp1(surface)
    if not s:
        return None
    s = s.replace("'", "")
    if s.endswith("M"):
        s = s[:-1] + "m"
    return homorganic(s)


def _chunk_states(words: list[str], prev: str | None, nxt: str | None, target: str):
    """Ways of joining ``words`` that reproduce ``target``.

    Yields the list of the words as they stand in the joined text. ``prev`` and
    ``nxt`` are the neighbouring words outside the chunk (None at a line edge).
    Two vowels never fuse across the space between chunks, so those outcomes
    are left out at the edges.
    """
    loose_target = _loose(target)
    first = words[0]
    if prev is None:
        heads = [first]
    else:
        fusing = prev[-1] in VOWELS and first[0] in VOWELS
        heads = list(dict.fromkeys(
            r for _, r in sandhi_join(prev, first)
            if not fusing or r == first or r[0] == "'"
        ))
    states = [("", [], h) for h in heads]
    for w in words[1:]:
        new = []
        for done, parts, cur in states:
            for left, right in sandhi_join(cur, w):
                d = done + left
                key = _loose(d)
                if loose_target.startswith(key[:-1]):
                    new.append((d, parts + [left], right))
        states = new[:64]
        if not states:
            return
    for done, parts, cur in states:
        final_vowel = cur[-1] in VOWELS
        # Before a pause the word stands as it is, with a visarga for s or r.
        tails = {cur[:-1] + "H"} if cur[-1] in "sr" else set()
        if nxt is None:
            # The line may run on into anything.
            for ch in _LINE_END:
                tails.update(left for left, _ in sandhi_join(cur, ch)
                             if not (final_vowel and ch in VOWELS) or len(left) >= len(cur))
        else:
            fusing = final_vowel and nxt[0] in VOWELS
            tails.update(left for left, _ in sandhi_join(cur, nxt)
                         if not fusing or len(left) >= len(cur))
        tails.discard(cur)
        # The word as it is comes first; the rest in a fixed order.
        for tail in [cur, *sorted(tails)]:
            key = _loose(done + tail)
            if key.endswith("M"):
                key = key[:-1] + "m"
            if key == loose_target:
                yield parts + [tail]
                break


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_FINALS = tuple(
    v + c
    for v in ("", "a", "A", "i", "I", "u", "U", "e", "E", "o", "O", "f")
    for c in ("", "s", "r", "m", "t", "n", "k", "w", "p", "N")
)


def _with_endings(heads, cut: int) -> set[str]:
    """Each head with up to ``cut`` final letters replaced by a possible ending."""
    out = set()
    for h in heads:
        for k in range(0, min(cut + 1, len(h))):
            base = h[: len(h) - k]
            for f in _FINALS:
                out.add(base + f)
    out.discard("")
    return out


def _printed_word_candidates(target: str, elided: bool) -> set[str]:
    """Un-sandhied forms a one-word chunk printed as ``target`` could stand for."""
    heads = {target}
    if elided:
        heads.add("a" + target)
    if target.startswith("cC"):
        heads.add(target[1:])
    if target[0] == "C":
        heads.add("S" + target[1:])
    if target[0] in "GDBQ":
        heads.add("h" + target[1:])
    return _with_endings(heads, 2)


def _fix_retroflex(word: str, joined: str, offset: int, target: str) -> str:
    """Take n/R inside ``word`` from the printed text.

    ``joined`` is the word as it stands in the chunk and ``offset`` its start in
    ``target``. A printed R is only adopted when its trigger lies inside the
    word itself; otherwise it is compound-internal retroflexion and the
    un-sandhied word keeps its n.
    """
    if "n" not in word and "R" not in word:
        return word
    bare = joined.replace("'", "")
    # A change at the head moves every later letter; one at the tail does not.
    head_shift = len(bare) - len(word) if bare[-3:] == word[-3:] else 0
    last = len(word) - 1
    out = list(word)
    for k in range(1, last):
        ch = word[k]
        if ch not in "nR":
            continue
        pos = offset + k + head_shift
        if not 0 < pos < len(target):
            continue
        printed = target[pos]
        if printed == ch or printed not in "nR":
            continue
        if target[pos - 1] != word[k - 1]:
            continue                         # not the same letter after all
        # Sandhi may change the last two letters (-as to -o), so they are not compared.
        if k + 1 < last - 1 and target[pos + 1:pos + 2] != word[k + 1]:
            continue
        if printed == "R" and not (_RETROFLEXING & set(word[:k])):
            continue
        out[k] = printed
    return "".join(out)


def _pausa(form: str, joined: str) -> str:
    """A word or compound member given as a stem in c, j, S, z, h or an aspirate, as a pada.

    ``vAc`` standing as ``vAg`` or ``vAk`` in the text is ``vAk``, which is
    also how the kosha lists it.
    """
    options = PADA_FINAL.get(form[-1])
    if not options or len(form) < 2:
        return form
    shown = _STOP_CLASS.get(joined.replace("'", "")[-1:], "")
    return form[:-1] + (shown if shown and shown in options else options[0])


class Checker:
    """Verifies and repairs the forms of a line; counts what happened."""

    def __init__(self):
        self.stats = Counter()

    def check(self, line: Line) -> bool:
        """True when every chunk of ``line`` is reproduced by its forms."""
        toks = line.toks
        if not line.chunks:
            return False
        all_ok = True
        for a, b, surface in line.chunks:
            span = toks[a:b + 1]
            target = _target(surface)
            if target is None or any(t.form is None for t in span):
                all_ok = False
                self.stats["chunk_unconvertible"] += 1
                continue
            prev = toks[a - 1].form if a > 0 else None
            nxt = toks[b + 1].form if b + 1 < len(toks) else None
            parts = next(_chunk_states([t.form for t in span], prev, nxt, target), None)
            if parts is None:
                parts = self._repair(span, prev, nxt, target, surface.startswith("'"))
            if parts is None:
                all_ok = False
                self.stats["chunk_failed"] += 1
                continue
            self.stats["chunk_ok"] += 1
            offset = 0
            for t, joined in zip(span, parts):
                t.verified = True
                fixed = _fix_retroflex(t.form, joined, offset, target)
                if fixed != t.form:
                    self.stats["retroflex_fixed"] += 1
                if fixed[-1] in PADA_FINAL:
                    fixed = _pausa(fixed, joined)
                    self.stats["stem_final_fixed"] += 1
                t.form = fixed
                offset += len(joined.replace("'", ""))
        return all_ok

    def _candidates(self, tok: Tok, printed: set[str] | None, loose_target: str):
        """(distance, form) pairs that may replace the form of ``tok``.

        The distance is the edit distance to the DCS form, at most 2. Forms of
        the personal pronouns, and adverbs in ``-tas`` that DCS files as
        ablatives, are admitted whatever their distance and counted as 2.
        """
        form = tok.form
        # A vocative singular ends in s or m only when its stem does.
        voc = tok.feats.get("Case") == "Voc" and tok.feats.get("Number") == "Sing"
        lemma_final = (tok.klemma or "s")[-1]
        pool = _with_endings((form,), 3)
        if printed:
            pool |= printed
        seen = set()
        for cand in pool:
            last = cand[-1]
            if cand == form or last not in _WORD_FINALS or (last == "o" and form[-1] != "o"):
                continue
            if last == "r" and form[-1] != "r" and lemma_final not in "rf":
                continue                     # an r from sandhi: the word ends in s
            if voc and last in "sm" and lemma_final not in "sm":
                continue
            if abs(len(cand) - len(form)) > 2 or _loose(cand)[1:-2] not in loose_target:
                continue
            d = _edit_distance(cand, form)
            if d <= 2:
                seen.add(cand)
                yield d, cand
        free = list(_PRONOUN_FORMS.get(tok.klemma, ()))
        if tok.feats.get("Case") == "Abl" and tok.klemma:
            free.append(tok.klemma + "tas")
        for cand in free:
            if cand != form and cand not in seen:
                yield 2, cand

    def _repair(self, span: list[Tok], prev, nxt, target: str, elided: bool) -> list[str] | None:
        """Replace one form of a failing chunk so that the chunk is reproduced.

        Of the candidates that reproduce the print, the one nearest the DCS
        form wins, a candidate that stands in the text with its ending
        unchanged counting as one step nearer than one that needs sandhi to
        get there. A tie goes to the bare stem (the vocative of an a-stem).
        """
        words = [t.form for t in span]
        single = len(span) == 1
        printed = _printed_word_candidates(target, elided) if single else None
        loose_target = _loose(target)
        # The last word of a chunk is the usual culprit: the members before it
        # are compound stems, which DCS gets right.
        for i in range(len(span) - 1, -1, -1):
            tok = span[i]
            if not single and (tok.cpd or not tok.recon):
                continue
            # A final s or r is part of a regular ending (-As, -os, -Bis), so a
            # candidate without it ranks below one with it. Not so where the
            # stem decides the ending (nominative and vocative singular) or
            # where no ending has an s (nominative, accusative, vocative dual).
            case, number = tok.feats.get("Case"), tok.feats.get("Number")
            regular_final = tok.form[-1] in "sr" and not (
                (number == "Sing" and case in ("Nom", "Voc"))
                or (number == "Dual" and case in ("Nom", "Acc", "Voc")))
            hits = []
            for d, cand in self._candidates(tok, printed, loose_target):
                if elided and i == 0 and cand[0] != "a":
                    continue                 # the avagraha stands for an a
                trial = words[:i] + [cand] + words[i + 1:]
                parts = next(_chunk_states(trial, prev, nxt, target), None)
                if parts is not None:
                    shown = parts[i]
                    if shown[-1] == "M":
                        shown = shown[:-1] + "m"
                    changed = shown[-2:] != cand[-2:]      # sandhi at the end of the word
                    drops = regular_final and cand[-1] not in "sr"
                    hits.append((d + changed, drops, changed, cand != tok.klemma, cand, parts))
            if not hits:
                continue
            hits.sort(key=lambda h: h[:5])
            if len(hits) > 1 and hits[0][:4] == hits[1][:4]:
                self.stats["repair_ambiguous"] += 1
                continue
            cand = hits[0][4]
            if not tok.cpd and cand[-1] in _DEVOICE:
                cand = cand[:-1] + _DEVOICE[cand[-1]]
            if cand[:-1] == tok.form[:-1] and cand[-1] in "sr" and tok.form[-1] in "sr":
                cand = tok.form              # s or r for a visarga: both are fine
            else:
                self.stats["form_repaired" + ("_recon" if tok.recon else "_gold")] += 1
            tok.form = cand
            return hits[0][5]
        return None


# --------------------------------------------------------------------------- #
# Lemma alternates
# --------------------------------------------------------------------------- #

class LemmaAlternates:
    """Other lemmas an analyzer may rightly give for a DCS verb lemma.

    DCS lists a prefixed verb under the fused form (``Agam``) and a causative
    or class-10 stem under ``-ay`` (``kAray``). The alternates are the bare
    root, found through the ``preverbs`` column of DCS's dictionary, and what
    vidyut calls the same verb, found in the kosha's dhatu list when given.
    Preverbs are looked up by DCS lemma id, since one spelling can be a root
    and a prefixed verb (``nI`` "lead" and ``ni`` + ``i``).
    """

    def __init__(self, dictionary: Path | None, kosha=None):
        self.preverbs: dict[str, str] = {}      # lemma id -> preverbs
        self.roots: set[str] = set()            # DCS verbs without preverbs
        self.causative_base: dict[str, set[str]] = defaultdict(set)
        self.cache: dict[tuple[str, str], tuple[str, ...]] = {}
        if dictionary and dictionary.exists():
            with open(dictionary, encoding="utf-8") as f:
                next(f)
                for raw in f:
                    col = raw.rstrip("\n").split("\t")
                    if len(col) < 4 or not re.match(r"^(\d|Denom|Desid|Int|Caus)", col[2]):
                        continue
                    lemma = kosha_lemma(col[1], "VERB")
                    if not lemma:
                        continue
                    if col[3]:
                        pre = iast_to_slp1(col[3])
                        if pre:
                            self.preverbs[col[0]] = pre
                    else:
                        self.roots.add(lemma)
        if kosha is not None:
            plain: dict[tuple, str] = {}
            derived = []
            for d in kosha.dhatus():
                dh = d.dhatu
                key = (dh.aupadeshika, str(dh.gana), tuple(dh.prefixes))
                sanadi = [str(s) for s in dh.sanadi]
                if not sanadi:
                    plain[key] = d.clean_text
                elif sanadi == ["Ric"]:
                    derived.append((key, d.clean_text))
            for key, text in derived:
                base = plain.get(key)
                if base and text.endswith("i"):
                    self.causative_base[homorganic(text[:-1])].add(homorganic(base))

    def _bare_roots(self, lemma: str, lemma_id: str) -> list[str]:
        """Unprefixed DCS verbs that give ``lemma`` when joined to its preverbs."""
        pre = self.preverbs.get(lemma_id)
        if not pre:
            return []
        # nis, dus; antar
        preverbs = [pre[:-1] + "s", pre[:-1] + "r"] if pre[-1] == "H" else [pre]
        folded = lemma.translate(_FOLD_RETROFLEX)
        found: list[str] = []
        for pre in preverbs:
            for cut in range(max(0, len(pre) - 2), min(len(pre) + 2, len(lemma))):
                tail = _plain_initial(lemma[cut:])
                heads = [lemma[cut:], tail, *(v + tail[1:] for v in _SIMPLE_VOWELS),
                         *(v + tail for v in _SIMPLE_VOWELS)]
                if pre[-1] in "td":
                    if tail[0] == "C":
                        heads.append("S" + tail[1:])  # ud + Svas = ucCvas
                    heads.append("s" + tail)          # ud + sTA = utTA
                for root in heads:
                    if root == lemma or root in found or root not in self.roots:
                        continue
                    joins = [l + r for l, r in sandhi_join(pre, root)]
                    if pre[-1] in "td" and root.startswith(_S_DROPPING):
                        joins.append(pre[:-1] + "t" + root[1:])
                    if any(_double_ch(homorganic(j)).translate(_FOLD_RETROFLEX) == folded
                           for j in joins):
                        found.append(root)
        longest = max(map(len, found), default=0)
        return sorted(r for r in found if len(r) == longest)

    def get(self, lemma: str, lemma_id: str = "") -> tuple[str, ...]:
        hit = self.cache.get((lemma, lemma_id))
        if hit is not None:
            return hit
        alts = self._bare_roots(lemma, lemma_id)
        for form in (lemma, *alts):
            if form.endswith("ay") and len(form) > 3:
                stem = form[:-2]
                alts.append(stem + "i")
                if stem in self.roots:
                    alts.append(stem)
                long = _lengthen_last_a(stem)
                for key in (stem, long):
                    alts.extend(sorted(self.causative_base.get(key, ())))
        out = tuple(dict.fromkeys(a for a in alts if a and a != lemma))
        self.cache[(lemma, lemma_id)] = out
        return out


# A preverb may retroflex the head of the root (ni + sad = nizad, pra + nam =
# praRam, aDi + sTA = aDizWA); the comparison of joined forms ignores that.
_FOLD_RETROFLEX = str.maketrans("RzwW", "nstT")
_SIMPLE_VOWELS = "aAiIuUfFeo"
# The two roots that lose their s after ud (utTA, uttamB).
_S_DROPPING = ("sTA", "stamB")


def _plain_initial(tail: str) -> str:
    """The head of a root as it is listed, from its retroflexed shape after a preverb."""
    if tail[:1] == "R":
        return "n" + tail[1:]
    if tail[:1] == "z":
        return "s" + tail[1:2].translate(_FOLD_RETROFLEX) + tail[2:]
    return tail


def _lengthen_last_a(stem: str) -> str:
    i = stem.rfind("a")
    return stem[:i] + "A" + stem[i + 1:] if i >= 0 else stem


# --------------------------------------------------------------------------- #
# Readings of one form
# --------------------------------------------------------------------------- #

BOS_TAG, EOS_TAG = "<s>", "</s>"
READING_MIN_FORM = 3         # a form is kept when seen this often in total
CONTEXT_MIN_FORM = 200       # context rows only for forms at least this frequent ...
CONTEXT_MIN_SHARE = 0.05     # ... with two lemmas or two tags holding this share each
_KIND_ORDER = {"r": 0, "p": 1, "n": 2}


def ambiguous(readings: Counter) -> bool:
    """True when two lemmas, or two coarse tags, each hold `CONTEXT_MIN_SHARE` of a form.

    ``readings`` maps ``(lemma, tag)`` to a count.
    """
    total = sum(readings.values())
    if total < CONTEXT_MIN_FORM:
        return False
    by_lemma: Counter = Counter()
    by_tag: Counter = Counter()
    for (lemma, tag), n in readings.items():
        by_lemma[lemma] += n
        by_tag[tag] += n
    bar = CONTEXT_MIN_SHARE * total
    return sum(n >= bar for n in by_lemma.values()) >= 2 or sum(n >= bar for n in by_tag.values()) >= 2


def reading_rows(
    reading: Counter, before: Counter, after: Counter, minimum: int = READING_MIN_FORM
) -> tuple[list[tuple], list[str]]:
    """Rows of ``freq_reading`` and the forms that got context rows.

    ``reading`` maps ``(form, lemma, tag)`` to a count; ``before`` and ``after``
    map ``(form, lemma, tag, neighbouring tag)`` to a count. A row is
    ``(form, kind, lemma, tag, context tag, count)`` with kind ``r`` (the
    reading itself), ``p`` (tag before) or ``n`` (tag after). Forms seen fewer
    than ``minimum`` times in all are left out.
    """
    per_form: dict[str, Counter] = defaultdict(Counter)
    for (form, lemma, tag), n in reading.items():
        per_form[form][(lemma, tag)] += n
    kept = {f for f, c in per_form.items() if sum(c.values()) >= minimum}
    context = {f for f in kept if ambiguous(per_form[f])}
    rows = [(f, "r", lemma, tag, "", n) for (f, lemma, tag), n in reading.items() if f in kept]
    for kind, table in (("p", before), ("n", after)):
        rows += [(f, kind, lemma, tag, ctx, n)
                 for (f, lemma, tag, ctx), n in table.items() if f in context]
    rows.sort(key=lambda r: (r[0], _KIND_ORDER[r[1]], -r[5], r[2], r[3], r[4]))
    return rows, sorted(context)


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #

def write_tsv_gz(path: Path, total: int, types: int, header: str, rows: list[tuple]) -> None:
    """Write a table as a gzip file whose bytes depend only on its content.

    The first line holds the number of training tokens and of distinct items
    behind the table, which `sktwords.freq` needs for smoothing; rows left out
    of the file still count in both.
    """
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=9) as gz:
        gz.write(f"# total={total} types={types}\n{header}\n".encode("utf-8"))
        for row in rows:
            gz.write(("\t".join(str(x) for x in row) + "\n").encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buf.getvalue())


def by_count(counter: Counter, minimum: int = 1) -> list[tuple]:
    rows = [(k, n) for k, n in counter.items() if n >= minimum]
    rows.sort(key=lambda kv: (-kv[1], kv[0]))
    return rows


def find_conllu(arg: str | None) -> Path:
    """The ``dcs/data/conllu`` directory: ``--dcs``, else under the data directory."""
    from sktwords.paths import data_dir

    tail = Path("dcs") / "data" / "conllu"
    candidates = [Path(arg)] if arg else [
        data_dir() / "dcs" / tail,
        data_dir() / "dcs-probe" / "repo" / tail,
    ]
    for c in candidates:
        if (c / "files").is_dir():
            return c
    raise SystemExit("DCS CoNLL-U files not found; see the module docstring. Tried: "
                     + ", ".join(str(c) for c in candidates))


def load_kosha():
    try:
        from vidyut.kosha import Kosha
        from sktwords.paths import vidyut_dir
    except ImportError:
        return None
    path = vidyut_dir() / "kosha"
    return Kosha(str(path)) if path.exists() else None


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dcs", help="path to dcs/data/conllu of a DCS checkout")
    ap.add_argument("--resources", default=str(ROOT / "sktwords" / "resources"))
    ap.add_argument("--eval", default=str(ROOT / "eval"))
    ap.add_argument("--summary", help="write texts, held-out units and counts to this file")
    ap.add_argument("--report", help="write kosha coverage figures to this file")
    ap.add_argument("--no-kosha", action="store_true", help="do not use vidyut's kosha")
    ap.add_argument("--eval-only", action="store_true",
                    help="write dev and test only; skip the training data and the tables")
    args = ap.parse_args(argv)

    conllu = find_conllu(args.dcs)
    resources, eval_dir = Path(args.resources), Path(args.eval)
    kosha = None if args.no_kosha else load_kosha()
    alternates = LemmaAlternates(conllu / "lookup" / "dictionary.csv", kosha)

    chapters = list_chapters(conllu)
    eval_texts = {t for texts in EVAL_GENRES.values() for t in texts}
    genre_of = {t: g for g, texts in EVAL_GENRES.items() for t in texts}

    # Sizes of the candidate texts decide the split before anything is parsed.
    sizes: dict[str, dict[str, int]] = {}
    treebank: set[Path] = set()
    for text in sorted(eval_texts):
        per = {}
        for path in chapters.get(text, ()):
            n, heads = scan_chapter(path)
            if heads:
                treebank.add(path)
            else:
                per[path.name] = n
        sizes[text] = per
    split = assign_split(sizes)

    lemma_freq: Counter = Counter()
    form_freq: Counter = Counter()      # full words in kosha conventions
    stem_freq: Counter = Counter()      # non-final compound members
    tag_uni: Counter = Counter()
    tag_bi: Counter = Counter()
    form_pos: dict[str, Counter] = defaultdict(Counter)
    reading_freq: Counter = Counter()   # (form, lemma, tag)
    reading_before: Counter = Counter() # (form, lemma, tag, tag before)
    reading_after: Counter = Counter()  # (form, lemma, tag, tag after)
    checker = Checker()
    stats = {s: Counter() for s in ("train", "dev", "test")}
    texts_in = {s: set() for s in ("train", "dev", "test")}
    eval_rows = {"dev": [], "test": []}
    eval_texts_printed = {"dev": [], "test": []}
    train_lines: set[str] = set()
    excluded = {"vedic": Counter(), "treebank": Counter()}
    eval_filter = Counter()

    for text, paths in chapters.items():
        if text in VEDIC_TEXTS:
            excluded["vedic"][text] += len(paths)
            continue
        whole = split.get(text)
        for path in paths:
            if path in treebank:
                excluded["treebank"][text] += 1
                continue
            side = whole or split.get(f"{text}/{path.name}") or "train"
            if side == "train" and args.eval_only:
                continue
            lines, heads = read_chapter(path)
            if heads:
                excluded["treebank"][text] += 1
                continue
            texts_in[side].add(text)
            st = stats[side]
            st["chapters"] += 1
            label = chapter_name(path)
            for line in lines:
                ok = checker.check(line) and line.complete
                st["lines"] += 1
                st["tokens"] += len(line.toks)
                if side == "train":
                    train_lines.add(line.text)
                    prev_tag = "<s>"
                    tag_uni["<s>"] += 1
                    line_tags: list[str | None] = []
                    for t in line.toks:
                        if t.klemma:
                            lemma_freq[(canon_lemma(t.klemma),
                                        _LEMMA_POS.get(t.upos, "indeclinable"))] += 1
                        # A reconstructed form counts only if it reproduces the print.
                        if t.form and (t.verified or not t.recon):
                            if t.cpd:
                                stem_freq[t.form] += 1
                            else:
                                form_freq[t.form] += 1
                                form_pos[t.form][t.upos] += 1
                        elif t.form:
                            st["unchecked_forms_left_out"] += 1
                        tag = coarse_tag(t.upos, t.feats)
                        line_tags.append(tag)
                        if tag is None:
                            prev_tag = None
                            continue
                        tag_uni[tag] += 1
                        if prev_tag is not None:
                            tag_bi[(prev_tag, tag)] += 1
                        prev_tag = tag
                    if prev_tag is not None:
                        tag_bi[(prev_tag, "</s>")] += 1
                    tag_uni["</s>"] += 1
                    # Readings: a full word with a verified form, a lemma and a tag.
                    last = len(line.toks) - 1
                    for i, t in enumerate(line.toks):
                        tag = line_tags[i]
                        if (tag is None or t.cpd or not t.klemma or not t.form
                                or not (t.verified or not t.recon)):
                            continue
                        key = (canon_form(t.form), normalize_lemma(t.klemma), tag)
                        reading_freq[key] += 1
                        before = BOS_TAG if i == 0 else line_tags[i - 1]
                        after = EOS_TAG if i == last else line_tags[i + 1]
                        if before is not None:
                            reading_before[key + (before,)] += 1
                        if after is not None:
                            reading_after[key + (after,)] += 1
                    continue
                n = len(line.toks)
                if not MIN_TOKENS <= n <= MAX_TOKENS:
                    eval_filter["length"] += 1
                    continue
                if not line.complete:
                    eval_filter["incomplete"] += 1
                    continue
                if not ok:
                    eval_filter["unverified"] += 1
                    continue
                if not all(t.klemma for t in line.toks):
                    eval_filter["no_lemma"] += 1
                    continue
                surface = " ".join(iast_to_slp1(c[2]) for c in line.chunks)
                gold = []
                for t in line.toks:
                    g = {"form": t.form, "lemma": t.klemma, "upos": t.upos,
                         "feats": canon_feats(t.upos, t.feats)}
                    if t.cpd:
                        g["cpd"] = True
                    if t.upos == "VERB" and t.klemma:
                        alt = alternates.get(t.klemma, t.lemma_id)
                        if alt:
                            g["lemma_alt"] = list(alt)
                    elif t.klemma in ("kaScit", "kaScana"):
                        g["lemma_alt"] = ["kim"]
                    gold.append(g)
                eval_rows[side].append({
                    "id": f"dcs-{line.sent_id}",
                    "text": label,
                    "surface": surface,
                    "gold": gold,
                })
                eval_texts_printed[side].append(line.text)
                st["eval_lines"] += 1
                st["eval_tokens"] += n
                st[f"eval_lines_{genre_of[text]}"] += 1

    # ---- evaluation sets --------------------------------------------------- #
    eval_dir.mkdir(parents=True, exist_ok=True)
    for side, rows in eval_rows.items():
        with open(eval_dir / f"dcs_{side}.jsonl", "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

    # ---- frequency tables -------------------------------------------------- #
    tables = {}
    context_forms: list[str] = []
    if not args.eval_only:
        form_table = _fold_keys(form_freq)
        stem_table = _fold_keys(stem_freq)
        tag_rows = [(t, "", n) for t, n in by_count(tag_uni)]
        tag_rows += [(k[0], k[1], n) for k, n in by_count(tag_bi)]
        reading_table, context_forms = reading_rows(reading_freq, reading_before, reading_after)
        for name, total, types, header, rows in (
            ("freq_reading", sum(r[5] for r in reading_table if r[1] == "r"),
             len({r[0] for r in reading_table}), "form\tkind\tlemma\ttag\tcontext\tcount",
             reading_table),
            ("freq_lemma", sum(lemma_freq.values()), len(lemma_freq), "lemma\tpos\tcount",
             [(k[0], k[1], n) for k, n in by_count(lemma_freq)]),
            ("freq_form", sum(form_table.values()), len(form_table), "form\tcount",
             by_count(form_table, 2)),
            ("freq_stem", sum(stem_table.values()), len(stem_table), "stem\tcount",
             by_count(stem_table)),
            ("freq_tag", sum(tag_uni.values()), len(tag_uni), "tag\tnext\tcount", tag_rows),
        ):
            write_tsv_gz(resources / f"{name}.tsv.gz", total, types, header, rows)
            tables[name] = {"rows": len(rows), "total": total, "types": types}
        tables["freq_reading"]["context_forms"] = len(context_forms)

    summary = {
        "source": "Digital Corpus of Sanskrit (Oliver Hellwig), CC BY 4.0",
        "vedic_texts_excluded": sorted(t for t in chapters if t in VEDIC_TEXTS),
        "classical_texts": sorted(t for t in chapters if t not in VEDIC_TEXTS),
        "treebank_chapters_excluded": dict(sorted(excluded["treebank"].items())),
        "held_out_units": {
            side: sorted(u for u, s in split.items() if s == side) for side in ("dev", "test")
        },
        "counts": {
            side: {
                "texts": len(texts_in[side]),
                **{k: stats[side][k] for k in sorted(stats[side])},
            }
            for side in ("train", "dev", "test")
        },
        "eval_lines_dropped": dict(sorted(eval_filter.items())),
        "eval_lines_also_in_train": {
            side: sum(text in train_lines for text in eval_texts_printed[side])
            for side in ("dev", "test")
        } if not args.eval_only else None,
        "form_check": dict(sorted(checker.stats.items())),
        "tables": tables,
        "reading_context_forms": context_forms,
    }
    if args.summary:
        Path(args.summary).parent.mkdir(parents=True, exist_ok=True)
        with open(args.summary, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=1)
            f.write("\n")
    print(json.dumps({k: summary[k] for k in ("counts", "eval_lines_dropped", "form_check", "tables")},
                     ensure_ascii=False, indent=1))

    if args.report and not args.eval_only:
        if kosha is None:
            print("no kosha: coverage report skipped", file=sys.stderr)
        else:
            write_report(Path(args.report), kosha, form_freq, stem_freq, form_pos)
    return 0


def _fold_keys(counter: Counter) -> Counter:
    """Counts under the keys `sktwords.freq` looks forms up by."""
    out: Counter = Counter()
    for form, n in counter.items():
        out[canon_form(form)] += n
    return out


def write_report(path: Path, kosha, form_freq: Counter, stem_freq: Counter, form_pos) -> None:
    """Share of TRAIN tokens whose converted form the kosha knows."""
    total: Counter = Counter()
    found: Counter = Counter()
    found_in: Counter = Counter()
    misses: Counter = Counter()
    for table, is_stem in ((form_freq, False), (stem_freq, True)):
        for form, n in table.items():
            hit = bool(kosha.get(form))
            contains = form in kosha
            split_by = {"CPD": n} if is_stem else form_pos[form]
            for pos, k in split_by.items():
                total[pos] += k
                found[pos] += k if hit else 0
                found_in[pos] += k if contains else 0
            if not hit and not is_stem:
                misses[form] += n
    words = [p for p in total if p != "CPD"]
    out = {
        "note": "share of TRAIN tokens whose converted form has entries in the kosha "
                "(Kosha.get non-empty); 'contains' is the same with `form in kosha`",
        "overall_full_words": {
            "tokens": sum(total[p] for p in words),
            "get": round(sum(found[p] for p in words) / max(1, sum(total[p] for p in words)), 4),
            "contains": round(sum(found_in[p] for p in words) / max(1, sum(total[p] for p in words)), 4),
        },
        "by_pos": {
            p: {"tokens": total[p], "get": round(found[p] / total[p], 4),
                "contains": round(found_in[p] / total[p], 4)}
            for p in sorted(total, key=lambda p: -total[p])
        },
        "top_misses": [[f, n] for f, n in misses.most_common(40)],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
