"""Corpus statistics for ranking: how common a lemma, a form, a stem or a tag is.

The tables under ``sktwords/resources/freq_*.tsv.gz`` are counted from the
classical-Sanskrit training portion of the Digital Corpus of Sanskrit (Oliver
Hellwig, CC BY 4.0) by ``tools/build_dcs_resources.py``:

``freq_lemma``  lemma, part of speech (``verb`` | ``nominal`` | ``indeclinable``), count
``freq_form``   un-sandhied inflected word, count (words seen at least twice)
``freq_stem``   non-final compound member, count
``freq_tag``    coarse tag, following tag (empty for a unigram row), count

The form table counts a word only where DCS gives its un-sandhied form by hand
or where the form DCS reconstructs reproduces the printed text (see
``eval/README.md``); about 1 % of the training words are left out for that.

Every method returns a natural-log probability with additive smoothing::

    P(x) = (count(x) + ALPHA) / (N + ALPHA * (V + 1))

where ``N`` is the number of training tokens behind the table and ``V`` the
number of distinct items seen in training (both are stored in the first line
of each file, so the words dropped from ``freq_form`` for being seen only once
still count in ``N`` and ``V``). The extra 1 is a single slot shared by every
unseen item, so anything not in a table scores the *unseen penalty*
``log(ALPHA / (N + ALPHA * (V + 1)))``; `Freq.unseen_logp` returns it.

Keys are SLP1 in kosha conventions; queries are folded the same way as the
keys were (`canon_form`, `canon_lemma`), so ``tad``/``tat``, ``saMgam``/
``saNgam`` and ``pattra``/``patra`` find the same row.

Loading all four tables takes about 0.1 s; nothing is read before the first
query that needs it.
"""

from __future__ import annotations

import gzip
import math
from pathlib import Path
from typing import Optional

from .paths import RESOURCES

__all__ = [
    "Freq", "get_freq", "coarse_tag", "canon_form", "canon_lemma",
    "homorganic", "fold_spelling", "BOS", "EOS", "TAGS",
]

ALPHA = 0.5

BOS, EOS = "<s>", "</s>"
_CASES = ("nom", "acc", "ins", "dat", "abl", "gen", "loc", "voc")
_NUMBERS = ("sg", "du", "pl")
# Closed tag set of the transition model.
TAGS = (
    ("V", "ABS", "INF", "IND", "CPD")
    + tuple(f"{c}.{n}" for c in _CASES for n in _NUMBERS)
    + (BOS, EOS)
)

_VOWELS = frozenset("aAiIuUfFxXeEoO")
_HOMORGANIC = {
    **dict.fromkeys("kKgGN", "N"),
    **dict.fromkeys("cCjJY", "Y"),
    **dict.fromkeys("wWqQR", "R"),
    **dict.fromkeys("tTdDn", "n"),
    **dict.fromkeys("pPbBm", "m"),
}
_DEVOICE = {"g": "k", "q": "w", "d": "t", "b": "p"}
_LEMMA_POS = {
    "verb": "verb", "participle": "verb", "absolutive": "verb", "infinitive": "verb",
    "nominal": "nominal", "stem": "nominal",
    "indeclinable": "indeclinable",
}


def homorganic(word: str) -> str:
    """Anusvara before a stop or a nasal becomes the nasal of that class.

    ``saMjaya`` -> ``saYjaya``, ``kiMnara`` -> ``kinnara``. Anusvara before a
    semivowel, a sibilant or ``h``, and at the end of the word, is kept.
    """
    if "M" not in word:
        return word
    out = []
    last = len(word) - 1
    for i, ch in enumerate(word):
        if ch == "M" and i < last and word[i + 1] in _HOMORGANIC:
            out.append(_HOMORGANIC[word[i + 1]])
        else:
            out.append(ch)
    return "".join(out)


def fold_spelling(word: str) -> str:
    """Fold spellings that never tell two words apart.

    Homorganic nasal for anusvara, ``cC`` for ``C`` after a vowel
    (``gaCati`` = ``gacCati``), ``tr``/``tv`` for ``ttr``/``ttv``
    (``pattra`` = ``patra``, ``sattva`` = ``satva``).
    """
    word = homorganic(word)
    if "C" in word:
        out = []
        for i, ch in enumerate(word):
            if ch == "C" and i and word[i - 1] in _VOWELS:
                out.append("c")
            out.append(ch)
        word = "".join(out)
    if "tt" in word:
        word = word.replace("ttr", "tr").replace("ttv", "tv")
    return word


