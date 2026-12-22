"""English definitions for lemmas and verbal roots.

Three layers, best first:

``builtin``  ``resources/builtin_glosses.tsv``: hand-written lines for
             particles, pronouns and the 3500 or so commonest words and roots.
             Columns: lemma, grammar, gloss. The grammar column is ``ind``,
             ``pron``, ``num``, ``adj``, a gender (``m`` ``f`` ``n``, several
             for a noun used in more than one: ``mn``) or ``cl.N[,N]`` for a
             root; a word with distinct uses by gender or part of speech has
             one line per use. A prefixed verb is filed under the prefixed
             lemma (``pravac``), a prefixed class 10 verb under its stem in
             -ay (``prakIrtay``). `Lexicon.genders` reads the gender there.
``dcs``      ``resources/dcs_dictionary.tsv.gz``: the dictionary of the Digital
             Corpus of Sanskrit (Oliver Hellwig, CC BY 4.0), about 180,000
             entries, built by ``tools/build_dcs_dictionary.py``.
``mw``       ``<data>/mw/mw.sqlite``: Monier-Williams (CC BY-NC-SA 3.0), only
             when the user has fetched it with `sktwords.setup_data.fetch_mw`.

All lemmas are SLP1. Keys are compared after `fold_key`, so ``saMjaya`` and
``saYjaya``, ``gaC`` and ``gacC``, ``pattra`` and ``patra`` are one word.

Homonyms of a key are ordered by how often the classical texts of the DCS use
each of them, so ``as`` "to be" comes before ``as`` "to throw". A part of
speech narrows the answer to the entries of that kind.
"""

from __future__ import annotations

import gzip
import re
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable, Iterator, NamedTuple, Optional

from . import paths
from .freq import DiskTable, open_table, table_dir
from .types import Gloss

__all__ = ["Lexicon", "concise", "fold_key", "tag_pos", "tag_genders", "is_meta_sense",
           "is_name_sense", "is_reference_sense", "canonical_prefixes"]

DCS_FILE = "dcs_dictionary.tsv.gz"
BUILTIN_FILE = "builtin_glosses.tsv"
MW_DB = "mw.sqlite"

_VOWELS = frozenset("aAiIuUfFxXeEoO")
_HOMORGANIC = {
    **dict.fromkeys("kKgGN", "N"),
    **dict.fromkeys("cCjJY", "Y"),
    **dict.fromkeys("wWqQR", "R"),
    **dict.fromkeys("tTdDn", "n"),
    **dict.fromkeys("pPbBm", "m"),
}


def fold_key(lemma: str) -> str:
    """Spelling under which a lemma is filed.

    Final anusvara is ``m`` and final visarga ``s``; anusvara before a stop or
    nasal is the nasal of that class (``saMjaya`` -> ``saYjaya``); ``C`` after
    a vowel is ``cC``; ``ttr`` / ``ttv`` are ``tr`` / ``tv``; Vedic ``L`` /
    ``Lh`` are ``q`` / ``Q``.
    """
    if not lemma:
        return lemma
    s = lemma
    last = s[-1]
    if last == "M":
        s = s[:-1] + "m"
    elif last == "H":
        s = s[:-1] + "s"
    if "M" in s:
        out = []
        n = len(s) - 1
        for i, ch in enumerate(s):
            if ch == "M" and i < n and s[i + 1] in _HOMORGANIC:
                out.append(_HOMORGANIC[s[i + 1]])
            else:
                out.append(ch)
        s = "".join(out)
    if "C" in s:
        out = []
        for i, ch in enumerate(s):
            if ch == "C" and i and s[i - 1] in _VOWELS:
                out.append("c")
            out.append(ch)
        s = "".join(out)
    if "tt" in s:
        s = s.replace("ttr", "tr").replace("ttv", "tv")
    if "L" in s:
        s = s.replace("Lh", "Q").replace("L", "q")
    return s


# --------------------------------------------------------------------------- #
# Grammar tags
# --------------------------------------------------------------------------- #

_VERB_TAG = re.compile(r"(?<![A-Za-z])[PĀU]\b|^cl\.|^verb\b|^Caus|^Desid|^Intens|^Nom\. ")
_GENDER_TAG = re.compile(r"^[mfn]{1,3}\b")
_GANA_TAG = re.compile(r"(?<!\d)(10|[1-9])(?!\d)")


def tag_pos(tag: str) -> str:
    """Coarse part of speech of a dictionary tag: verb, nominal, indeclinable, or ""."""
    if not tag:
        return ""
    if tag.startswith("ind"):
        return "indeclinable"
    if _VERB_TAG.search(tag):
        return "verb"
    return "nominal"


def tag_genders(tag: str) -> frozenset[str]:
    """Genders a nominal tag allows; adjectives, pronouns and numerals allow all three."""
    m = _GENDER_TAG.match(tag)
    if m:
        return frozenset(m.group())
    return frozenset("mfn")


def tag_ganas(tag: str) -> frozenset[int]:
    """Verb classes named in a tag ("1.Ā.,1.P.,6.P." -> {1, 6})."""
    return frozenset(int(x) for x in _GANA_TAG.findall(tag))


# --------------------------------------------------------------------------- #
# Senses
# --------------------------------------------------------------------------- #

