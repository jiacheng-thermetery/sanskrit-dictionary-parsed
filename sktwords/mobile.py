"""A small, stable API for graphical interfaces: text in, JSON text out.

Three functions, each returning a JSON string (pure ASCII, so that it can be handed
to a JavaScript engine unchanged) and none of them ever raising:

``analyze_json(text, options_json="{}")``
    Options: ``scheme`` ("auto" or one of `cli.SCHEMES`), ``script`` ("iast" or
    "devanagari", the script of the Sanskrit in the answer), ``k`` (divisions
    considered, default 3). The answer::

        {"ok": true, "state": "ok" | "empty" | "no_sanskrit" | "no_analysis",
         "message": str,              # a sentence for the reader; "" when state is "ok"
         "input": str, "script": str, "warnings": [str], "lines": [LINE], "elapsed_ms": int}
        {"ok": false, "error": str}   # a sentence for the reader

    ``LINE`` is what `render.render_json` gives for one sentence (a printed line that
    has a danda in it gives several) with these additions: ``source_line``, the index of
    the printed line it comes from; ``scheme``, the input script it was read in ("" when
    none was recognised); ``guessed``, true when that script was detected and gives the
    line other letters than IAST would, so that the reader should be told; and on every
    segmentation a ``view``.

    Text from books and browsers has typographic marks that no romanisation knows. They
    are replaced before the analysis (`_clean`: an apostrophe is an avagraha, quotation
    marks and dashes separate words), and ``input`` keeps what was typed.

    An unexpected failure, here and in the other two functions, has a third key,
    ``detail``: the exception, for a log and not for the reader.

``warm_up()``
    Loads everything the first analysis needs:
    ``{"ok": true, "version": str, "load_ms": int}``.

``info_json()``
    ``{"ok": true, "version", "schemes": [{"id", "label"}], "scripts": [{"id", "label"}],
    "sources": {id: name}, "monier_williams": bool, "data_present": bool}``. It does not
    wait for an analysis that is running.

The ``view`` of a segmentation holds what `render.render_text` prints for it, cut into
pieces an interface can lay out, and the readings `render_text` leaves out. All
strings are ready to show, Sanskrit in the chosen script::

    {"plausible": bool,               # render_text would name it as "other division"
     "words": [{"label": str,         # the word in the padaccheda, members joined by "-"
                "parts": [str],       # the label at its joints
                "printed": str,       # the letters of the line it covers
                "within": str,        # the printed group of letters it is fused into, or ""
                "compound": bool,
                "members": [MEMBER],  # the members before the last
                "last": HEAD}]}       # the word itself, or a compound's last member
    HEAD    {"label", "analysed": bool, "readings": [READING]}    # best first
    READING {"lemma", "tag",          # dictionary form; its gender or class
             "parse", "parse_long",   # as render_text abbreviates it; spelled out
             "shown": bool,           # render_text prints it by default (first, "or" lines)
             "meaning": {"text", "source", "of"} | null,   # "of": the root, when the
                                      # meaning is that of the root and not of the word
             "rows": [ROW]}
    ROW     {"form", "kind", "role", "label", "gloss", "repeats": bool}
            {"kind": "derivation", "text"}     # how the member before it is derived
            # "repeats": the gloss is the text of "meaning"
    MEMBER  {"label", "analysed", "lemma", "gloss", "notes": [str], "others": [{"lemma", "gloss"}]}
"""

from __future__ import annotations

import ast
import json
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from typing import Optional

from . import __version__

__all__ = ["analyze_json", "warm_up", "info_json", "MAX_CHARS", "MAX_LINES"]

MAX_CHARS = 3000        # longer input is refused with a sentence that says so
MAX_LINES = 24
DEFAULT_K, MAX_K = 3, 8
_OR_LINES = 2           # the "or" lines render_text prints by default (max_readings=3)
_CACHE_SIZE = 24        # analysed lines kept, so that a change of script costs nothing
# Words tried per request before it is given up. 3000 characters of real text need 330,000
# at most; a line of one repeated letter needs millions and would block the analyser.
MAX_WORK = 500_000