def canon_form(form: str) -> str:
    """Key of an un-sandhied word or compound member in the form and stem tables.

    Final anusvara becomes ``m``, a final voiced stop is devoiced, and the
    spelling is folded. A final visarga is left alone: `Freq.form_logp` tries
    both ``s`` and ``r`` for it.
    """
    if not form:
        return form
    last = form[-1]
    if last == "M":
        form = form[:-1] + "m"
    elif last in _DEVOICE:
        form = form[:-1] + _DEVOICE[last]
    return fold_spelling(form)


def canon_lemma(lemma: str) -> str:
    """Key of a lemma in the lemma table: the lemma with its spelling folded.

    Pronouns are filed under the stems the kosha uses (``asmad``, ``yuzmad``,
    ``kim``, ``tad``); ``mad`` is the verbal root only.
    """
    if not lemma:
        return lemma
    if lemma[-1] == "M":
        lemma = lemma[:-1] + "m"
    return fold_spelling(lemma)


def coarse_tag(pos: str, case: Optional[str] = None, number: Optional[str] = None) -> str:
    """Tag of the transition model for a reading.

    ``pos`` is one of ``sktwords.types.POS``. A finite verb is ``V``, an
    absolutive ``ABS``, an infinitive ``INF``, a non-final compound member
    ``CPD``; anything declined (nouns, adjectives, pronouns, participles) is
    ``<case>.<number>`` such as ``nom.sg``; the rest is ``IND``.
    """
    if pos == "verb":
        return "V"
    if pos == "absolutive":
        return "ABS"
    if pos == "infinitive":
        return "INF"
    if pos == "stem":
        return "CPD"
    if pos in ("nominal", "participle") and case in _CASES:
        return f"{case}.{number if number in _NUMBERS else 'sg'}"
    return "IND"


class _Table:
    """One count table with its smoothing constants."""

    __slots__ = ("counts", "total", "types", "denominator")

    def __init__(self, counts: dict, total: int, types: int):
        self.counts = counts
        self.total = total
        self.types = types
        self.denominator = total + ALPHA * (types + 1)

    def logp(self, key) -> float:
        return math.log((self.counts.get(key, 0) + ALPHA) / self.denominator)