_META = re.compile(
    r"^(?:\[gramm(?:\.|ar)?\]"
    r"|the (?:\d+(?:st|nd|rd|th) )?(?:letter|sound|syllable|vowel|consonant)\b"
    r"|the (?:word|root|verb|particle|pronoun|prefix|stem|noun) \S+$"
    r"|a kind of bīja$)"
)
_NAME = re.compile(r"^(?:name|title|N\.) of\b|^a proper name\b|^a short form of names\b")
# The same with a field label in front ("[rel.] name of Viṣṇu").
_NAME_ANY = re.compile(r"^(?:\[[^\]]*\]\s*)?(?:(?:name|title|N\.) of\b|a proper name\b)")
# A sense that only sends the reader elsewhere (Monier-Williams: "See under vi-√ rañj.",
# "id.", "&c.", "= asta-kṣitibhṛt, q.v.", "See s.v. p. 564.").
_REFERENCE = re.compile(
    r"^(?:&c\.?\s*)?(?:(?:see|cf\.|vide)\b.*|id\.?|&c\.?|=\s*[^;]*\bq\.\s?v\.?,?|"
    r"(?:v\.l\.|w\.r\.)(?: for)?\b.*|q\.\s?v\.?)$", re.IGNORECASE)
_LONG_PAREN = re.compile(r"\s*\([^()]{24,}\)")
_SPACES = re.compile(r"\s{2,}")


def is_reference_sense(sense: str) -> bool:
    """True for a sense that is only a cross-reference ("See under vi-√ rañj.", "id.", "&c.")."""
    return bool(_REFERENCE.match(sense.strip(" ,;")))


_MW_MARKUP = re.compile(r"\{\{[^{}]*\}\}|<[^<>]*>")
_GRAMMAR_LEAD = re.compile(r"^(?:(?:mfn|mf|m|f|n|ind|du|pl)\.\s*)+")
_ETC = re.compile(r"(?:\s*,?\s*&c\.)+(?=\s*(?:[;,.]|$))")


def _clean_mw(text: str) -> str:
    """A Monier-Williams definition without markup ({{Lbody=5777}}), without the "&c."
    that ends a list and without senses that only refer elsewhere; "" if nothing is left."""
    text = _ETC.sub("", _MW_MARKUP.sub("", text))
    senses = [x.strip(" ,") for x in split_senses(text)]
    senses = [x for x in senses if x and x not in (".", ",")
              and not is_reference_sense(_GRAMMAR_LEAD.sub("", x))]
    return "; ".join(senses)


def is_meta_sense(sense: str) -> bool:
    """True for a grammarian's remark about the word rather than a meaning of it."""
    return bool(_META.match(sense))


# A botanical or zoological binomial ("Rumex Vesicarius", "Saccharum sara Linn. ...").
_BINOMIAL = re.compile(
    r"^[A-Z][a-z]+ [A-Za-z]*(?:us|um|a|is|ia|ii|ae|ata|ica|ina|ensis|oides|ides|ana|eus|ea|ix|ax|"
    r"ex)\b(?:$|[ .,=(])")
# Senses that belong to a technical literature rather than to the general language.
_TECHNICAL = re.compile(r"^(?:\[(?:alchemy|medic\.|astron\.|bot\.|ayurveda)[^\]]*\]|"
                        r"\(in (?:astron|alchemy|medic|astrol)\.?[^)]*\))")
# Words that mark a sense written in German or French in the DCS dictionary.
_FOREIGN_WORDS = frozenset("""
    der die das den dem des und oder ein eine einer eines einem nicht mit von zu auf für sich
    ist sind wird werden wieviel mehr dagegen jedoch irgendwann saft trank nahrung fein lassen
    fassen vergleichspartikel casusendung eh bien très être une est sont avec pour dans
    schwiten etwas jemand jemandem jemanden machen sein haben haus wohnplatz im vom zum zur
    feuer wasser werk
""".split())
# German word shapes: Steifheit, leiblich, Verhaltung, schmelzen, unschuldig.
_FOREIGN_SHAPE = re.compile(
    r"(?:lich|heit|keit|schaft|ieren|igkeit|..isch|[^d]....ung)$|sch[mlnwrtz]")
_FOREIGN_LETTERS = re.compile(r"[äöüßÄÖÜàèùâêîôûçœ]")
_LETTERS = re.compile(r"[A-Za-zäöüßÄÖÜ]+")
# A field label with no meaning after it ("[alchemy]").
_BARE_TAG = re.compile(r"^\[[^\]]*\]$")


def is_foreign_sense(sense: str) -> bool:
    """True for a sense written in German or French (the DCS dictionary has a few)."""
    words = [w.lower() for w in _LETTERS.findall(sense)]
    if any(w in ("the", "of", "to", "a", "an", "how", "very", "good", "one", "any")
           for w in words):
        return False
    if _FOREIGN_LETTERS.search(sense):
        return True
    return any(w in _FOREIGN_WORDS or (len(w) > 6 and _FOREIGN_SHAPE.search(w)) for w in words)


def is_technical_sense(sense: str) -> bool:
    """True for a Latin plant or animal name or a sense tagged with a technical field."""
    return bool(_BINOMIAL.match(sense) or _TECHNICAL.match(sense))


def is_name_sense(text: str) -> bool:
    """True when the first sense of a definition only says "name of ..."."""
    senses = split_senses(text)
    return bool(senses) and bool(_NAME.match(senses[0]))


def split_senses(text: str) -> list[str]:
    """Senses of a definition; a ``;`` inside brackets does not split."""
    if "(" not in text and "[" not in text:
        return [s for s in (p.strip() for p in text.split(";")) if s]
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            if depth:
                depth -= 1
        elif ch == ";" and depth == 0:
            out.append(text[start:i])
            start = i + 1
    out.append(text[start:])
    return [s for s in (p.strip() for p in out) if s]