SCHEME_LABELS = {
    "auto": "Detect automatically", "iast": "IAST (rāmaḥ)", "deva": "Devanagari (रामः)",
    "slp1": "SLP1 (rAmaH)", "hk": "Harvard-Kyoto (rAmaH)", "iso": "ISO 15919 (rāmaḥ)",
    "itrans": "ITRANS (raamaH)", "velthuis": "Velthuis (raama.h)", "wx": "WX (rAmaH)",
}
SCRIPTS = {"iast": "iast", "devanagari": "deva", "deva": "deva"}
SOURCES = {
    "dcs": "Digital Corpus of Sanskrit",
    "builtin": "this program's own glossary",
    "dhatupatha": "Dhātupāṭha, the traditional list of roots",
    "mw": "Monier-Williams",
}
ROLES = {
    "prefix": "prefix", "augment": "augment", "reduplication": "reduplication",
    "root": "root", "stem": "stem", "member": "member", "vikarana": "class sign",
    "secondary": "verb suffix", "krt": "primary suffix", "taddhita": "secondary suffix",
    "ending": "ending",
}

_lock = threading.Lock()
_engine = None
_cache: "OrderedDict[tuple, tuple]" = OrderedDict()


class _Refused(Exception):
    """An input or a state the reader must be told about; the text is for the reader."""


def _dump(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=True, separators=(",", ":"))


def _fail(exc: BaseException, sentence: str) -> str:
    """A failed answer: ``sentence`` for the reader, the exception for the log."""
    if isinstance(exc, _Refused):
        return _dump({"ok": False, "error": str(exc)})
    return _dump({"ok": False, "error": sentence, "detail": f"{type(exc).__name__}: {exc}"})


def _get_engine():
    """The shared engine; the caller holds the lock."""
    global _engine
    if _engine is None:
        from . import setup_data
        if not setup_data.vidyut_data_present():
            raise _Refused("The Sanskrit data is not installed, so nothing can be analysed.")
        from .engine import Engine
        _engine = Engine()
        _count_work(_engine.segmenter)
    return _engine


_work = 0       # words tried since the request began; guarded by the lock


class _TooMuch(BaseException):
    """The work of a request has passed its limit. No Exception, so that nothing in the
    engine takes it for a word that cannot be read."""


def _count_work(segmenter) -> None:
    """Let the sandhi splitter stop with `_TooMuch` after MAX_WORK words."""
    inner = getattr(segmenter, "_add_candidates", None)
    if inner is None:
        return                  # SimpleSegmenter, which tries nothing

    def counted(*args):
        global _work
        _work += 1
        if _work > MAX_WORK:
            raise _TooMuch
        return inner(*args)
    segmenter._add_candidates = counted


# --------------------------------------------------------------------------- #
# the view: render_text's content in pieces
# --------------------------------------------------------------------------- #

_LONG = {
    "nom.": "nominative", "acc.": "accusative", "ins.": "instrumental", "instr.": "instrumental",
    "dat.": "dative", "abl.": "ablative", "gen.": "genitive", "loc.": "locative",
    "voc.": "vocative", "sg.": "singular", "du.": "dual", "pl.": "plural",
    "m.": "masculine", "f.": "feminine", "n.": "neuter",
    "1st": "first person", "2nd": "second person", "3rd": "third person",
}
_ABBREV = re.compile(r"(?<![\w.])(?:" + "|".join(re.escape(k) for k in _LONG) + r")(?![\w.])")


def _spell_out(parse: str) -> str:
    """``nom./acc. sg.`` -> ``nominative/accusative singular``."""
    return _ABBREV.sub(lambda m: _LONG[m.group(0)], parse)