def _read(path: Path) -> tuple[dict[str, str], list[str]]:
    """Meta fields of the first line and the data lines of a table file."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            lines = f.read().split("\n")
    except FileNotFoundError:
        raise FileNotFoundError(
            f"{path} is missing; rebuild it with tools/build_dcs_resources.py"
        ) from None
    meta = dict(kv.split("=", 1) for kv in lines[0].lstrip("# ").split())
    if lines and not lines[-1]:
        lines.pop()
    return meta, lines[2:]          # line 0 is meta, line 1 the column header


class Freq:
    """Lazily loaded frequency tables. Each table is read on first use."""

    def __init__(self, resources: Optional[Path] = None):
        self._dir = Path(resources) if resources else RESOURCES
        self._lemma: Optional[_Table] = None
        self._lemma_any: Optional[_Table] = None
        self._form: Optional[_Table] = None
        self._stem: Optional[_Table] = None
        self._tag: Optional[dict[str, int]] = None
        self._bigram: dict[tuple[str, str], int] = {}
        self._followed: dict[str, int] = {}
        self._tag_total = 0

    # -- loading ----------------------------------------------------------- #

    def load(self) -> "Freq":
        """Read every table now."""
        self._lemmas()
        self._forms()
        self._stems()
        self._tags()
        return self

    def _simple(self, name: str) -> _Table:
        meta, lines = _read(self._dir / name)
        counts = {}
        for line in lines:
            key, _, n = line.partition("\t")
            counts[key] = int(n)
        return _Table(counts, int(meta["total"]), int(meta["types"]))

    def _lemmas(self) -> _Table:
        if self._lemma is None:
            meta, lines = _read(self._dir / "freq_lemma.tsv.gz")
            by_pos: dict[tuple[str, str], int] = {}
            any_pos: dict[str, int] = {}
            for line in lines:
                lemma, pos, n = line.split("\t")
                count = int(n)
                by_pos[(lemma, pos)] = count
                any_pos[lemma] = any_pos.get(lemma, 0) + count
            total = int(meta["total"])
            self._lemma_any = _Table(any_pos, total, len(any_pos))
            self._lemma = _Table(by_pos, total, int(meta["types"]))
        return self._lemma

    def _forms(self) -> _Table:
        if self._form is None:
            self._form = self._simple("freq_form.tsv.gz")
        return self._form

    def _stems(self) -> _Table:
        if self._stem is None:
            self._stem = self._simple("freq_stem.tsv.gz")
        return self._stem

    def _tags(self) -> dict[str, int]:
        if self._tag is None:
            _, lines = _read(self._dir / "freq_tag.tsv.gz")
            uni: dict[str, int] = {}
            bi: dict[tuple[str, str], int] = {}
            followed: dict[str, int] = {}
            for line in lines:
                tag, nxt, n = line.split("\t")
                if nxt:
                    bi[(tag, nxt)] = int(n)
                    followed[tag] = followed.get(tag, 0) + int(n)
                elif tag != BOS:             # the start of a line is no outcome
                    uni[tag] = int(n)
            self._bigram = bi
            self._followed = followed
            self._tag_total = sum(uni.values())
            self._tag = uni
        return self._tag

    # -- queries ----------------------------------------------------------- #

    def lemma_logp(self, lemma: str, pos: Optional[str] = None) -> float:
        """Log-probability that a running word belongs to ``lemma``.

        ``lemma`` is the dictionary form: a nominal stem, or a root with its
        preverbs fused by sandhi (``Agam``). DCS files a causative or class-10
        verb under its ``-ay`` stem (``kAray``, ``cintay``). With ``pos`` (one
        of ``sktwords.types.POS``) only that word class is counted: finite
        verbs, participles, absolutives and infinitives share ``verb``.
        """
        table = self._lemmas()
        key = canon_lemma(lemma)
        if pos is None:
            return self._lemma_any.logp(key)
        return table.logp((key, _LEMMA_POS.get(pos, pos)))

    def lemma_count(self, lemma: str, pos: Optional[str] = None) -> int:
        table = self._lemmas()
        key = canon_lemma(lemma)
        if pos is None:
            return self._lemma_any.counts.get(key, 0)
        return table.counts.get((key, _LEMMA_POS.get(pos, pos)), 0)

    def form_logp(self, form: str) -> float:
        """Log-probability of an un-sandhied inflected word (``rAmas``, ``punar``)."""
        table = self._forms()
        if form.endswith("H"):
            body = canon_form(form[:-1] + "s")[:-1]
            return max(table.logp(body + "s"), table.logp(body + "r"))
        return table.logp(canon_form(form))

    def form_count(self, form: str) -> int:
        table = self._forms()
        if form.endswith("H"):
            body = canon_form(form[:-1] + "s")[:-1]
            return max(table.counts.get(body + "s", 0), table.counts.get(body + "r", 0))
        return table.counts.get(canon_form(form), 0)

    def stem_logp(self, stem: str) -> float:
        """Log-probability of ``stem`` among non-final compound members.

        The key is the member as it stands in the compound before sandhi:
        ``mahA`` (not ``mahat``), ``rAja``, ``kfta``, ``manas``, and with the
        final a pada can end in: ``vAk``, ``dik``, ``zaw``. Prefixes that DCS
        splits off count as members too: ``a``, ``an``, ``su``, ``sa``.
        """
        return self._stems().logp(canon_form(stem))

    def stem_count(self, stem: str) -> int:
        return self._stems().counts.get(canon_form(stem), 0)

    def tag_logp(self, tag: str, prev_tag: Optional[str] = None) -> float:
        """Log-probability of a coarse tag, given the tag before it if any.

        Tags come from `coarse_tag`; `BOS` and `EOS` stand for the edges of a
        line (``tag_logp(tag, BOS)`` for the first word, ``tag_logp(EOS, tag)``
        after the last). Smoothing is additive over the closed tag set `TAGS`,
        so the probabilities after any ``prev_tag`` sum to 1 and an unseen
        transition scores ``log(ALPHA / (N(prev_tag) + ALPHA * len(TAGS)))``,
        ``N`` being the number of transitions counted out of ``prev_tag``.
        """
        uni = self._tags()
        size = len(TAGS)
        if prev_tag is None:
            return math.log((uni.get(tag, 0) + ALPHA) / (self._tag_total + ALPHA * size))
        pair = self._bigram.get((prev_tag, tag), 0)
        return math.log((pair + ALPHA) / (self._followed.get(prev_tag, 0) + ALPHA * size))

    def unseen_logp(self, table: str) -> float:
        """The score of an item absent from ``lemma``, ``form`` or ``stem``."""
        t = {"lemma": self._lemmas, "form": self._forms, "stem": self._stems}[table]()
        if table == "lemma":
            t = self._lemma_any
        return math.log(ALPHA / t.denominator)


_default: Optional[Freq] = None


def get_freq() -> Freq:
    """The shared `Freq` over the packaged resources."""
    global _default
    if _default is None:
        _default = Freq()
    return _default