def concise(text: str, max_senses: int = 4) -> str:
    """The first few senses of a definition, for one-line display.

    Grammarians' remarks and senses written in German or French are dropped
    when real senses exist, long parenthetical remarks are removed, and of the
    many "name of ..." senses only the first is kept. Senses that only name
    someone or something (``name of a village``, ``[rel.] name of Viṣṇu``) come
    after the common senses, and Latin plant and animal names and senses of
    technical literatures (``[alchemy]``, ``(in astron.)``) after those.
    """
    senses = split_senses(text)
    real = [s for s in senses if not is_meta_sense(s)]
    if real:
        senses = real
    english = [s for s in senses if not is_foreign_sense(s)]
    if english:
        senses = english
    general = [s for s in senses if not is_technical_sense(_LONG_PAREN.sub("", s).strip())]
    if general and len(general) < len(senses):
        senses = general + [s for s in senses if s not in general]
    common = [s for s in senses if not _NAME_ANY.match(s)]
    if common and len(common) < len(senses):
        names = [s for s in senses if _NAME_ANY.match(s)]
        tech = [s for s in common if s not in general]
        senses = [s for s in common if s in general] + names + tech
    out: list[str] = []
    named = False
    for sense in senses:
        if _NAME_ANY.match(sense):
            if named:
                continue
            named = True
        short = _SPACES.sub(" ", _LONG_PAREN.sub("", sense)).strip(" ,")
        sense = short or sense
        if sense not in out:
            out.append(sense)
        if len(out) >= max_senses:
            break
    return "; ".join(out)


# --------------------------------------------------------------------------- #
# Preverbs
# --------------------------------------------------------------------------- #

_PREFIX_CANON = {
    "AN": "A", "nir": "nis", "niH": "nis", "niz": "nis", "niS": "nis",
    "dur": "dus", "duH": "dus", "duz": "dus", "duS": "dus",
    "ut": "ud", "saM": "sam", "pi": "api", "antaH": "antar", "AviH": "Avis",
    "prAdur": "prAdus", "tiraH": "tiras", "puraH": "puras",
}


def canonical_prefixes(prefixes: Iterable[str] | str) -> tuple[str, ...]:
    """Preverbs in citation form, outermost first (``nir`` -> ``nis``, ``AN`` -> ``A``)."""
    if isinstance(prefixes, str):
        prefixes = prefixes.split()
    out = []
    for p in prefixes:
        out.extend(_PREFIX_CANON.get(x, x) for x in p.split())
    return tuple(out)


# --------------------------------------------------------------------------- #
# Entries
# --------------------------------------------------------------------------- #

class _Entry(NamedTuple):
    headword: str        # SLP1, as the source spells it
    grammar: str
    pos: str             # verb | nominal | indeclinable | ""
    verb: tuple          # (preverbs..., root) for a DCS verb with preverbs
    count: int           # occurrences in the classical DCS texts
    flags: str           # x no meaning, g metalanguage only, d not English
    text: str
    source: str

    @property
    def english(self) -> bool:
        """Has a meaning in English (entries with German or French only have none for us)."""
        return bool(self.text) and "d" not in self.flags and not (
            self.source == "dcs" and all(is_foreign_sense(s) or _BARE_TAG.match(s)
                                         for s in split_senses(self.text)))

    @property
    def weak(self) -> bool:
        """Nothing a reader would want first: no meaning, or grammarians' metalanguage."""
        return not self.english or "g" in self.flags


# Internal part of speech: the stem of a participle looked up as a word of its own.
_PSTEM = "participle-stem"

_POS_GROUP = {
    "verb": "verb", "absolutive": "verb", "infinitive": "verb", "participle": "participle",
    "nominal": "nominal", "stem": "stem", "indeclinable": "indeclinable",
    _PSTEM: "nominal",
}


def _pos_rank(entry: _Entry, pos: Optional[str]) -> int:
    """0 when the entry is what a reading of kind ``pos`` asks for, higher when less so."""
    group = _POS_GROUP.get(pos or "")
    if group is None or not entry.pos:
        return 0
    e = entry.pos
    if group == "verb":
        return 0 if e == "verb" else 2
    if group == "participle":
        # The lemma of a participle is its root; a lexicalized stem is an adjective.
        if e == "verb":
            return 0
        return 1 if e == "nominal" else 2
    if group == "indeclinable":
        return 0 if e == "indeclinable" else 1 if e == "nominal" else 2
    if group == "stem":
        return 0 if e == "nominal" else 1 if e == "indeclinable" else 2
    return 0 if e == "nominal" else 2


# Stem-final spellings other sources use for a kosha stem: (ending, replacement).
_STEM_FINALS = (
    ("ant", "at"), ("ad", "at"),                                    # Bagavant, jagad-
    ("vAMs", "vas"), ("vaMs", "vas"), ("vAns", "vas"), ("vat", "vas"), ("vad", "vas"),
    ("mant", "mat"), ("vant", "vat"),
    ("ar", "f"),                                                    # pitar, kartar
    ("ir", "is"), ("ur", "us"),                                     # havir-, cakzur-
    ("o", "as"),                                                    # mano-, tapo-
    ("a", "an"), ("A", "an"),                                       # rAja-, rAjA
    ("i", "in"), ("I", "in"),                                       # yogi-, yogI
    ("d", "t"), ("t", "d"), ("g", "k"), ("k", "c"), ("g", "c"),     # tad/tat, vAg/vAk/vAc
)
# Feminine endings and the masculine or adjective stem they are made from.
_FEMININES = (
    ("antI", "at"), ("atI", "at"), ("inI", "in"), ("trI", "tf"), ("uzI", "vas"),
    ("ikA", "aka"), ("A", "a"), ("I", "a"),
)
_PRONOUNS = {
    "asmad": ("mad",), "mad": ("asmad",), "yuzmad": ("tvad",), "tvad": ("yuzmad",),
    "kim": ("ka",), "ka": ("kim",), "tad": ("ta", "sa"), "sa": ("tad",), "ta": ("tad",),
    "etad": ("eta", "eza"), "eza": ("etad",), "eta": ("etad",),
    "idam": ("ayam", "ima"), "ayam": ("idam",), "adas": ("asO", "amu"), "asO": ("adas",),
    "yad": ("ya",), "ya": ("yad",), "Bavat": ("Bavant",), "Bavant": ("Bavat",),
}
_GANAS = {"BvAdi": 1, "adAdi": 2, "juhotyAdi": 3, "divAdi": 4, "svAdi": 5, "tudAdi": 6,
          "ruDAdi": 7, "tanAdi": 8, "kryAdi": 9, "curAdi": 10}