def _split_lemma(a, ctx, lemma: str) -> tuple[str, str]:
    """The lemma column as (dictionary form, the gender or class written after it)."""
    head = ctx.d((a.stem or a.lemma) if a.pos == "participle" else a.lemma)
    if a.pos in ("nominal", "participle", "indeclinable", "stem"):
        if lemma.startswith(head):
            return head, lemma[len(head):].strip()
        return lemma, ""
    # a verb: "vi-ava-√lok 1P (vyavalok)"
    root, _, rest = lemma.partition(" ")
    return root, rest


def _reading_meaning(a, ctx) -> Optional[dict]:
    """The one meaning to show for a reading: the ``means`` line of render_text, else the
    gloss of the stem or root that render_text shows among the morphemes."""
    from . import render as R
    own = R._meaning(a)
    if own:
        return {"text": ctx.en(own[0]), "source": own[1], "of": ""}
    for m in a.morphemes:
        if m.kind in ("stem", "root") and m.gloss:
            source = next((g.source for g in a.glosses if g.text == m.gloss), "")
            of = "√" + ctx.d(a.root or m.form) if m.kind == "root" else ""
            return {"text": ctx.en(m.gloss), "source": source, "of": of}
    if a.glosses:
        g = a.glosses[0]
        of = "√" + ctx.d(a.root) if a.root and g.headword == a.root else ""
        return {"text": ctx.en(g.text), "source": g.source, "of": of}
    return None


def _reading(a, ctx, lemma: str, parse: str, shown: bool) -> dict:
    from . import render as R
    meaning = _reading_meaning(a, ctx)
    rows = []
    for m in a.morphemes:
        if m.kind == "derivation":
            if m.label:
                rows.append({"kind": "derivation", "text": ctx.en(m.label)})
            continue
        gloss = ctx.en(m.gloss)
        rows.append({"form": ctx.d(m.form), "kind": m.kind, "role": ROLES.get(m.kind, m.kind),
                     "label": R._label_col(m, ctx), "gloss": gloss,
                     "repeats": bool(gloss and meaning and gloss == meaning["text"])})
    form, tag = _split_lemma(a, ctx, lemma)
    return {"lemma": form, "tag": tag, "parse": parse, "parse_long": _spell_out(parse),
            "shown": shown, "meaning": meaning, "rows": rows}


def _fold(readings: list, ctx) -> list[tuple]:
    """render._collapse, with a reading that stands for each line: [(analysis, lemma, parse,
    the readings folded into the line)]."""
    from . import render as R
    groups: dict[tuple, list] = {}
    for a in readings:
        groups.setdefault(R._group_key(a), []).append(a)
    out = []
    for members in groups.values():
        if len(members) > 1 and any(m.case for m in members):
            cases: dict = {}
            for m in members:
                seen = cases.setdefault(m.gender, [])
                if m.case not in seen:
                    seen.append(m.case)
            by_cases: dict[tuple, list] = {}
            for g, cs in cases.items():
                by_cases.setdefault(tuple(cs), []).append(g)
            parts = [[m for m in members if m.gender in gs] for gs in by_cases.values()]
        else:
            parts = [members[:1]]
        for part in parts:
            for lemma, parse in R._collapse(part, ctx):
                out.append((part[0], lemma, parse, part))
    return out


def _head(tok, ctx, label: str) -> dict:
    from . import render as R
    if not tok.analyses:
        return {"label": label, "analysed": False, "readings": []}
    best = tok.analyses[0]
    readings = [_reading(best, ctx, *R._reading_parts(best, ctx), True)]
    lines = _fold(R._alternatives(tok, False), ctx)[:_OR_LINES]
    taken = {id(best)} | {id(a) for line in lines for a in line[3]}
    rest = [a for a in R._alternatives(tok, True) if id(a) not in taken]
    readings += [_reading(a, ctx, lemma, parse, True) for a, lemma, parse, _ in lines]
    seen = {(r["lemma"], r["tag"], r["parse"]) for r in readings}
    for a, lemma, parse, _ in _fold(rest, ctx):
        r = _reading(a, ctx, lemma, parse, False)
        if (r["lemma"], r["tag"], r["parse"]) not in seen:
            readings.append(r)
    return {"label": label, "analysed": True, "readings": readings}


