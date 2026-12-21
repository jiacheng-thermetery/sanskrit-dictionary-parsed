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
  and the stem filled from the lexicon.
* ``Analysis.lexical``: whether the lemma (or stem) is listed in a dictionary.

Everything heavy (kosha, lexicon, frequency tables, the segmenter, the
Vyakarana) is created on first use, so building an `Engine` is cheap.

`SimpleSegmenter` is a deliberately small stand-in with the same contract as
`segment.Segmenter`: it never splits inside a printed chunk, it only undoes the
pausa-to-sandhi changes of a word's last sound.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Iterable, Optional

from . import translit
from .lexicon import is_meta_sense
from .types import Analysis, Gloss, Morpheme, Result, Segmentation, Token

__all__ = ["Engine", "SimpleSegmenter", "pausa_candidates"]

_DELIMS = re.compile(r"[|.\u0964\u0965;!?0-9]+")

def detect_scheme(text: str) -> Optional[str]:
    """Name of the script of ``text``, detected without its dandas and digits.

    A devanagari danda inside romanised text makes the detector answer
    "Devanagari"; the sentence marks are therefore blanked before detecting.
    """
    from vidyut.lipi import detect
    found = detect(_DELIMS.sub(" ", text))
    for name, sch in translit._SCHEMES.items():
        if sch == found:
            return name
    return None


def to_slp1(text: str, scheme: Optional[str] = None) -> str:
    """`translit.to_slp1` with `detect_scheme` as the detector."""
    return translit.to_slp1(text, scheme or detect_scheme(text))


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

    def __init__(self, data_dir=None, *, segmenter=None, morph=None, lexicon=None, freq=None):
        self.data_dir = data_dir
        self._segmenter = segmenter
        self._morph = morph
        self._lexicon = lexicon
        self._freq = freq
        self._vyakarana = None
        self._fill_cache: dict[tuple, Analysis] = {}
        self.segmenter_name: Optional[str] = type(segmenter).__name__ if segmenter else None
        self.segmenter_error: Optional[str] = None

    # -- lazy parts --------------------------------------------------------- #

    @property
    def morph(self):
        if self._morph is None:
            from .morph import Morph
            self._morph = Morph(self.data_dir)
        return self._morph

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
        scheme = scheme or detect_scheme(text)
        slp1 = to_slp1(text, scheme)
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
        readings.sort(key=lambda a: -a.score)
        return [self.fill(a) for a in readings]

    # -- helpers ------------------------------------------------------------ #

    @staticmethod
    def _typed_sentences(text: str, scheme: Optional[str], n: int) -> Optional[list[str]]:
        """The sentences as the user typed them, when they can be told apart."""
        parts = []
        for part in _DELIMS.split(text):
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
        out = replace(a, glosses=glosses, morphemes=morphemes, lexical=lexical)
        self._fill_cache[key] = out
        return replace(out)

    def _root_glosses(self, a: Analysis) -> list[Gloss]:
        lex = self.lexicon
        if a.root:
            found = lex.root_gloss(a.root, a.gana, a.prefixes)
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
            lexical = bool(glosses) or lex.has(a.lemma, pos)
        elif pos == "stem":
            glosses = [g for g in lex.lookup(a.lemma, "stem") if not is_meta_sense(g.text)][:3]
            if not glosses and a.stem and a.stem != a.lemma:
                glosses = [g for g in lex.lookup(a.stem, "stem")
                           if not is_meta_sense(g.text)][:3]
            lexical = bool(glosses) or lex.has(a.lemma)
        elif pos in _VERBAL:
            stem_g: list[Gloss] = []
            if pos == "participle" and a.stem:
                stem_g = [g for g in lex.stem_gloss(a.stem, "participle", a.gender)
                          if "q.v." not in g.text and not g.text.startswith(("pr. p.", "p. p."))][:2]
            root_g = self._root_glosses(a)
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
        return breakdown(a, self.vyakarana)

    def _fill_morphemes(self, a: Analysis, parts: list[Morpheme],
                        glosses: list[Gloss]) -> list[Morpheme]:
        lex = self.lexicon
        for m in parts:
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
