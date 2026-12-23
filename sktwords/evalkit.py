"""Scoring a predicted segmentation against the DCS-derived evaluation sets.

The evaluation files (``eval/dcs_dev.jsonl``, ``eval/dcs_test.jsonl``) hold one
JSON object per line; `iter_eval` reads them. A prediction for a line is a list
of ``(pada, lemma)`` pairs, or ``(pada, lemma, compound_with_next)`` triples, in
text order, where every compound member is its own item. ``lemma`` may be one
string or several accepted keys (for example ``(analysis.lemma, analysis.stem,
analysis.root)``).

Two sets of word-level numbers are reported:

strict
    A predicted word is correct when it aligns (longest common subsequence)
    with a gold word of the same normalized form. Compounds must be split
    exactly as the gold splits them.

lenient
    As strict, and in addition a difference in *granularity* is forgiven: one
    predicted word that equals the sandhi-join of several consecutive gold
    members of one compound, or several predicted words whose sandhi-join
    equals one gold word, count as correct on both sides.

All conventions are documented in ``eval/README.md``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional, Sequence, Union

from .freq import fold_spelling

__all__ = [
    "GoldWord",
    "EvalLine",
    "LineScore",
    "iter_eval",
    "normalize_form",
    "normalize_lemma",
    "sandhi_join",
    "join_all",
    "score_line",
    "aggregate",
    "evaluate",
]

VOWELS = frozenset("aAiIuUfFxXeEoO")
_SHORT = frozenset("aiufx")
_LONG_OF = {"a": "A", "A": "A", "i": "I", "I": "I", "u": "U", "U": "U", "f": "F", "F": "F"}
_CLASS = {"a": "a", "A": "a", "i": "i", "I": "i", "u": "u", "U": "u", "f": "f", "F": "f", "x": "x", "X": "x"}
_A_PLUS = {"i": "e", "u": "o", "f": "ar", "x": "al", "e": "E", "E": "E", "o": "O", "O": "O"}
_SEMIVOWEL = {"i": "y", "u": "v", "f": "r", "x": "l"}
_VOICED = frozenset("gGNjJYqQRdDnbBmyrlvh")
_NASALS = frozenset("NYRnm")
_DEVOICE = {"g": "k", "q": "w", "d": "t", "b": "p"}
# A stem-final consonant that cannot end a pada, and what it becomes in pausa.
PADA_FINAL = {
    "c": "k", "C": "k", "j": "kw", "J": "k", "S": "kw", "z": "w", "h": "kw",
    "K": "k", "G": "k", "W": "w", "Q": "w", "T": "t", "D": "t", "P": "p", "B": "p",
}
_ASPIRATE = {"k": "G", "g": "G", "w": "Q", "q": "Q", "t": "D", "d": "D", "p": "B", "b": "B"}

# DCS and the kosha name the same pronoun stems differently.
_LEMMA_EQUIV = {
    "mad": "asmad", "tvad": "yuzmad", "ka": "kim", "tya": "tyad", "uB": "uBa",
    "ena": "enad",
}
_ENCLITICS = frozenset({"cit", "cana", "api"})
# The gold writes these words now with and now without the visarga of the
# nominative (sa / sas, eza / ezas, Bo / Bos); the pairs are one word.
_VISARGA_PAIRS = frozenset({"sa", "eza", "Bo"})


# --------------------------------------------------------------------------- #
# Normalization
# --------------------------------------------------------------------------- #

def normalize_form(form: str, member: bool = False) -> str:
    """Comparison key for an un-sandhied word.

    * word-final visarga, ``s`` and ``r`` all become ``H``;
    * word-final anusvara becomes ``m``;
    * anusvara before a stop or nasal becomes the homorganic nasal;
    * a word-final voiced stop is devoiced (``tad`` = ``tat``);
    * an initial avagraha is read as ``a``;
    * ``C`` after a vowel is doubled, ``ttr``/``ttv`` are simplified;
    * the whole words ``sa``, ``eza``, ``Bo`` equal ``sas``, ``ezas``, ``Bos``
      (the gold mixes the two spellings). A non-final compound member
      (``member=True``) is exempt: ``sa-`` "with" is a different word.
    """
    w = form.strip()
    if not w:
        return w
    if w[0] == "'":
        w = "a" + w[1:]
    w = w.replace("'", "")
    if not w:
        return w
    last = w[-1]
    if last == "M":
        w = w[:-1] + "m"
    elif last in _DEVOICE:
        w = w[:-1] + _DEVOICE[last]
    w = fold_spelling(w)
    if w[-1] in "sr" and len(w) > 1:
        w = w[:-1] + "H"
    elif not member and w in _VISARGA_PAIRS:
        w += "H"
    return w


def normalize_lemma(lemma: str) -> str:
    """Comparison key for a lemma.

    Spelling is folded as for forms (but a final ``s``/``r`` is kept), the
    pronoun stems are unified (``mad`` = ``asmad``, ``tvad`` = ``yuzmad``,
    ``ka`` = ``kim``), a final voiced stop is devoiced, and a final ``A`` is
    shortened so that a feminine stem in ``-A`` matches its masculine stem.
    """
    w = lemma.strip().replace("'", "")
    if not w:
        return w
    w = _LEMMA_EQUIV.get(w, w)
    if w[-1] == "M":
        w = w[:-1] + "m"
    w = fold_spelling(w)
    if w[-1] in _DEVOICE:
        w = w[:-1] + _DEVOICE[w[-1]]
    elif w[-1] == "A" and len(w) > 2:
        w = w[:-1] + "a"
    return w


# --------------------------------------------------------------------------- #
# Sandhi
# --------------------------------------------------------------------------- #

def _stop_final(stem: str, stop: str, r: str, right: str, out: list) -> None:
    """Outcomes for a pada-final stop of class ``stop`` (k, w, t or p) before ``right``."""
    voiced = {"k": "g", "w": "q", "t": "d", "p": "b"}[stop]
    nasal = {"k": "N", "w": "R", "t": "n", "p": "m"}[stop]
    if r in VOWELS:
        out.append((stem + voiced, right))
    elif r in _NASALS:
        out.append((stem + nasal, right))
        out.append((stem + voiced, right))
    elif r == "h":
        out.append((stem + voiced, _ASPIRATE[stop] + right[1:]))
        out.append((stem + voiced, right))
    elif stop == "t" and r in "cC":
        out.append((stem + "c", right))
    elif stop == "t" and r in "jJ":
        out.append((stem + "j", right))
    elif stop == "t" and r in "wW":
        out.append((stem + "w", right))
    elif stop == "t" and r in "qQ":
        out.append((stem + "q", right))
    elif stop == "t" and r == "l":
        out.append((stem + "l", right))
    elif stop == "t" and r == "S":
        out.append((stem + "c", "C" + right[1:]))
        out.append((stem + "c", right))
    elif r in _VOICED:
        out.append((stem + voiced, right))
    else:
        out.append((stem + stop, right))


def sandhi_join(left: str, right: str) -> list[tuple[str, str]]:
    """Every regular way of joining two un-sandhied words.

    Both words are SLP1 in kosha conventions (final ``s``/``r`` for visarga).
    Each result is ``(left', right')``: the two words as they appear once
    joined, so that ``left' + right'`` is the sandhied text. A vowel born from
    two vowels is put at the head of ``right'``. The plain concatenation
    (hiatus) is always the last result. The list is permissive: it holds the
    outcomes used between words and those used inside compounds.
    """
    if not left or not right:
        return [(left, right)]
    out: list[tuple[str, str]] = []
    l, r = left[-1], right[0]
    stem = left[:-1]
    prev = left[-2] if len(left) > 1 else ""

    if l in VOWELS:
        if r in VOWELS:
            if l in "aA":
                merged = "A" if r in "aA" else _A_PLUS[_CLASS.get(r, r)]
                out.append((stem, merged + right[1:]))
            elif l in _CLASS:
                if _CLASS.get(r) == _CLASS[l]:
                    out.append((stem, _LONG_OF.get(l, l) + right[1:]))
                else:
                    out.append((stem + _SEMIVOWEL[_CLASS[l]], right))
            elif l in "eo":
                if r == "a":
                    out.append((left, "'" + right[1:]))
                out.append((stem + "a", right))
                out.append((stem + ("ay" if l == "e" else "av"), right))
            elif l == "E":
                out.append((stem + "A", right))
                out.append((stem + "Ay", right))
            elif l == "O":
                out.append((stem + "Av", right))
                out.append((stem + "A", right))
        elif r == "C":
            out.append((left, "c" + right))
    elif l in "sr":
        if r in VOWELS:
            if l == "s" and prev == "a":
                if r == "a":
                    out.append((stem[:-1] + "o", "'" + right[1:]))
                else:
                    out.append((stem, right))
            elif l == "s" and prev == "A":
                out.append((stem, right))
            else:
                out.append((stem + "r", right))
        elif r in _VOICED:
            if l == "s" and prev == "a":
                out.append((stem[:-1] + "o", right))
            elif l == "s" and prev == "A":
                out.append((stem, right))
            elif r == "r":
                out.append((stem[:-1] + _LONG_OF.get(prev, prev), right))
            else:
                out.append((stem + "r", right))
        else:
            out.append((stem + "H", right))
            if r in "cC":
                out.append((stem + "S", right))
            elif r in "wW":
                out.append((stem + "z", right))
            elif r in "tT":
                out.append((stem + "s", right))
            elif r in "Szs":
                out.append((stem + r, right))
            elif r in "kKpP":
                # Inside compounds: namaskAra, nizkAma, catuzpad.
                out.append((stem + "s", right))
                out.append((stem + "z", right))
        if left in ("sas", "ezas", "syas") and r not in VOWELS:
            out.append((stem, right))
    elif l == "m":
        if r not in VOWELS:
            out.append((stem + "M", right))
    elif l == "n":
        if r in VOWELS:
            if prev in _SHORT:
                out.append((left + "n", right))
        elif r in "cC":
            out.append((stem + "MS", right))
        elif r in "wW":
            out.append((stem + "Mz", right))
        elif r in "tT":
            out.append((stem + "Ms", right))
        elif r in "jJ":
            out.append((stem + "Y", right))
        elif r == "S":
            out.append((stem + "Y", "C" + right[1:]))
            out.append((stem + "Y", right))
        elif r in "qQ":
            out.append((stem + "R", right))
        elif r == "l":
            out.append((stem + "l", right))
            out.append((stem + "M", right))
            out.append((stem + "Ml", right))
    elif l in "NR":
        if r in VOWELS and prev in _SHORT:
            out.append((left + l, right))
    elif l in "kgwqtdpb":
        stop = _DEVOICE.get(l, l)
        _stop_final(stem, stop, r, right, out)
    elif l in PADA_FINAL:
        for stop in PADA_FINAL[l]:
            _stop_final(stem, stop, r, right, out)
    if (left, right) not in out:
        out.append((left, right))
    return out


def join_all(words: Sequence[str], limit: int = 256) -> set[str]:
    """Sandhied strings obtainable by joining ``words`` in order (normalized).

    At most ``limit`` partial strings are carried from one word to the next.
    """
    if not words:
        return set()
    states = [("", words[0])]
    for nxt in words[1:]:
        new: dict[tuple[str, str], None] = {}
        for done, cur in states:
            for a, b in sandhi_join(cur, nxt):
                if len(new) >= limit:
                    break
                new[(done + a, b)] = None
        states = list(new)
    return {normalize_form(done + cur) for done, cur in states}


# --------------------------------------------------------------------------- #
# Evaluation files
# --------------------------------------------------------------------------- #

@dataclass
class GoldWord:
    form: str                      # un-sandhied, SLP1, kosha conventions
    lemma: str                     # SLP1
    upos: str = ""                 # DCS universal POS tag
    feats: dict = field(default_factory=dict)
    cpd: bool = False              # True for a non-final compound member
    lemma_alt: tuple[str, ...] = ()  # other accepted lemmas (bare root, causative base)


@dataclass
class EvalLine:
    id: str
    text: str                      # source text and chapter
    surface: str                   # the sandhied line, SLP1, chunks joined by spaces
    gold: list[GoldWord]


def iter_eval(path: Union[str, Path]) -> Iterator[EvalLine]:
    """Yield the lines of an evaluation file."""
    with open(path, encoding="utf-8") as f:
        for raw in f:
            raw = raw.strip()
            if not raw:
                continue
            obj = json.loads(raw)
            gold = [
                GoldWord(
                    form=g["form"],
                    lemma=g["lemma"],
                    upos=g.get("upos", ""),
                    feats=g.get("feats", {}),
                    cpd=bool(g.get("cpd", False)),
                    lemma_alt=tuple(g.get("lemma_alt", ())),
                )
                for g in obj["gold"]
            ]
            yield EvalLine(obj["id"], obj.get("text", ""), obj["surface"], gold)


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

@dataclass
class LineScore:
    n_gold: int
    n_pred: int
    matched: int            # strict: aligned words with equal forms
    gold_ok: int            # lenient: gold words covered
    pred_ok: int            # lenient: predicted words covered
    lemma_total: int        # strictly matched words that have a gold lemma
    lemma_ok: int
    exact: bool             # strict: the two sequences are identical
    exact_lenient: bool     # lenient: nothing left uncovered on either side
    flagged: bool = False   # matched / exact also required the compound flag (flags=True)

    @property
    def precision(self) -> float:
        return self.matched / self.n_pred if self.n_pred else 0.0

    @property
    def recall(self) -> float:
        return self.matched / self.n_gold if self.n_gold else 0.0

    @property
    def f1(self) -> float:
        return _f1(self.precision, self.recall)


def _f1(p: float, r: float) -> float:
    return 2 * p * r / (p + r) if p + r else 0.0


def _as_gold(g) -> GoldWord:
    if isinstance(g, GoldWord):
        return g
    return GoldWord(
        form=g["form"], lemma=g.get("lemma", ""), upos=g.get("upos", ""),
        feats=g.get("feats", {}), cpd=bool(g.get("cpd", False)),
        lemma_alt=tuple(g.get("lemma_alt", ())),
    )


def _kosha_final(form: str) -> str:
    """A predicted word in the shape `sandhi_join` expects (no visarga, no anusvara)."""
    w = form.strip()
    if w.endswith("H"):
        return w[:-1] + "s"
    if w.endswith("M"):
        return w[:-1] + "m"
    return w


def _lemma_keys(lemma) -> set[str]:
    if lemma is None:
        return set()
    if isinstance(lemma, str):
        lemma = (lemma,)
    return {normalize_lemma(x) for x in lemma if x}


def _lcs(a: Sequence[str], b: Sequence[str]) -> list[tuple[int, int]]:
    """Index pairs of a longest common subsequence."""
    n, m = len(a), len(b)
    table = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        row, below = table[i], table[i + 1]
        for j in range(m - 1, -1, -1):
            row[j] = below[j + 1] + 1 if a[i] == b[j] else max(below[j], row[j + 1])
    pairs = []
    i = j = 0
    while i < n and j < m:
        if a[i] == b[j]:
            pairs.append((i, j))
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


_MAX_GROUP = 5


def _gap_credit(
    gold: list[GoldWord],
    gf: list[str],
    praw: list[str],
    pf: list[str],
    pflags: list[Optional[bool]],
) -> tuple[int, int]:
    """Best lenient cover of an unmatched stretch: (gold covered, predicted covered)."""
    n, m = len(gf), len(pf)
    if not n or not m:
        return 0, 0
    best = [[(0, 0)] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            cand = [best[i + 1][j], best[i][j + 1]]
            # One predicted word for several members of one gold compound.
            for k in range(2, min(_MAX_GROUP, n - i) + 1):
                if not gold[i + k - 2].cpd:
                    break
                if pf[j] in join_all([g.form for g in gold[i:i + k]]):
                    g2, p2 = best[i + k][j + 1]
                    cand.append((g2 + k, p2 + 1))
            # Several predicted words for one gold word: a compound the gold
            # keeps whole, or an indefinite such as kaScit = kas + cit.
            for k in range(2, min(_MAX_GROUP, m - j) + 1):
                if pflags[j + k - 2] is False and pf[j + k - 1] not in _ENCLITIC_KEYS:
                    break
                if gf[i] in join_all(praw[j:j + k]):
                    g2, p2 = best[i + 1][j + k]
                    cand.append((g2 + 1, p2 + k))
            best[i][j] = max(cand, key=lambda t: (t[0] + t[1], t[0]))
    return best[0][0]


_ENCLITIC_KEYS = frozenset(normalize_form(x) for x in _ENCLITICS)


def score_line(pred: Sequence, gold: Sequence, flags: bool = False) -> LineScore:
    """Compare one predicted segmentation with the gold words of one line.

    ``pred`` holds ``(pada, lemma)`` or ``(pada, lemma, compound_with_next)``
    items; ``gold`` holds `GoldWord` objects or the dicts of the JSONL file.

    With ``flags=True`` a word counts in the strict score (``matched``) and in
    ``exact`` only when its compound flag also agrees with the gold's ``cpd``
    (a prediction without a flag counts as ``False``). The lenient score and
    the lemma score are the same with or without it.
    """
    gwords = [_as_gold(g) for g in gold]
    gf = [normalize_form(g.form, g.cpd) for g in gwords]
    praw, pforms, plemmas, pflags = [], [], [], []
    for item in pred:
        flag = bool(item[2]) if len(item) > 2 and item[2] is not None else None
        praw.append(_kosha_final(item[0]))
        pforms.append(normalize_form(item[0], bool(flag)))
        plemmas.append(item[1] if len(item) > 1 else None)
        pflags.append(flag)

    pairs = _lcs(gf, pforms)
    lemma_total = lemma_ok = 0
    for i, j in pairs:
        accepted = _lemma_keys((gwords[i].lemma,) + tuple(gwords[i].lemma_alt))
        if not accepted:
            continue                         # no gold lemma to compare with
        lemma_total += 1
        if accepted & _lemma_keys(plemmas[j]):
            lemma_ok += 1

    gold_ok = pred_ok = len(pairs)
    bounds = [(-1, -1)] + pairs + [(len(gf), len(pforms))]
    for (i0, j0), (i1, j1) in zip(bounds, bounds[1:]):
        if i1 - i0 > 1 and j1 - j0 > 1:
            g_add, p_add = _gap_credit(
                gwords[i0 + 1:i1], gf[i0 + 1:i1],
                praw[j0 + 1:j1], pforms[j0 + 1:j1], pflags[j0 + 1:j1],
            )
            gold_ok += g_add
            pred_ok += p_add

    if flags:
        gkeys = [(f, g.cpd) for f, g in zip(gf, gwords)]
        pkeys = [(f, bool(c)) for f, c in zip(pforms, pflags)]
        strict_pairs = _lcs(gkeys, pkeys)
        exact = gkeys == pkeys
    else:
        strict_pairs = pairs
        exact = gf == pforms

    return LineScore(
        n_gold=len(gf),
        n_pred=len(pforms),
        matched=len(strict_pairs),
        gold_ok=gold_ok,
        pred_ok=pred_ok,
        lemma_total=lemma_total,
        lemma_ok=lemma_ok,
        exact=exact,
        exact_lenient=gold_ok == len(gf) and pred_ok == len(pforms),
        flagged=flags,
    )


def aggregate(scores: Iterable[LineScore], flags: bool = False) -> dict:
    """Corpus-level numbers (micro-averaged over words) from per-line scores.

    ``flags=True`` states that the scores were made by ``score_line(...,
    flags=True)`` (so strict and exact need the compound flag); it raises
    ValueError for a score that was not, and adds ``"flags": True`` to the
    result. Without it the numbers are as before.
    """
    scores = list(scores)
    if flags and not all(s.flagged for s in scores):
        raise ValueError("aggregate(flags=True) needs scores made with score_line(flags=True)")
    n_gold = sum(s.n_gold for s in scores)
    n_pred = sum(s.n_pred for s in scores)
    matched = sum(s.matched for s in scores)
    gold_ok = sum(s.gold_ok for s in scores)
    pred_ok = sum(s.pred_ok for s in scores)
    lemma_total = sum(s.lemma_total for s in scores)
    lemma_ok = sum(s.lemma_ok for s in scores)
    lines = len(scores)

    def ratio(a: int, b: int) -> float:
        return a / b if b else 0.0

    p, r = ratio(matched, n_pred), ratio(matched, n_gold)
    lp, lr = ratio(pred_ok, n_pred), ratio(gold_ok, n_gold)
    out = {
        "lines": lines,
        "gold_words": n_gold,
        "pred_words": n_pred,
        "precision": p,
        "recall": r,
        "f1": _f1(p, r),
        "sentence_exact": ratio(sum(s.exact for s in scores), lines),
        "lenient_precision": lp,
        "lenient_recall": lr,
        "lenient_f1": _f1(lp, lr),
        "lenient_sentence_exact": ratio(sum(s.exact_lenient for s in scores), lines),
        "lemma_accuracy": ratio(lemma_ok, lemma_total),
        "lemma_scored_words": lemma_total,
    }
    if flags:
        out["flags"] = True
    return out


def evaluate(
    path: Union[str, Path],
    segment: Callable[[str], Sequence],
    limit: Optional[int] = None,
    flags: bool = False,
) -> dict:
    """Run ``segment(surface)`` over an evaluation file and aggregate the scores.

    ``flags`` is passed to `score_line`.
    """
    scores = []
    for n, line in enumerate(iter_eval(path)):
        if limit is not None and n >= limit:
            break
        scores.append(score_line(segment(line.surface), line.gold, flags))
    return aggregate(scores, flags)