def _member(tok, ctx) -> dict:
    """A member before the last: what render_text puts on its row, and its other readings."""
    from . import render as R
    from .types import Token

    def row(a) -> tuple[str, str]:
        one = Token(tok.surface, tok.pada, tok.start, tok.end, [a], True)
        _, form, gloss = R._member_name(one, ctx)
        return form.strip("()"), ctx.en(gloss)

    label = ctx.d(tok.pada)
    if not tok.analyses:
        return {"label": label, "analysed": False, "lemma": "", "gloss": "", "notes": [],
                "others": []}
    best = tok.analyses[0]
    lemma, gloss = row(best)
    seen, others = {(lemma, gloss)}, []
    for a in tok.analyses[1:]:
        r = row(a)
        if r not in seen:
            seen.add(r)
            others.append({"lemma": r[0] or label, "gloss": r[1]})
    return {"label": label, "analysed": True, "lemma": lemma, "gloss": gloss,
            "notes": [ctx.en(m.label) for m in best.morphemes
                      if m.kind == "derivation" and m.label],
            "others": others}


def _chunks(res, scheme: Optional[str]) -> list[tuple[int, int, str]]:
    """The printed groups of letters: (start, end, spelling), offsets into ``res.slp1``.

    The spelling is the typed one (saMjaya) where it differs from the normalised
    text (saYjaya) only by its anusvaras."""
    from . import translit
    from .engine import to_slp1
    out, pos = [], 0
    chunks = res.slp1.split(" ")
    typed = [t for t in re.split(r"\s+", res.input) if t]
    typed = [re.sub(r"[^A-Za-z']+", "", to_slp1(t, scheme)) for t in typed]
    typed = typed if len(typed) == len(chunks) else chunks
    for c, t in zip(chunks, typed):
        out.append((pos, pos + len(c), t if translit.homorganic_anusvara(t) == c else c))
        pos += len(c) + 1
    return out


def _view(res, seg, ctx, chunks) -> dict:
    from . import render as R
    words = []
    for w in R._words(seg):
        start, end, last = w[0].start, w[-1].end, w[-1]
        printed, within = res.slp1[start:end], ""
        touched = [c for c in chunks if c[0] < end and c[1] > start]
        if touched and touched[0][0] == start and touched[-1][1] == end:
            printed = " ".join(c[2] for c in touched)
        elif touched:
            within = " ".join(c[2] for c in touched)
        label = R._word_label(w, ctx)
        parts = [ctx.d(t.pada) for t in w[:-1]]
        tail = ctx.pada(last.pada) if last.analyses or len(w) > 1 else ctx.d(last.pada)
        words.append({
            "label": label, "parts": parts + [tail],
            "printed": ctx.d(printed), "within": ctx.d(within), "compound": len(w) > 1,
            "members": [_member(t, ctx) for t in w[:-1]], "last": _head(last, ctx, tail),
        })
    best = res.segmentations[0]
    return {"plausible": seg is best or (best.score - seg.score <= R.OTHER_MARGIN
                                         and all(t.analyses for t in seg.tokens)),
            "words": words}


# --------------------------------------------------------------------------- #
# the three functions
# --------------------------------------------------------------------------- #


def _options(options_json: str) -> tuple[Optional[str], str, int]:
    from .cli import SCHEMES
    try:
        opts = json.loads(options_json or "{}")
    except (TypeError, ValueError, RecursionError):
        raise _Refused("The options of this request could not be read.") from None
    if not isinstance(opts, dict):
        raise _Refused("The options of this request could not be read.")
    scheme = opts.get("scheme") or "auto"
    scheme = "deva" if scheme == "devanagari" else scheme
    if scheme not in SCHEMES:
        raise _Refused(f"The input script {scheme!r} is not known.")
    script = opts.get("script") or "iast"
    if not isinstance(script, str) or script not in SCRIPTS:
        raise _Refused(f"The output script {script!r} is not known.")
    k = opts.get("k", DEFAULT_K)
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise _Refused("The number of divisions must be a whole number from 1 up.")
    return (None if scheme == "auto" else scheme), SCRIPTS[script], min(k, MAX_K)


