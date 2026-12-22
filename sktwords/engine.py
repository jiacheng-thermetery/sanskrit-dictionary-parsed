"""The engine: text in, fully glossed `Result`s out.

`Engine.analyze` converts the input to SLP1, cuts it into sentences
(`translit.normalize`), asks a segmenter for the best divisions of each
sentence (`segment.Segmenter`, or `SimpleSegmenter` below when that is not
available) and then fills in, for every reading of every token,

* ``Analysis.glosses``: dictionary meanings, best first. For a nominal, an
  indeclinable or a compound member these are the senses of the lemma. For a
  verbal reading (finite verb, absolutive, infinitive, participle) the list
  holds, in this order: the meaning of the stem when a participle's stem is a
  word of its own (``yudDa`` "battle"), then the meaning of the prefixed verb as
  the dictionary lists it (``samave``), then the meaning of the bare root.
  Nothing is invented: when no dictionary has the word the list is empty.
* ``Analysis.morphemes``: `morphemes.breakdown`, with empty glosses of the root
  and the stem filled from the lexicon. A nominal whose stem is a compound the
  dictionary lists whole (avalokiteśvara, mahārāja) has its stem piece replaced
  by ``Morpheme(kind="member")`` entries, one per member of
  `Segmenter.split_compound` (label: the member's dictionary form, gloss: its
  meaning), followed by the ending; the whole word's meaning stays in
  ``glosses``. A member that is a verbal derivative is followed by a
  ``Morpheme(kind="derivation")`` whose label is the derivation in IAST
  (``<- ava-√lok "look at" + -ita (past passive participle)``) and whose form is
  the member. The same derivation entry ends the morphemes of a ``stem`` reading
  that is a verbal derivative (a member of a compound the segmenter split).
* ``Analysis.lexical``: whether the lemma (or stem) is listed in a dictionary.

`Engine.word` orders the readings by the corpus statistics of `freq.Freq`
(log P(reading | form), backed off to lemma frequency), the same weights as
the segmenter's reading ranking.

Everything heavy (kosha, lexicon, frequency tables, the segmenter, the
Vyakarana) is created on first use, so building an `Engine` is cheap.

`SimpleSegmenter` is a deliberately small stand-in with the same contract as
`segment.Segmenter`: it never splits inside a printed chunk, it only undoes the
pausa-to-sandhi changes of a word's last sound.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Optional

from . import labels, translit
from .lexicon import is_meta_sense, is_name_sense, split_senses, tag_pos
from .types import Analysis, Gloss, Morpheme, Result, Segmentation, Token

__all__ = ["Engine", "SimpleSegmenter", "build_caches", "pausa_candidates"]

_DELIMS = re.compile(r"[|.\u0964\u0965;!?0-9]+")
# Sentence marks of a scheme in which "." is a letter sign (ITRANS .a .N .h, Velthuis .r .m):
# there a full stop ends a sentence only before a space or at the end.
_DELIMS_DOTTED = re.compile(r"[|\u0964\u0965;!?0-9]+|\.+(?=\s|$)")
_DOTTED = ("itrans", "velthuis")
# Signs that only IAST has among the schemes vidyut confuses it with (ISO 15919 writes
# r̥ l̥ ē ō): ṛ ṝ ḷ ḹ, and e / o without a macron.
_IAST_ONLY = re.compile("[\u1e5b\u1e5d\u1e37\u1e39eo]")
_VELTHUIS = re.compile(r"(?:^|[a-z~\"])\.[rlmhntds]|\.[rl](?:[a-z]|$)|\"s|~n|(?:^|[^a-zA-Z])\.a")


def delimiters(scheme: Optional[str]) -> "re.Pattern[str]":
    """The pattern of the sentence marks of text typed in ``scheme``."""
    return _DELIMS_DOTTED if scheme in _DOTTED else _DELIMS


def detect_scheme(text: str) -> Optional[str]:
    """Name of the script of ``text``, detected without its dandas and digits.

    A devanagari danda inside romanised text makes the detector answer
    "Devanagari"; the sentence marks are therefore blanked before detecting
    (a "." only before a space or at the end: inside a word it is a letter
    sign of Velthuis or ITRANS). vidyut's answer is then corrected in two
    cases: text read as ISO 15919 that has a letter only IAST spells so (ṛ,
    ḷ, e or o without a macron) is IAST written with ṁ for the anusvara, and
    lowercase text read as Harvard-Kyoto that has Velthuis signs (.r .m .n
    "s ~n) is Velthuis.
    """
    from vidyut.lipi import detect
    blanked = _DELIMS_DOTTED.sub(" ", text)
    found = detect(blanked)
    name = next((n for n, sch in translit._SCHEMES.items() if sch == found), None)
    if name == "iso" and _IAST_ONLY.search(text.lower()):
        return "iast"
    if name == "hk" and not re.search(r"[A-Z]", text) and _VELTHUIS.search(text):
        return "velthuis"
    return name


_OM = re.compile(r"(?<![A-Za-z])AUM")


def to_slp1(text: str, scheme: Optional[str] = None) -> str:
    """`translit.to_slp1` with `detect_scheme` as the detector.

    vidyut writes the syllable om (IAST oṃ / om, ॐ) as ``AUM``, which the splitter
    would read as ā + ū + m; a word that starts with it is respelled ``oM`` (the
    printed anusvara) when the input was not SLP1 to begin with.
    """
    scheme = scheme or detect_scheme(text)
    out = translit.to_slp1(text, scheme)
    if scheme != "slp1":
        out = _OM.sub("oM", out)
    return out


# --------------------------------------------------------------------------- #
# SimpleSegmenter
# --------------------------------------------------------------------------- #

_VOICED_FINALS = {"g": "k", "q": "w", "d": "t", "b": "p"}


def pausa_candidates(chunk: str) -> list[str]:
    """The un-sandhied words that a printed chunk could stand for, most likely first.

    Only the last sound is considered. ``rAmaH`` -> rAmas, rAmar; ``rAmo`` ->
    rAmas, rAmo; ``rAmaS`` (before c) -> rAmas, rAmar; ``tAMS`` -> tAn;
    ``vAk`` -> vAk, vAg; ``tad`` -> tad, tat; ``rAma`` -> rAma, rAmas.
    """
    c = chunk
    out: list[str] = []

    def add(x: str) -> None:
        if x and x not in out:
            out.append(x)

    if not c:
        return out
    last, base = c[-1], c[:-1]
    if last == "H":
        add(base + "s")
        add(base + "r")
    elif last == "M":
        add(base + "m")
    elif last == "o":
        add(base + "as")
        add(c)
    elif last in "aA":
        add(c)
        add(c + "s")
    elif last == "r":
        add(c)
        add(base + "s")
    elif last in "Szs":
        add(c if last == "s" else base + "s")
        add(base + "r")
    elif last in _VOICED_FINALS:
        add(c)
        add(base + _VOICED_FINALS[last])
    elif last in "kwtp":
        add(c)
        add(base + {"k": "g", "w": "q", "t": "d", "p": "b"}[last])
    else:
        add(c)
    m = re.search(r"M[Ssz]$", c)
    if m:  # -ns before a sibilant: tAMS ca -> tAn; the other candidates are junk then
        out = [c[: m.start()] + "n"]
    return out


class SimpleSegmenter:
    """Segmenter that keeps every printed chunk whole. Same contract as `segment.Segmenter`."""

    name = "SimpleSegmenter"
    UNKNOWN = -20.0

    def __init__(self, morph=None, freq=None, data_dir=None):
        if morph is None:
            from .morph import Morph
            morph = Morph(data_dir)
        self.morph = morph
        self.freq = freq

    def _chunk_options(self, chunk: str) -> list[tuple[str, list[Analysis]]]:
        """(pada, readings) for every candidate pada of the chunk that has readings."""
        found = []
        for cand in pausa_candidates(chunk):
            readings = self.morph.analyze(cand)
            if readings:
                found.append((cand, sorted(readings, key=lambda a: -a.score)))
        return found

    def segment(self, text: str, k: int = 3) -> list[Segmentation]:
        if not text or not text.strip() or k <= 0:
            return []
        spans = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
        options = []
        for s, e in spans:
            chunk = text[s:e]
            options.append(self._chunk_options(chunk.replace("'", "")) or None)

        def build(choice: list[int]) -> Segmentation:
            tokens, total = [], 0.0
            for (s, e), opts, ci in zip(spans, options, choice):
                chunk = text[s:e]
                if opts is None:
                    tokens.append(Token(chunk, chunk, s, e, []))
                    total += self.UNKNOWN
                else:
                    pada, readings = opts[ci]
                    tokens.append(Token(chunk, pada, s, e, [replace(a) for a in readings]))
                    total += readings[0].score
            return Segmentation(tokens=tokens, score=total)

        base = [0] * len(spans)
        variants = [(build(base).score, 0, base)]
        n = 1
        for i, opts in enumerate(options):
            for j in range(1, len(opts or [])):
                ch = list(base)
                ch[i] = j
                variants.append((build(ch).score - 0.01 * j, n, ch))
                n += 1
        first, rest = variants[0], sorted(variants[1:], key=lambda v: (-v[0], v[1]))
        return [build(ch) for _, _, ch in [first] + rest[: max(0, k - 1)]]


# --------------------------------------------------------------------------- #
# Engine
# --------------------------------------------------------------------------- #

_VERBAL = ("verb", "absolutive", "infinitive", "participle")
# Forms the grammar derives from one root and the language uses as forms of its homonym:
# the perfect Asa, AsuH ... of as "to throw" (class 4) is the perfect "was" of as "to be"
# (class 2), whose own perfect the grammar makes from BU (A. 2.4.52); the meaning is
# that of the class named here.
_IN_USE_AS = {("as", "lit"): 2}
_COMPOUND_PREFIXES = frozenset(("su", "dus", "dur", "duz", "sa"))
MIN_SPLIT_STEM = 5     # a stem shorter than this is never sent to split_compound


def _key(a: Analysis) -> tuple:
    return (a.pos, a.pada, a.lemma, a.stem, a.root, a.gana, a.prefixes, a.secondary, a.krt,
            a.tense, a.person, a.number, a.voice, a.pada_type, a.gender, a.case)


class Engine:
    """Analyse Sanskrit text. See the module docstring.

    ``Engine(data_dir=None, *, segmenter=None, morph=None, lexicon=None, freq=None)``
    builds nothing; the first call to `analyze` or `word` loads what it needs.
    `segmenter_name` tells which segmenter ended up in use (``"Segmenter"``, or
    ``"SimpleSegmenter"`` when the real one could not be built).
    """

    FILLED = 2000       # glossed readings kept; past that `analyze` starts the caches anew

    def __init__(self, data_dir=None, *, segmenter=None, morph=None, lexicon=None, freq=None):
        self.data_dir = data_dir
        self._segmenter = segmenter
        self._morph = morph
        self._lexicon = lexicon
        self._freq = freq
        self._vyakarana = None
        self._fill_cache: dict[tuple, Analysis] = {}
        self._split_cache: dict[str, Optional[list[Morpheme]]] = {}
        self._splitting = False   # inside _split_members: members of members stay whole
        self.segmenter_name: Optional[str] = type(segmenter).__name__ if segmenter else None
        self.segmenter_error: Optional[str] = None
        self.warnings: list[str] = []   # what the last `analyze` could not read in its input

    # -- lazy parts --------------------------------------------------------- #

    @property
    def morph(self):
        if self._morph is None:
            from .morph import Morph
            self._morph = Morph(self.data_dir, gender_hint=self.lexicon.genders)
        return self._morph

    @property
    def freq(self):
        if self._freq is None:
            from .freq import get_freq
            self._freq = get_freq(self.data_dir)
        return self._freq

    @property
    def lexicon(self):
        if self._lexicon is None:
            from .lexicon import Lexicon
            self._lexicon = Lexicon(self.data_dir)
        return self._lexicon

    @property
    def segmenter(self):
        if self._segmenter is None:
            try:
                from .segment import Segmenter
                self._segmenter = Segmenter(morph=self.morph, freq=self._freq,
                                            data_dir=self.data_dir)
                self.segmenter_name = "Segmenter"
            except Exception as exc:  # import or construction failed
                self.segmenter_error = f"{type(exc).__name__}: {exc}"
                self._segmenter = SimpleSegmenter(self.morph, self._freq, self.data_dir)
                self.segmenter_name = "SimpleSegmenter"
        elif self.segmenter_name is None:
            self.segmenter_name = type(self._segmenter).__name__
        return self._segmenter

    @property
    def vyakarana(self):
        if self._vyakarana is None:
            from vidyut.prakriya import Vyakarana
            self._vyakarana = Vyakarana(log_steps=True, nlp_mode=True)
        return self._vyakarana

    # -- public ------------------------------------------------------------- #

    def analyze(self, text: str, scheme: Optional[str] = None, k: int = 3) -> list[Result]:
        """One `Result` per sentence of ``text`` (a printed line in any supported script)."""
        self._trim_caches()
        scheme = scheme or detect_scheme(text)
        slp1 = to_slp1(text, scheme)
        bad = translit.unreadable(slp1, text)
        self.warnings = []
        if bad:
            # a letter the scheme has no value for is reported, and the rest of the line
            # is still read (the letter is no sentence mark)
            self.warnings.append(
                "could not read " + ", ".join(repr(c) for c in bad)
                + f" (read as {scheme or 'unknown script'}; --scheme names the input script)")
            slp1 = "".join(" " if c in bad else c for c in slp1)
        if scheme in ("iast", "iso"):
            foreign = sorted({c for c in text.lower() if c in "fqwxz"})
            if foreign:
                # IAST and ISO 15919 have no such letters: the words that contain them are
                # most likely not Sanskrit, and their analysis is a guess
                what = (f"the letter {foreign[0]} is" if len(foreign) == 1
                        else "the letters " + ", ".join(foreign) + " are")
                self.warnings.append(f"{what} not used in {scheme.upper()}: words with "
                                     f"{'it' if len(foreign) == 1 else 'them'} are probably "
                                     "not Sanskrit")
        sentences = translit.normalize(slp1)
        typed = self._typed_sentences(text, scheme, len(sentences))
        results = []
        for i, chunks in enumerate(sentences):
            line = " ".join(chunks)
            segs = self.segmenter.segment(line, k) or []
            if not segs:
                segs = [Segmentation([Token(line, line, 0, len(line), [])], -20.0)]
            for seg in segs:
                for tok in seg.tokens:
                    if not tok.analyses and tok.pada:
                        tok.analyses = self._restored(tok.pada)
                    tok.analyses = [self.fill(a) for a in tok.analyses]
            results.append(Result(input=typed[i] if typed else line, slp1=line,
                                  segmentations=segs))
        return results

    def word(self, word: str, scheme: Optional[str] = None) -> list[Analysis]:
        """Readings of one un-sandhied word, best first, glossed.

        The word is taken as a pada: a final visarga or anusvara is read as the
        kosha has it (``rAmaH`` as rAmas / rAmar, ``rAmam`` as is).
        """
        slp1 = to_slp1(word.strip(), scheme)
        slp1 = translit.homorganic_anusvara(re.sub(r"[^\w']+", "", slp1).replace("'", ""))
        if not slp1:
            return []
        readings = list(self.morph.analyze(slp1))
        if not readings and slp1.endswith("M"):
            readings = list(self.morph.analyze(slp1[:-1] + "m"))
        ranked = sorted(((self._word_score(slp1, a), i, a) for i, a in enumerate(readings)),
                        key=lambda x: (-x[0], x[1]))
        return [self.fill(replace(a, score=sc)) for sc, _, a in ranked]

    # -- helpers ------------------------------------------------------------ #

    def _trim_caches(self) -> None:
        """Keep a long session from growing without end; only time is lost."""
        if max(len(self._fill_cache), len(self._split_cache)) > self.FILLED:
            self._fill_cache.clear()
            self._split_cache.clear()
        trim = getattr(self._morph, "trim_caches", None)
        if trim is not None:
            trim()

    def _restored(self, pada: str) -> list[Analysis]:
        """Readings of the pada the segmenter restored for a stretch it could not read.

        The padaccheda shows that pada; when the morphology knows it (or its pausa
        spelling), its readings are given rather than ``no analysis``.
        """
        try:
            for cand in [pada] + [c for c in pausa_candidates(pada) if c != pada]:
                found = list(self.morph.analyze(cand))
                if found:
                    return sorted(found, key=lambda a: -self._word_score(cand, a))
        except Exception:
            pass
        return []

    def _word_score(self, form: str, a: Analysis) -> float:
        """Context-free rank of one reading of a word looked up alone.

        Where the corpus reading table has the form, log P(reading | form) leads
        (the weights of the segmenter's `_rank_readings`); otherwise the reading's
        lemma frequency and Morph's prior decide.
        """
        from .segment import (RANK_LEMMA, RANK_PRIOR, RANK_READING, RANK_READING_KEEP,
                              RANK_READING_PRIOR)
        try:
            freq = self.freq
            lemma = RANK_LEMMA * freq.lemma_logp(a.lemma, a.pos)
            rp = freq.analysis_logp(a.pada or form, a)
        except Exception:               # no corpus tables: Morph's own order
            return a.score
        if rp is not None:
            return RANK_READING * rp + RANK_READING_KEEP * lemma + RANK_READING_PRIOR * a.score
        return lemma + RANK_PRIOR * a.score

    @staticmethod
    def _typed_sentences(text: str, scheme: Optional[str], n: int) -> Optional[list[str]]:
        """The sentences as the user typed them, when they can be told apart."""
        parts = []
        for part in delimiters(scheme).split(text):
            part = part.strip()
            if part and translit.normalize(to_slp1(part, scheme)):
                parts.append(part)
        return parts if len(parts) == n else None

    def fill(self, a: Analysis) -> Analysis:
        """A copy of ``a`` with glosses, morphemes and ``lexical`` filled in."""
        key = _key(a)
        hit = self._fill_cache.get(key)
        if hit is not None:
            return replace(hit, score=a.score, raw=a.raw)
        try:
            parts = self._breakdown(a)
        except Exception:
            parts = []
        glosses, lexical = self._glosses(a, parts)
        morphemes = self._fill_morphemes(a, parts, glosses)
        morphemes = self._members(a, morphemes, glosses)
        out = replace(a, glosses=glosses, morphemes=morphemes, lexical=lexical)
        self._fill_cache[key] = out
        return replace(out)

    def _root_glosses(self, a: Analysis) -> list[Gloss]:
        lex = self.lexicon
        if a.root:
            gana = _IN_USE_AS.get((a.root, a.tense), a.gana) if not a.prefixes else a.gana
            found = lex.root_gloss(a.root, gana, a.prefixes)
        else:
            found = lex.lookup(a.lemma, "verb")
        if not found:
            return []
        # keep the prefixed verb's own meaning and the bare root's
        if len(found) > 2:
            found = [found[0], found[-1]]
        out = []
        for g in found:
            if all(g.text != o.text for o in out):
                out.append(g)
        return out

    def _glosses(self, a: Analysis, parts: list[Morpheme]) -> tuple[list[Gloss], bool]:
        lex = self.lexicon
        pos = a.pos
        glosses: list[Gloss] = []
        if pos in ("nominal", "indeclinable"):
            glosses = [g for g in lex.lookup(a.lemma, pos, a.gender)
                       if not is_meta_sense(g.text)][:3]
            if pos == "indeclinable" and getattr(a.raw, "kind", None) == "taddhita":
                # an adverb made here (brAhmaRavat "like a brahmin"): a dictionary entry of
                # the same spelling counts only if it is an indeclinable too
                glosses = [g for g in glosses if tag_pos(g.grammar) == "indeclinable"]
            lexical = bool(glosses) or lex.has(a.lemma, pos)
        elif pos == "stem" and a.krt and a.root:
            # a verbal derivative as a member (gupta-, avalokita-): the meaning of the
            # derivative where it is a word in use, then the verb's
            root_g = self._root_glosses(a)
            hint = " ".join(g.text for g in root_g)
            stem_g = [g for g in lex.stem_gloss(a.stem or a.lemma, "participle", None, hint=hint)
                      if "q.v." not in g.text][:2]
            glosses = stem_g + root_g
            lexical = bool(stem_g) or bool(root_g) or lex.has(a.lemma)
        elif pos == "stem":
            glosses = [g for g in lex.lookup(a.lemma, "stem") if not is_meta_sense(g.text)][:3]
            if not glosses and a.stem and a.stem != a.lemma:
                glosses = [g for g in lex.lookup(a.stem, "stem")
                           if not is_meta_sense(g.text)][:3]
            lexical = bool(glosses) or lex.has(a.lemma)
        elif pos in _VERBAL:
            stem_g: list[Gloss] = []
            root_g = self._root_glosses(a)
            if pos == "participle" and a.stem:
                hint = " ".join(g.text for g in root_g)
                stem_g = [g for g in lex.stem_gloss(a.stem, "participle", a.gender, hint=hint)
                          if "q.v." not in g.text and not g.text.startswith(("pr. p.", "p. p."))][:2]
            if a.secondary and "causative" in a.secondary and a.root:
                cg = self._causative_gloss(a, parts)
                if cg:
                    root_g = cg + root_g
            glosses = stem_g + root_g
            lexical = bool(stem_g) or lex.has(a.lemma, "verb") or bool(root_g)
        else:
            lexical = False
        return glosses, lexical

    def _causative_gloss(self, a: Analysis, parts: list[Morpheme]) -> list[Gloss]:
        """The prefixed causative as a dictionary lists it (samarpay), if it does."""
        from .morph import join_prefixes
        root_form = next((m.form for m in parts if m.kind == "root" and m.form), a.root)
        try:
            cand = join_prefixes(a.prefixes, root_form) + "ay"
        except Exception:
            return []
        return self.lexicon.lookup(cand, "verb")[:1]

    def _breakdown(self, a: Analysis) -> list[Morpheme]:
        from .morphemes import breakdown
        return breakdown(a, self.vyakarana, self.lexicon)

    def _fill_morphemes(self, a: Analysis, parts: list[Morpheme],
                        glosses: list[Gloss]) -> list[Morpheme]:
        lex = self.lexicon
        in_use = _IN_USE_AS.get((a.root, a.tense)) if a.root and not a.prefixes else None
        for m in parts:
            if in_use and m.kind == "root":
                bare = lex.root_gloss(a.root, in_use)
                m.gloss = bare[-1].text if bare else m.gloss
            m.gloss = re.sub(r",(?=\S)", ", ", m.gloss)
            if m.gloss:
                continue
            if m.kind == "root" and a.root:
                bare = lex.root_gloss(a.root, a.gana)
                if bare:
                    m.gloss = bare[-1].text
            elif m.kind == "stem":
                if a.pos in ("nominal", "indeclinable", "stem") and glosses:
                    m.gloss = glosses[0].text
                elif a.stem:
                    sg = lex.stem_gloss(a.stem, a.pos, a.gender) if a.pos == "participle" else []
                    if sg:
                        m.gloss = sg[0].text
        return parts

    # -- compound members ----------------------------------------------------- #

    def _members(self, a: Analysis, parts: list[Morpheme],
                 glosses: list[Gloss]) -> list[Morpheme]:
        """Members of a lexicalised compound in place of the stem piece; derivations.

        See the module docstring. A reading that is not a plain nominal, or whose
        stem `Segmenter.split_compound` does not divide, is returned as it is.
        """
        if a.pos == "stem" and a.krt and a.root:
            line = self._derivation(a, parts, glosses)
            if line is not None and not any(m.kind == "derivation" for m in parts):
                return parts + [line]
            return parts
        named = bool(glosses) and all(is_name_sense(g.text) for g in glosses)
        if a.pos == "stem" and not a.krt:
            # a compound member that is itself a compound (prajYApAramitA-, karmavipAka-):
            # its own members, as for a whole word; for one with no meaning of its own, or
            # only a name (cakranemi- "name of a mother"), they say what it is
            stem = a.lemma or a.stem
            at = next((i for i, m in enumerate(parts) if m.kind == "stem"), None)
            if at is None or not stem or len(stem) < MIN_SPLIT_STEM:
                return parts
            if glosses and not named and (self._splitting or self._krt_stem(stem)):
                # sADana-, samADi-: a derivative, not a compound; and a member of a member
                # is not divided again
                return parts
            members = self._split_members(stem, strict=bool(glosses))
            if not members:
                return parts
            return parts[:at] + [replace(m) for m in members] + parts[at + 1:]
        if a.pos != "nominal" or a.krt or a.secondary or any(m.kind == "taddhita" for m in parts):
            # a secondary derivative is cut into base + suffix already (anDa + vat)
            return parts
        at = next((i for i, m in enumerate(parts) if m.kind == "stem"), None)
        stem = a.stem or a.lemma
        if at is None or not stem or len(stem) < MIN_SPLIT_STEM:
            return parts
        derivative = self._krt_reading(a.pada, stem)
        if derivative is not None:
            # a kṛt derivative (sADana: √sAD + lyuṭ; samADi: sam-A-√DA + ki), not a compound
            # of homographs (sa-aDana, sama-ADi): the derivation is shown under the stem
            filled = self.fill(derivative)
            line = self._derivation(filled, filled.morphemes, filled.glosses)
            return parts[:at + 1] + ([line] if line is not None else []) + parts[at + 1:]
        members = self._split_members(stem)
        if not members and a.gender == "f" and stem[-1:] in ("A", "I"):
            # the feminine of a compound adjective (mahAPalA, viSAlAkzI): its members
            members = self._split_members(stem[:-1] + "a")
        if not members and not glosses:
            # no dictionary has the word (pracCannagupta): members found less strictly
            members = self._split_members(stem, strict=False)
        if not members:
            return parts
        return parts[:at] + [replace(m) for m in members] + parts[at + 1:]

    def _split_members(self, stem: str, strict: bool = True) -> Optional[list[Morpheme]]:
        """Member (and derivation) morphemes of a stem the dictionary lists whole, cached.

        ``strict=False`` is for a stem no dictionary explains (see
        `Segmenter.split_compound`)."""
        ck = stem if strict else stem + "\x00loose"
        if ck in self._split_cache:
            return self._split_cache[ck]
        out: Optional[list[Morpheme]] = None
        split = getattr(self.segmenter, "split_compound", None)
        nested, self._splitting = self._splitting, True
        try:
            out = self._split_uncached(stem, strict, split)
        finally:
            self._splitting = nested
        self._split_cache[ck] = out
        return out

    def _split_uncached(self, stem: str, strict: bool, split) -> Optional[list[Morpheme]]:
        out: Optional[list[Morpheme]] = None
        if split is not None and not self._prefixed_derivative(stem):
            try:
                divisions = split(stem, 1) if strict else split(stem, 1, strict=False)
            except Exception:
                divisions = []
            if divisions:
                out = []
                for tok in divisions[0]:
                    if not tok.analyses:
                        out = None
                        break
                    out += self._member_morphemes(tok)
        return out

    def _krt_reading(self, pada: str, stem: str) -> Optional[Analysis]:
        """A reading of ``pada`` as a kṛt derivative whose stem is ``stem``, if Morph has one."""
        if not pada:
            return None
        try:
            found = self.morph.analyze(pada)
        except Exception:
            return None
        return next((r for r in found if r.stem == stem and r.krt and r.root and r.pos == "nominal"
                     and not set(r.prefixes) & _COMPOUND_PREFIXES), None)

    def _krt_stem(self, stem: str) -> bool:
        """True if Morph reads the member ``stem`` as a kṛt derivative of a root."""
        try:
            found = self.morph.stem_analyses(stem)
        except Exception:
            return False
        return any(r.stem == stem and r.krt and r.root
                   and not set(r.prefixes) & _COMPOUND_PREFIXES for r in found)

    def _prefixed_derivative(self, stem: str) -> bool:
        """True if ``stem`` is read as an upasarga + root + kṛt derivative (aDikAra, nirvARa).

        Such a word is a derivative, not a compound, however well its end looks like
        a word (aDi + kAra, nis + vARa). The compound prefixes su-, dus-, dur- are not
        upasargas in this sense (dur-gati stays a compound).
        """
        try:
            found = self.morph.stem_analyses(stem)
        except Exception:
            return False
        return any(r.stem == stem and r.krt and r.prefixes
                   and not set(r.prefixes) <= _COMPOUND_PREFIXES for r in found)

    def _member_morphemes(self, tok: Token) -> list[Morpheme]:
        a = tok.analyses[0]
        filled = self.fill(a)
        form = a.stem or a.lemma or tok.pada
        text = ""
        if filled.glosses:
            text = _first_sense(filled.glosses[0].text)
        if not text:
            text = next((m.gloss for m in filled.morphemes
                         if m.kind in ("stem", "root") and m.gloss), "")
        out = [Morpheme(tok.pada if tok.compound_with_next else form, "member",
                        labels.iast(form), text)]
        line = self._derivation(filled, filled.morphemes, filled.glosses)
        if line is not None:
            out.append(line)
        return out

    @staticmethod
    def _derivation(a: Analysis, parts: list[Morpheme],
                    glosses: list[Gloss]) -> Optional[Morpheme]:
        """``<- ava-√lok "look at" + -ita (past passive participle)`` for a verbal derivative."""
        root = next((m for m in parts if m.kind == "root"), None)
        suffix = next((m for m in parts if m.kind in ("krt", "taddhita")), None)
        if root is None or suffix is None or not (a.krt or a.root):
            return None
        pre = "".join(labels.iast(m.form) + "-" for m in parts if m.kind == "prefix")
        verb = next((g for g in glosses if g.source == "dhatupatha" or tag_pos(g.grammar) == "verb"),
                    None)
        sense = _first_sense(verb.text) if verb else _first_sense(root.gloss)
        lab = ""
        if "(" in suffix.label:
            lab = suffix.label[suffix.label.find("(") + 1:suffix.label.rfind(")")]
        text = f"<- {pre}√{labels.iast(a.root or root.form)}"
        if sense:
            text += f' "{sense}"'
        text += f" + -{labels.iast(suffix.form)}"
        if lab:
            text += f" ({lab})"
        return Morpheme(a.stem or a.lemma, "derivation", text, "")


def _first_sense(text: str) -> str:
    """The first sense of a definition without a leading "to " ("to look at" -> "look at")."""
    first = split_senses(text)[0] if text else ""
    return first[3:] if first.startswith("to ") else first


def build_caches(data_dir=None) -> dict[str, int]:
    """Build every cache the engine reads, so that the first run need not.

    The files go to ``<data>/cache``: ``tables`` (dictionary and corpus counts,
    see `freq.DiskTable`) and ``stems`` (`morph.build_stem_cache`). Those that
    are there and up to date are kept. They are the same bytes on every
    machine, except for the build statistics in ``stems/meta.json``. Returns
    the size of each file, by its path under ``cache``; raises OSError when
    they could not be written.
    """
    from . import paths
    from .freq import Freq
    from .lexicon import Lexicon
    from .morph import Morph
    base = Path(data_dir) if data_dir else paths.data_dir()
    freq = Freq(data_dir=base).load()
    freq._readings()
    tables = (*Lexicon(base).load(), *freq.tables())
    cache = base / "cache"
    if len(list((cache / "tables").glob("*.tab"))) < len(tables):
        raise OSError(f"the tables could not be written under {cache}")
    Morph(base).supplement
    return {f.relative_to(cache).as_posix(): f.stat().st_size
            for part in ("stems", "tables") for f in sorted((cache / part).rglob("*"))
            if f.is_file() and ".tmp-" not in f.as_posix()}