_WORD = re.compile(r"[a-z]{3,}")
_STOPWORDS = frozenset("the and for with from into one any self oneself make made being".split())


def _is_pronominal(e: _Entry) -> bool:
    return e.grammar == "pron" or e.source == "builtin"


def _is_feminine_base(e: _Entry) -> bool:
    return e.pos == "nominal" and (e.grammar.startswith("adj") or "m" in tag_genders(e.grammar)) \
        and e.grammar not in ("pron", "num")


def _is_nominal(e: _Entry) -> bool:
    return e.pos == "nominal"


def _is_word(e: _Entry) -> bool:
    return e.pos in ("nominal", "indeclinable")


_VOICING = (("d", "t"), ("t", "d"))

LEXICALISED_MIN = 10   # corpus uses of a participle's stem as a word of its own (see stem_gloss)


def _content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", text.lower())
            if w not in _STOPWORDS and w not in _VAGUE}


_VAGUE = frozenset("having something someone person thing very much also kind sort particular "
                   "certain".split())


def _same_word(a: str, b: str) -> bool:
    """English words of one family (sleep / asleep / sleeping, burn / burnt)."""
    return a[:5] == b[:5] or (len(a) >= 4 and a in b) or (len(b) >= 4 and b in a)


class Lexicon:
    """Dictionary lookups. Nothing is read before the first query.

    The DCS dictionary is not held in memory: its entries are looked up in
    files under ``<data>/cache/tables`` that the first query builds
    (`sktwords.freq.DiskTable`).

    ``data_dir`` is the directory that holds ``mw/`` and ``vidyut/``; by
    default `paths.data_dir()`. ``resources`` overrides the packaged resource
    directory.
    """

    def __init__(self, data_dir: Optional[str | Path] = None,
                 resources: Optional[str | Path] = None):
        self._data_dir = Path(data_dir) if data_dir else None
        self._resources = Path(resources) if resources else paths.RESOURCES
        self._dcs: Optional[DiskTable] = None
        self._builtin: Optional[dict[str, list[_Entry]]] = None
        self._verbs: Optional[DiskTable] = None
        self._mw: Optional[sqlite3.Connection] = None
        self._mw_checked = False
        self._arthas: Optional[dict[tuple[str, int], str]] = None
        self._entries = lru_cache(maxsize=5000)(self._entries_uncached)
        self._has = lru_cache(maxsize=20000)(self._has_uncached)

    # ------------------------------------------------------------------ loading

    @property
    def data_dir(self) -> Path:
        return self._data_dir or paths.data_dir()

    def _read_dcs(self) -> dict[str, str]:
        """Every entry of the DCS dictionary: key -> its lines without the key."""
        with gzip.open(self._resources / DCS_FILE, "rb") as f:
            text = f.read().decode("utf-8")
        index: dict[str, str] = {}
        start = text.index("\n", text.index("\n") + 1) + 1    # skip meta and column lines
        for line in text[start:].split("\n"):
            key, _, rest = line.partition("\t")
            if key in index:
                index[key] += "\n" + rest
            elif rest:
                index[key] = rest
        return index

    def _open_dcs(self, name: str, build: Callable[[], dict[str, str]]) -> DiskTable:
        path = self._resources / DCS_FILE
        try:
            return open_table(table_dir(self._data_dir, self._resources), name, path,
                              lambda: (build(), {}))
        except FileNotFoundError:
            raise FileNotFoundError(
                f"{path} is missing; rebuild it with tools/build_dcs_dictionary.py"
            ) from None

    def _load_dcs(self) -> DiskTable:
        if self._dcs is None:
            self._dcs = self._open_dcs("dcs_dictionary", self._read_dcs)
        return self._dcs

    def _load_builtin(self) -> dict[str, list[_Entry]]:
        if self._builtin is None:
            index: dict[str, list[_Entry]] = {}
            path = self._resources / BUILTIN_FILE
            if path.is_file():
                for line in path.read_text(encoding="utf-8").split("\n"):
                    if not line.strip() or line.startswith("#"):
                        continue
                    lemma, grammar, text = (line.split("\t") + ["", ""])[:3]
                    entry = _Entry(lemma, grammar, tag_pos(grammar), (), 0, "", text.strip(), "builtin")
                    index.setdefault(fold_key(lemma), []).append(entry)
            self._builtin = index
        return self._builtin

    def _verb_keys(self, root: str, prefixes: tuple[str, ...]) -> list[str]:
        """Keys of the DCS verbs made of ``root`` and these preverbs."""
        found = self._load_verbs().get(" ".join((*prefixes, root)))
        return found.split("\n") if found else []

    def _load_verbs(self) -> DiskTable:
        """Preverbs and root -> keys of the DCS verbs made of them."""
        if self._verbs is None:
            def build() -> dict[str, str]:
                verbs: dict[str, list[str]] = {}
                for key, blob in self._read_dcs().items():
                    for row in blob.split("\n"):
                        verb = row.split("\t", 3)[2]           # preverbs and root
                        if verb:
                            keys = verbs.setdefault(verb, [])
                            if key not in keys:
                                keys.append(key)
                return {verb: "\n".join(keys) for verb, keys in verbs.items()}

            self._verbs = self._open_dcs("dcs_verbs", build)
        return self._verbs

    def load(self) -> tuple[DiskTable, DiskTable]:
        """Open (and build where needed) the dictionary's files now."""
        return self._load_dcs(), self._load_verbs()

    def _mw_db(self) -> Optional[sqlite3.Connection]:
        if not self._mw_checked:
            self._mw_checked = True
            path = self.data_dir / "mw" / MW_DB
            if path.is_file():
                try:
                    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
                    con.execute("SELECT key FROM mw LIMIT 1").fetchall()
                    self._mw = con
                except sqlite3.Error:
                    self._mw = None
        return self._mw

    @property
    def has_mw(self) -> bool:
        """True when the optional Monier-Williams database is installed."""
        return self._mw_db() is not None

    # ------------------------------------------------------------------ entries

    def _entries_uncached(self, key: str) -> tuple[_Entry, ...]:
        """Builtin and DCS entries filed under ``key``, builtin first."""
        out = list(self._load_builtin().get(key, ()))
        blob = self._load_dcs().get(key)
        if blob:
            for row in blob.split("\n"):
                headword, grammar, verb, count, flags, text = row.split("\t")
                out.append(_Entry(headword or key, grammar, tag_pos(grammar),
                                  tuple(verb.split(" ")) if verb else (),
                                  int(count), flags, text, "dcs"))
        return tuple(out)

    def _mw_entries(self, key: str) -> list[_Entry]:
        db = self._mw_db()
        if db is None:
            return []
        rows = db.execute(
            "SELECT headword, gram, short, body FROM mw WHERE key = ? ORDER BY seq", (key,)
        ).fetchall()
        # entries that only refer elsewhere ("See under vi-√ rañj.", "id.") say nothing here;
        # in the others such senses, the "&c." of a list and markup are dropped
        out = []
        for h, g, s, b in rows:
            s, b = _clean_mw(s or ""), _clean_mw(b or "")
            if s or b:
                out.append(_Entry(h, g, tag_pos(g), (), 0, "", f"{s}\x00{b}", "mw"))
        return out

    def _candidates(self, lemma: str) -> Iterator[tuple[str, Optional[Callable[[_Entry], bool]]]]:
        """Keys to try for ``lemma``, most literal first, each with a test its entries must pass."""
        key = fold_key(lemma)
        seen = {key}
        yield key, None

        def fresh(k: str) -> bool:
            if len(k) < 2 or k in seen:
                return False
            seen.add(k)
            return True

        if lemma.endswith("H") and fresh(key[:-1] + "r"):
            yield key[:-1] + "r", None                       # punaH = punar
        for alias in _PRONOUNS.get(key, ()):
            if fresh(alias):
                yield alias, _is_pronominal
        for ending, base in _FEMININES:
            if key.endswith(ending) and len(key) > len(ending) + 1:
                k = key[:-len(ending)] + base
                if fresh(k):
                    yield k, _is_feminine_base
        for ending, repl in _STEM_FINALS:
            if key.endswith(ending) and len(key) > len(ending) + 1:
                k = key[:-len(ending)] + repl
                if fresh(k):
                    # a final t / d is spelled both ways for indeclinables too (yugapat)
                    yield k, _is_word if (ending, repl) in _VOICING else _is_nominal

    def _find(self, lemma: str, meaningful: bool) -> tuple[str, list[_Entry]]:
        """First candidate key with builtin or DCS entries, and those entries."""
        for key, test in self._candidates(lemma):
            entries = [e for e in self._entries(key) if test is None or test(e)]
            if meaningful:
                entries = [e for e in entries if e.english]
            if entries:
                return key, entries
        return "", []

    def _find_mw(self, lemma: str) -> list[_Entry]:
        if self._mw_db() is None:
            return []
        for key, test in self._candidates(lemma):
            entries = [e for e in self._mw_entries(key) if test is None or test(e)]
            if entries:
                return entries
        return []

    @staticmethod
    def _narrow(entries: list[_Entry], pos: Optional[str], gender: Optional[str],
                strict: bool) -> list[_Entry]:
        """Order entries for a reading of kind ``pos`` / ``gender``, best first.

        With ``strict``, entries of another part of speech or gender are left
        out whenever something fitting exists.

        Gender only decides between homonyms of comparable use: an entry of
        another gender that the corpus uses far more than every fitting one
        (``jala`` n. "water" for a reading the kosha calls masculine, beside
        the adjective "stupid") counts as fitting, since the kosha records many
        neuters as masculine and a masculine and a neuter share most forms. A
        builtin entry is trusted likewise. This applies between masculine and
        neuter only: feminines have forms of their own.
        """
        fitting = [e.count for e in entries
                   if e.pos == "nominal" and gender and gender in tag_genders(e.grammar)]
        best_fit = max(fitting, default=0)
        # Only a name of this gender (Sakti m. "name of a sage") beside a meaning of another
        # gender (Sakti f. "power"): the reading is an adjective compound's last member
        # (pAdaponmUlanaSakti n. "having the power to uproot trees"), whose gender is its
        # head's, and the meaning is what the reader wants.
        named = lambda e: e.source != "builtin" and is_name_sense(e.text)  # noqa: E731
        meant = [e for e in entries if e.pos == "nominal" and not e.weak and not named(e)]
        any_gender = bool(gender) and bool(meant) and not any(
            gender in tag_genders(e.grammar) for e in meant)

        def gender_rank(e: _Entry) -> int:
            if any_gender and e.pos == "nominal":
                return 1 if named(e) else 0
            if gender and e.pos == "nominal" and gender not in tag_genders(e.grammar):
                if (gender in "mn" and tag_genders(e.grammar) & {"m", "n"}
                        and (e.source == "builtin" or e.count >= 3 * best_fit + 20)):
                    return 0
                return 1
            return 0

        def adjective_first(e: _Entry) -> int:
            # A participle used as a word of its own is mostly an adjective ("gone").
            return 0 if pos in ("participle", _PSTEM) and e.grammar.startswith("adj") else 1

        def name_last(e: _Entry) -> int:
            return 1 if e.source == "dcs" and e.pos == "nominal" and is_name_sense(e.text) else 0

        ranked = sorted(
            ((e.weak, _pos_rank(e, pos), gender_rank(e), adjective_first(e), name_last(e),
              e.source != "builtin", -e.count, i), e)
            for i, e in enumerate(entries)
        )
        if strict and ranked:
            best_pos = min(r[1] for r, _ in ranked)
            ranked = [(r, e) for r, e in ranked if r[1] == best_pos]
            best_gender = min(r[2] for r, _ in ranked)
            ranked = [(r, e) for r, e in ranked if r[2] == best_gender]
            if any(not r[0] for r, _ in ranked):
                ranked = [(r, e) for r, e in ranked if not r[0]]
        return [e for _, e in ranked]

    @staticmethod
    def _gloss(e: _Entry, full: bool) -> Gloss:
        if e.source == "mw":
            short, _, body = e.text.partition("\x00")
            text = body if full else concise(short or body)
        elif e.source == "builtin" or full:
            text = e.text
        else:
            text = concise(e.text)
        return Gloss(headword=e.headword, grammar=e.grammar, text=text, source=e.source)

    # ------------------------------------------------------------------ queries

    def lookup(self, lemma: str, pos: Optional[str] = None, gender: Optional[str] = None,
               full: bool = False) -> list[Gloss]:
        """Definitions of ``lemma``, best first.

        ``pos`` (one of `types.POS`) and ``gender`` choose among homonyms: only
        entries of the fitting kind are returned when there are any. Without
        ``full`` each definition is trimmed with `concise`; with it every sense
        is given, entries of other parts of speech follow the fitting ones, and
        Monier-Williams entries are appended when that database is installed.

        When the lemma itself is not listed, a small set of regular variants is
        tried (see `_candidates`); `Gloss.headword` is the entry that matched.

        A feminine in -A / -I (``gender`` "f") is the feminine of an adjective
        (TAp, NIp: durlaBA of durlaBa, tanvI of tanu) as well as, often, a noun
        of its own (durlaBA "Alhagi Maurorum"). The adjective's senses come
        first unless the feminine has a line of the builtin glossary or the
        corpus uses the noun at least a third as often as the adjective
        (`_adjective_base`); the other kind follows.
        """
        if not lemma:
            return []
        key, entries = self._find(lemma, meaningful=True)
        ranked = self._narrow(entries, pos, gender, strict=not full)
        if gender == "f" and pos in (None, "nominal") and key == fold_key(lemma):
            ranked = self._adjective_base(key, ranked, full)
        out = [self._gloss(e, full) for e in ranked]
        if full or not out:
            mw = self._narrow(self._find_mw(lemma), pos, gender, strict=not full)
            out.extend(self._gloss(e, full) for e in mw)
        return out

    def _adjective_base(self, key: str, ranked: list[_Entry], full: bool) -> list[_Entry]:
        """``ranked`` (entries of a feminine in -A / -I) with its adjective's entries added.

        See `lookup`. The base is the stem without the feminine suffix: -A -> -a,
        -I -> -a, -vI -> -u (tanvI, laGvI), and the stems of `_FEMININES`.
        """
        adj: list[_Entry] = []
        for ending, base in _FEMININES + (("vI", "u"),):
            if key.endswith(ending) and len(key) > len(ending) + 1:
                adj = [e for e in self._entries(key[:-len(ending)] + base)
                       if e.pos == "nominal" and not e.weak and e.grammar.startswith("adj")]
                if adj:
                    break
        if not adj:
            return ranked
        adj = self._narrow(adj, "nominal", None, strict=not full)
        if any(e.source == "builtin" for e in ranked):
            return ranked + adj
        noun = max((e.count for e in ranked), default=0)
        used = float("inf") if any(e.source == "builtin" for e in adj) else max(
            e.count for e in adj)
        if used < 3 * noun:
            return ranked + adj
        return adj + ranked

    def stem_gloss(self, stem: str, pos: Optional[str] = "participle", gender: Optional[str] = None,
                   full: bool = False, hint: Optional[str] = None) -> list[Gloss]:
        """Definitions of a stem that is a word of its own, without mere names.

        For a participle whose stem is also a dictionary word (``gata`` "gone",
        ``yudDa`` "battle") when the dictionary gives it a real meaning;
        empty when it only lists a person's name (``jYAta``, ``jita``) or
        nothing, in which case the caller should gloss the root instead.

        Only nouns, adjectives and indeclinables count: a verb that happens to
        be spelled like the stem (``yat`` "to strive" for the participle stem
        of ``i``) and grammarians' remarks ("the root yat") are left out.

        With ``hint``, the meaning of the participle's root ("to sleep"), the
        stem is a participle, and a dictionary entry is its meaning only when it
        is a word in use (in the builtin glossary, or used LEXICALISED_MIN times
        in the corpus: jIvita "life", mata "opinion") or when its senses share a
        word with the root's and it is an adjective (supta "fallen asleep", not
        "having beautiful braids"); those that share one come first. A noun
        that is merely spelled like the participle (hfta "a portion", rUQa "a
        scar") is left out.
        """
        if pos in ("participle", "verb", "absolutive", "infinitive"):
            pos = _PSTEM          # a word of its own: nouns and adjectives, adjectives first
        if hint is not None and pos == _PSTEM:
            ranked = self._participle_entries(stem, gender, full, hint)
        else:
            ranked = self.lookup(stem, pos, gender, full)
        return [g for g in ranked
                if tag_pos(g.grammar) != "verb" and not is_meta_sense(g.text)
                and not (g.source == "dcs" and is_name_sense(g.text))]

    def _participle_entries(self, stem: str, gender: Optional[str], full: bool,
                            hint: str) -> list[Gloss]:
        """`stem_gloss` with a root meaning: the entries that are the participle's meaning."""
        words = _content_words(hint)

        def shares(e: _Entry) -> bool:
            text = e.text.partition("\x00")[0] if e.source == "mw" else e.text
            return any(_same_word(a, b) for a in words for b in _content_words(text))

        def in_use(e: _Entry) -> bool:
            if e.source == "builtin" or e.count >= LEXICALISED_MIN:
                return True
            return e.grammar.startswith(("adj", "mfn")) and shares(e)

        _, entries = self._find(stem, meaningful=True)
        source = [e for e in entries if in_use(e)]
        if not entries:
            source = [e for e in self._find_mw(stem) if in_use(e)]
        ranked = self._narrow(source, _PSTEM, gender, strict=not full)
        ranked.sort(key=lambda e: e.source != "builtin" and not shares(e))
        return [self._gloss(e, full) for e in ranked]

    def genders(self, lemma: str) -> frozenset[str]:
        """Genders the dictionaries record for a nominal stem, as a subset of {"m", "f", "n"}.

        Meant as `sktwords.morph.Morph`'s ``gender_hint``. Only the homonyms
        that carry the word count: a builtin line if there is one, else the
        DCS entries used at least a tenth as often as the commonest one
        (``jala`` gives {"n"}: "water", not the rare adjective "stupid"). An
        adjective, pronoun or numeral gives all three; an unknown stem gives
        the empty set.
        """
        if not lemma:
            return frozenset()
        key = fold_key(lemma)
        entries = [e for e in self._entries(key)
                   if e.pos == "nominal" and "g" not in e.flags and "x" not in e.flags]
        builtin = [e for e in entries if e.source == "builtin"]
        if builtin:
            entries = builtin
        elif entries:
            top = max(e.count for e in entries)
            entries = [e for e in entries if e.count * 10 >= top]
        out: frozenset[str] = frozenset()
        for e in entries:
            out |= tag_genders(e.grammar)
        return out

    def _has_uncached(self, lemma: str, pos: Optional[str]) -> bool:
        for key, test in self._candidates(lemma):
            for e in self._entries(key):
                if "g" in e.flags or (test is not None and not test(e)):
                    continue
                if _pos_rank(e, pos) == 0:
                    return True
        return any(_pos_rank(e, pos) == 0 for e in self._find_mw(lemma))

    def has(self, lemma: str, pos: Optional[str] = None) -> bool:
        """True when a dictionary lists ``lemma`` (or a regular variant of it).

        Entries without a meaning count; entries that are only grammarians'
        metalanguage ("the root gam") do not. With ``pos`` the entry must be of
        that kind: a verb for verbal readings, a noun or adjective for nominal
        ones.
        """
        if not lemma:
            return False
        return self._has(lemma, pos)

    # ------------------------------------------------------------------ roots

    def _dhatupatha(self) -> dict[tuple[str, int], str]:
        """(root, class) -> English meaning from vidyut's dhātupāṭha, when its data is installed.

        Roots are spelled as `sktwords.morph` cites them (``taq`` for the class 10
        ``taqa~``, which vidyut's own text gives as ``tAqi``). Where the
        dhātupāṭha teaches one root twice in a class with different meanings,
        the one the kosha lists with more preverbs is taken: it is the root in
        use (``taq`` 10 "to strike" rather than "to speak").
        """
        if self._arthas is None:
            arthas: dict[tuple[str, int], str] = {}
            kosha_dir = self.data_dir / "vidyut" / "kosha"
            if kosha_dir.is_dir():
                try:
                    from vidyut.kosha import Kosha

                    from .morph import bare_root, open_kosha
                    used: dict[tuple, int] = {}
                    bare = []
                    for d in (open_kosha(kosha_dir) or Kosha(str(kosha_dir))).dhatus():
                        dh = d.dhatu
                        if dh.sanadi:
                            continue
                        mark = (dh.aupadeshika, str(dh.gana), str(dh.antargana))
                        if dh.prefixes:
                            used[mark] = used.get(mark, 0) + 1
                        elif d.artha_en:
                            bare.append((mark, d))
                    best: dict[tuple[str, int], tuple[int, int, str]] = {}
                    for order, (mark, d) in enumerate(bare):
                        gana = _GANAS.get(mark[1])
                        if not gana:
                            continue
                        text = d.clean_text
                        if gana == 10:
                            text = bare_root(mark[0], adanta=True) or text
                        elif text.endswith("a"):
                            text = bare_root(mark[0]) or text
                        for k in {fold_key(text), fold_key(d.clean_text)}:
                            rank = (used.get(mark, 0), -order, d.artha_en)
                            if k == fold_key(text) or (k, gana) not in best:
                                if (k, gana) not in best or rank[:2] > best[(k, gana)][:2]:
                                    best[(k, gana)] = rank
                    arthas = {k: v[2] for k, v in best.items()}
                except Exception:      # vidyut missing or its data unreadable: no hints
                    arthas = {}
            self._arthas = arthas
        return self._arthas

    @staticmethod
    def _ay_stems(root: str) -> list[str]:
        """Spellings of the stem in -ay under which the DCS files a class 10 verb.

        ``gaRay``, ``cintay``; with the vowel strengthened as the stem has it
        (``coray`` from cur, ``tAqay`` from taq).
        """
        key = fold_key(root)
        out = [key + "ay"]
        vowels = [i for i, c in enumerate(key) if c in _VOWELS]
        if vowels:
            i = vowels[-1]
            v, tail = key[i], key[i + 1:]
            if len(tail) == 1:
                strong = {"a": "A", "i": "e", "u": "o", "f": "ar"}.get(v)
                if strong:
                    out.append(key[:i] + strong + tail + "ay")
        return out

    def _ay_entries(self, root: str, prefixes: tuple[str, ...]) -> tuple[str, list[_Entry]]:
        """Verb entries of a class 10 stem in -ay, with these preverbs, and its key."""
        for stem in self._ay_stems(root):
            found: list[_Entry] = []
            keys = self._verb_keys(stem, prefixes) if prefixes else []
            joined = stem
            if prefixes:
                try:
                    from .morph import join_prefixes
                    joined = join_prefixes(prefixes, stem)
                except Exception:
                    joined = ""
            if joined and fold_key(joined) not in keys:
                keys.append(fold_key(joined))
            for k in keys:
                found.extend(e for e in self._entries(k)
                             if e.pos == "verb" and e.english
                             and (e.source == "builtin" or e.verb in ((), prefixes + (stem,))))
            if found:
                return (fold_key(joined) if joined else stem), found
        return "", []

    def _root_entries(self, root: str) -> tuple[str, list[_Entry]]:
        """Verb entries of a bare root, trying the spellings sources differ in."""
        key = fold_key(root)
        tried = [key]
        if key[-1:] in ("E", "e", "o"):
            tried.append(key[:-1] + "A")          # gE / gA, Dyé / DyA, do / dA
        if key[-1:] == "F":
            tried.append(key[:-1] + "f")
        elif key[-1:] == "f":
            tried.append(key[:-1] + "F")
        for k in tried:
            entries = [e for e in self._entries(k) if e.pos == "verb" and e.english and not e.verb]
            if entries:
                return k, entries
        return key, []

    def _steer(self, entries: list[_Entry], gana: Optional[int], hint: str) -> list[_Entry]:
        """Order homonymous roots: the class named, then likeness to ``hint``, then frequency."""
        hint_words = set(_WORD.findall(hint.lower())) - _STOPWORDS

        def rank(item: tuple[int, _Entry]):
            i, e = item
            builtin = e.source == "builtin"
            # Only the hand-written glossary is trusted for the class of a bare root.
            class_miss = bool(gana and builtin and gana not in tag_ganas(e.grammar))
            # A hand-written line that names the class asked for beats the DCS homonyms.
            class_hit = bool(gana and builtin and not class_miss)
            overlap = len(hint_words & set(_WORD.findall(e.text.lower())))
            return (class_miss, e.weak, not class_hit, -min(overlap, 3), not builtin, -e.count, i)

        return [e for _, e in sorted(enumerate(entries), key=rank)]

    def root_gloss(self, root: str, gana: Optional[int] = None, prefixes: Iterable[str] = (),
                   hint: Optional[str] = None, full: bool = False) -> list[Gloss]:
        """Definitions of a verbal root, with its preverbs and without.

        ``root`` is the bare root (``gam``), ``gana`` its class 1..10 and
        ``prefixes`` its preverbs, outermost first. The glosses of the prefixed
        verb come first; their headword is the verb as the dictionary lists it
        (``saMgam``). The glosses of the bare root follow, with the root as
        headword. When the dictionary does not list the prefixed verb, only
        the bare root's glosses are returned.

        ``hint`` is an English meaning of this very root (the dhātupāṭha's),
        used to choose among homonymous roots; when it is not given and
        vidyut's data is installed, the dhātupāṭha is consulted directly. A
        root no dictionary lists gets the dhātupāṭha meaning itself, with
        source ``dhatupatha``.
        """
        if not root:
            return []
        prefixes = canonical_prefixes(prefixes)
        key, bare = self._root_entries(root)
        out: list[Gloss] = []
        if gana == 10 and not any(e.source == "builtin" and 10 in tag_ganas(e.grammar)
                                  for e in bare):
            # the DCS files class 10 verbs under their stem in -ay (gaRay, AkarRay)
            _, ay = self._ay_entries(root, ())
            if ay:
                bare = ay

        if prefixes:
            prefixed: list[_Entry] = []
            for k in self._verb_keys(key, prefixes):
                prefixed.extend(e for e in self._entries(k)
                                if e.pos == "verb" and e.english
                                and (e.source == "builtin" or e.verb == prefixes + (key,)))
            if not prefixed:
                # a prefixed verb only the builtin glossary has, filed as preverbs + root
                # where they join without sandhi (vi-sramB: visramB)
                prefixed = [e for e in self._load_builtin().get("".join(prefixes) + key, ())
                            if e.pos == "verb"]
            if gana == 10:
                prefixed = self._ay_entries(root, prefixes)[1] + prefixed
            prefixed = self._narrow(prefixed, "verb", None, strict=not full)
            if gana:
                prefixed.sort(key=lambda e: bool(tag_ganas(e.grammar)) and gana not in tag_ganas(e.grammar))
            out.extend(self._gloss(e, full) for e in prefixed)

        if len([e for e in bare if not e.weak]) > 1 or not bare:
            if hint is None and gana:
                hint = self._dhatupatha().get((fold_key(root), gana), "")
        bare = self._steer(bare, gana, hint or "")
        if not full:
            strong = [e for e in bare if not e.weak]
            bare = (strong or bare)[:1] if gana or hint else (strong or bare)
        out.extend(self._gloss(e, full) for e in bare)

        if not bare:
            mw = [e for e in self._mw_entries(key) if e.pos == "verb"]
            out.extend(self._gloss(e, full) for e in mw[:None if full else 1])
            if not mw and hint:
                out.append(Gloss(headword=root, grammar=str(gana) if gana else "",
                                 text=hint, source="dhatupatha"))
        return out

    concise = staticmethod(concise)