# -- typographic marks -- #

_QUOTE_RUN = re.compile("['\u2018\u2019\u201b\u02b9\u02bb\u02bc\u02be\u02bf\u00b4\u2032\uff07]+")
_OPENING = "\u2018\u201b\u02bb"       # the ones word processors put at the start of a word
_E_O = "eo\u0113\u014d\u090f\u0913\u0947\u094b"     # after these an initial a is elided
_BARS = dict.fromkeys("\u00a6\u01c0\u2223\u2502\u2758", "|") | dict.fromkeys("\u01c1\u2016\u2225", "||")


def _in_word(ch: str) -> bool:
    return ch.isalnum() or unicodedata.category(ch)[:1] == "M" if ch else False


def _plain_mark(ch: str) -> str:
    """What stands for one character that is no apostrophe."""
    if " " <= ch <= "~" or "\u0900" <= ch <= "\u097f":
        return ch
    if ch in _BARS:
        return _BARS[ch]
    if ch in "\u2010\u2011":            # hyphens
        return "-"
    cat = unicodedata.category(ch)
    if cat == "Cf" or "\ufe00" <= ch <= "\ufe0f":
        return ""                       # soft hyphens, joiners, marks of direction, variants
    if cat[0] in "PZ" or cat in ("Cc", "Cs", "Sm", "Sc", "So", "No"):
        return " "
    return ch


def _plain_quotes(line: str) -> dict[int, tuple[int, str]]:
    """What stands for every run of apostrophes: {start: (end, text)}.

    Inside a word one is an avagraha (rāmo’pi), and at the start of a word too, unless it
    opens a quotation that is closed later. An opening mark (‘) is what a word processor
    makes of any apostrophe there: unclosed, it is an avagraha after e and o only
    (so ‘ham), where an initial a is elided. At the end of a word one closes a quotation.
    A straight one is left alone unless it is half of a pair."""
    out: dict[int, tuple[int, str]] = {}
    openers: list[tuple[int, bool, bool]] = []      # start, after e or o, an opening mark
    for m in _QUOTE_RUN.finditer(line):
        run, start, end = m.group(), m.start(), m.end()
        before, after = _in_word(line[start - 1:start]), _in_word(line[end:end + 1])
        straight = run.isascii()
        if before and after:
            out[start] = (end, "'" * len(run))
        elif after:
            elided = line[:start].rstrip()[-1:] in tuple(_E_O)
            opening = run[0] in _OPENING
            out[start] = (end, "" if opening and (len(run) > 1 or not elided) else "'" * len(run))
            if len(run) == 1:
                openers.append((start, elided, opening))
        else:
            pair = None
            if len(run) == 1:
                pair = next((o for o in reversed(openers) if not o[1]), None) or next(
                    (o for o in reversed(openers) if o[2]), None)
            if pair:
                openers.remove(pair)
                out[pair[0]] = (pair[0] + 1, "")
            out[start] = (end, run if straight and not pair else "")
    return out


def _clean(line: str) -> tuple[str, list[int]]:
    """``line`` without typographic marks, and where each character of it was in ``line``."""
    quotes = _plain_quotes(line)
    text, origin, i = [], [], 0
    while i < len(line):
        end, new = quotes.get(i) or (i + 1, _plain_mark(line[i]))
        text.append(new)
        origin += [min(i + j, end - 1) for j in range(len(new))]
        i = end
    return "".join(text), origin


def _as_typed(sentence: str, line: str, clean: str, origin: list[int], pos: int) -> tuple[str, int]:
    """A sentence of the cleaned line as it stands in ``line``, with the marks around it;
    and where the next one begins in ``clean``."""
    at = clean.find(sentence, pos)
    if at < 0 or not sentence:
        return sentence, pos

    def mark(ch: str) -> bool:
        return not (ch.isascii() and ch != "'" or ch.isspace() or _in_word(ch)
                    or ch in "\u0964\u0965" or ch in _BARS or _plain_mark(ch) == "")
    after = at + len(sentence)
    a, b = origin[at], origin[after - 1] + 1
    while a > 0 and mark(line[a - 1]):
        a -= 1
    while b < len(line) and mark(line[b]):
        b += 1
    return line[a:b], after


_FOREIGN = re.compile("[^\\x00-\\x7f\u0900-\u097f\u0300-\u036f\u00c0-\u00ff\u0100-\u017f"
                      "\u1e00-\u1eff]")


def _detect(text: str) -> Optional[str]:
    """`engine.detect_scheme`, which knows no script for a text with one foreign letter:
    such letters are then left out."""
    from .engine import detect_scheme
    found = detect_scheme(text)
    if found is None and _FOREIGN.search(text):
        found = detect_scheme(_FOREIGN.sub(" ", text))
    return found


def _line_scheme(line: str, whole: Optional[str]) -> Optional[str]:
    """The scheme of one line of a passage: its own, but a line without any special
    letter ("Atha") is read like the passage it stands in."""
    return whole if whole and whole != "deva" and line.isascii() else _detect(line)


def _guess_matters(line: str, scheme: Optional[str]) -> bool:
    """Whether reading ``line`` in the detected scheme gives other letters than IAST would.

    A plain "gacchati" is detected as Harvard-Kyoto and is the same word in both."""
    from .engine import to_slp1
    return scheme not in (None, "iast", "deva") and to_slp1(line, scheme) != to_slp1(line, "iast")


_UNREAD = re.compile(r"could not read (.+) \(read as (.+); --scheme names the input script\)")


def _plain_warning(w: str, line: str) -> str:
    """An engine warning in the reader's terms: without the command line, and without
    characters that only the conversion of ``line`` has produced."""
    m = _UNREAD.fullmatch(w)
    if not m:
        return w
    scheme = SCHEME_LABELS.get(m.group(2), m.group(2)).split(" (")[0]
    typed = [c for c in ast.literal_eval(f"[{m.group(1)}]") if c in line]
    if typed:
        return (f"could not read {', '.join(map(repr, typed))} (read as {scheme}; the input "
                "script can be set by hand)")
    return (f"part of this could not be read as {scheme}; if it is written in another way, "
            "choose the input script by hand")


_DAMAGED = "a damaged character in this text was left out"


def _analyse_line(line: str, scheme: Optional[str], k: int) -> tuple[list, list[str]]:
    key = (line, scheme, k)
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    engine = _get_engine()
    results = engine.analyze(line, scheme=scheme, k=k)
    warnings = [_plain_warning(w, line) for w in engine.warnings]
    if results and engine.segmenter_name == "SimpleSegmenter":
        warnings.append("the sandhi splitter could not be loaded: words are not divided "
                        "inside a printed group of letters")
    _cache[key] = (results, warnings)
    while len(_cache) > _CACHE_SIZE:
        _cache.popitem(last=False)
    return _cache[key]


def _analyse(text: str, options_json: str) -> dict:
    global _work
    scheme, script, k = _options(options_json)
    lines = [ln.strip() for ln in text.splitlines()]
    out = {"ok": True, "state": "ok", "message": "", "input": text,
           "script": "devanagari" if script == "deva" else script, "warnings": [], "lines": []}
    if not any(lines):
        out.update(state="empty", message="Type or paste a word or a line of Sanskrit.")
        return out
    if len(text) > MAX_CHARS or sum(map(bool, lines)) > MAX_LINES:
        raise _Refused(f"That is too long for one go. Please analyse at most {MAX_LINES} lines "
                       f"or {MAX_CHARS} characters at a time.")
    from . import render as R
    ctx = R._Ctx(script, False, False, None)
    cleaned = [_clean(ln) for ln in lines]
    whole = scheme or _detect("\n".join(c for c, _ in cleaned))
    read = False
    with _lock:
        _work = 0
        for i, (typed, (line, origin)) in enumerate(zip(lines, cleaned)):
            if not line.strip():
                continue
            sch = scheme or _line_scheme(line, whole)
            results, warnings = _analyse_line(line, sch, k)
            out["warnings"] += [w for w in warnings if w not in out["warnings"]]
            if "\ufffd" in typed and _DAMAGED not in out["warnings"]:
                out["warnings"].append(_DAMAGED)
            pos = 0
            for res in results:
                item = R.render_json(res, script=script)
                if line != typed:
                    item["input"], pos = _as_typed(res.input, typed, line, origin, pos)
                chunks = _chunks(res, sch)
                for seg, js in zip(res.segmentations, item["segmentations"]):
                    js["view"] = _view(res, seg, ctx, chunks)
                item.update(source_line=i, scheme=sch or "",
                            guessed=scheme is None and _guess_matters(line, sch))
                out["lines"].append(item)
                read = read or any(t.analyses for t in res.segmentations[0].tokens)
    if not out["lines"]:
        out.update(state="no_sanskrit",
                   message="There are no Sanskrit letters in this text, so there is nothing "
                           "to analyse.")
    elif not read:
        out.update(state="no_analysis",
                   message="None of this could be read as Sanskrit. If it is Sanskrit, check the "
                           "spelling, or choose the input script by hand.")
    return out


def analyze_json(text: str, options_json: str = "{}") -> str:
    """Analyse ``text``, one or more lines; see the module docstring for the answer."""
    t0 = time.perf_counter()
    try:
        if not isinstance(text, str):
            raise _Refused("The text of this request could not be read.")
        # half of a surrogate pair cannot be converted; it becomes a replacement mark
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
        out = _analyse(text, options_json)
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return _dump(out)
    except _TooMuch:
        return _dump({"ok": False, "error": "This takes too long to divide. Please analyse a "
                                            "shorter piece of it, or put spaces between its words."})
    except BaseException as exc:    # a panic of the Rust library is not an Exception
        return _fail(exc, "Something went wrong with this text. Try a shorter piece of it.")


def warm_up() -> str:
    """Load everything, so that the first analysis is as fast as the next ones."""
    global _work
    t0 = time.perf_counter()
    try:
        with _lock:
            engine = _get_engine()
            _work = 0
            # a finite verb, a participle, a compound: each loads tables of its own
            engine.analyze("dharmakzetre samavetA gacCanti", scheme="slp1", k=1)
            engine.vyakarana
            if engine.segmenter_name == "SimpleSegmenter":
                raise RuntimeError(f"no sandhi splitter: {engine.segmenter_error}")
        return _dump({"ok": True, "version": __version__,
                      "load_ms": round((time.perf_counter() - t0) * 1000)})
    except BaseException as exc:
        return _fail(exc, "The analyser could not be started.")


def info_json() -> str:
    """What this build is and what it supports."""
    try:
        from . import paths, setup_data
        from .cli import SCHEMES
        return _dump({
            "ok": True, "version": __version__,
            "schemes": [{"id": s, "label": SCHEME_LABELS.get(s, s)} for s in SCHEMES],
            "scripts": [{"id": "iast", "label": "IAST"},
                        {"id": "devanagari", "label": "Devanagari"}],
            "sources": SOURCES,
            "monier_williams": (paths.mw_dir() / "mw.sqlite").exists(),
            "data_present": bool(setup_data.vidyut_data_present()),
        })
    except BaseException as exc:
        return _fail(exc, "The analyser could not say what it supports.")
