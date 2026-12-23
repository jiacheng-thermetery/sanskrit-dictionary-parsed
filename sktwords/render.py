"""Output: a `Result` as Whitaker-style text, or as a JSON-ready dict.

`render_text` layout for one sentence::

    dharmo rakṣati rakṣitaḥ
    = dharmaḥ | rakṣati | rakṣitaḥ

    dharmaḥ     dharma m.  nom. sg.
                  dharma  stem    law, duty, right conduct, merit
                  s       ending  su (nom. sg.)   (subject)
    rakṣati     √rakṣ 1P  3rd sg. present active
                  ...

* line 1 is the sentence as typed, line 2 the padaccheda (words joined by
  `` | ``, members of a compound by ``-``);
* one block per word: the pada (final ``s``/``r`` shown as visarga), the
  lemma with gender, or the root with class and voice, the parse in English
  (or in Sanskrit terms with ``sanskrit_labels``), then the morphemes (form,
  kind, label, meaning), then, when it adds something, the dictionary meaning of
  the whole lemma with its source in brackets;
* other readings of the same pada follow as ``or`` lines, readings that differ
  only in gender or case folded into one. A reading whose contextual score is
  more than HIDE_MARGIN below the best is hidden unless ``show_all`` is set
  (``skt --all``); a last line says how many were hidden;
* a gloss in the morpheme table is cut at GLOSS_MAX display columns (at a
  sense boundary where it can be, with an ellipsis); the full first dictionary
  entry is then on the ``means`` line;
* a compound the dictionary lists whole shows its members as ``member`` rows
  (dictionary form where it differs from the piece, meaning), and a member that
  is a verbal derivative is followed by one line ``<- ava-√lok "look at" + -ita
  (past passive participle)``;
* a compound is one block headed by the whole compound with an indented
  sub-block per member;
* an unreadable stretch is shown with ``no analysis``;
* a last line ``other division:`` names the next best division of the line,
  when it is a reading of its own (every word in it has an analysis) and
  scores at most OTHER_MARGIN below the best; otherwise there is none.

Everything Sanskrit is written in the chosen ``script`` (iast, deva, slp1, hk),
also the Sanskrit words inside a gloss, which the glossary marks as SLP1 in braces
(``(vocative {BagavaH})``).
Technical labels coming from `labels` and `morphemes` stay in IAST / English.
Columns are aligned by display width (combining marks count as zero).

`render_json` gives the same content as plain data, every Sanskrit string
both as SLP1 and in the chosen script. Its schema is documented there.
"""

from __future__ import annotations

import re
import textwrap
import unicodedata
from typing import Optional

from . import labels, translit
from .lexicon import split_senses
from .types import Analysis, Result, Segmentation, Token

__all__ = ["render_text", "render_json", "display_width", "SCHEMA", "HIDE_MARGIN", "GLOSS_MAX"]

SCHEMA = "sktwords.result/1"
_SCRIPTS = ("iast", "deva", "slp1", "hk")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_PAUSA = {"g": "k", "q": "w", "d": "t", "b": "p"}   # final voiced stop -> its pausa form
_MARKED = re.compile(r"\{([A-Za-z']+)\}")   # a Sanskrit word (SLP1) inside an English gloss
_VERBAL = ("verb", "absolutive", "infinitive", "participle")

OTHER_MARGIN = 6.0  # the next division is named only if it scores at most this below the best
HIDE_MARGIN = 8.0   # a reading scoring more than this below the best is hidden (not with show_all)
_AS_ONE = "; as one word: "
GLOSS_MAX = 80      # display columns of a gloss in the morpheme table
ELLIPSIS = "\u2026"
BRIEF_COL_MAX = 28    # brief mode: widest word and lemma columns (longer ones get a line)
BRIEF_PARSE_MAX = 44  # brief mode: the parse column is padded to at most this many columns
HANG_MIN = 30       # a gloss column narrower than this hangs under the form instead

# --------------------------------------------------------------------------- #
# display helpers
# --------------------------------------------------------------------------- #


def display_width(s: str) -> int:
    """Number of terminal cells ``s`` takes.

    Combining marks count 0, wide East Asian characters 2, and the consonant
    after a virama joins the cluster before it (क्ष is one cell).
    """
    w, joined = 0, False
    for ch in s:
        if unicodedata.category(ch) in ("Mn", "Me", "Mc", "Cf"):
            joined = ch in "\u094d\u09cd\u0acd\u0b4d"
            continue
        if joined and unicodedata.category(ch) == "Lo":
            joined = False
            continue
        joined = False
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def _pad(s: str, width: int) -> str:
    return s + " " * max(0, width - display_width(s))


def cap_gloss(text: str, limit: int = GLOSS_MAX) -> str:
    """``text`` cut to ``limit`` display columns: whole senses (split at ``;``) where
    the first fits, else at a word; an ellipsis marks the cut."""
    if display_width(text) <= limit:
        return text
    senses = split_senses(text)
    out = ""
    for sense in senses:
        cand = f"{out}; {sense}" if out else sense
        if display_width(cand + ELLIPSIS) > limit:
            break
        out = cand
    if out:
        return out + ELLIPSIS
    words, out = text.split(), ""
    for w in words:
        cand = f"{out} {w}" if out else w
        if display_width(cand + ELLIPSIS) > limit:
            break
        out = cand
    if not out:
        out = text[:limit - 1]
    return out.rstrip(" ,;:(") + ELLIPSIS


class _Style:
    """ANSI colours, applied only when asked."""

    CODES = {"bold": "1", "dim": "2", "yellow": "33", "cyan": "36", "red": "31"}

    def __init__(self, on: bool):
        self.on = on

    def __call__(self, text: str, kind: str) -> str:
        if not self.on or not text.strip():
            return text
        stripped = text.rstrip(" ")
        return f"\x1b[{self.CODES[kind]}m{stripped}\x1b[0m" + text[len(stripped):]


class _Ctx:
    def __init__(self, script: str, sanskrit_labels: bool, color: bool, width: Optional[int]):
        if script not in _SCRIPTS:
            raise ValueError(f"unknown script {script!r}; choose from {_SCRIPTS}")
        self.script = script
        self.sa = sanskrit_labels
        self.style = _Style(color)
        self.width = width

    def d(self, slp1: str) -> str:
        """SLP1 -> display script."""
        return translit.from_slp1(slp1, self.script) if slp1 else ""

    def en(self, text: str) -> str:
        """English text with its Sanskrit words (SLP1 in braces, ``{BagavaH}``) in the display script."""
        if not text or "{" not in text:
            return text
        return _MARKED.sub(lambda m: self.d(m.group(1)), text)

    def pada(self, p: str) -> str:
        """A pada as a reader expects it in isolation (in pausa): final s / r written as
        visarga, a final voiced stop unvoiced (kadAcid -> kadAcit, A. 8.4.56)."""
        if p and p[-1] in "sr" and len(p) > 1:
            p = p[:-1] + "H"
        elif p and p[-1] in _PAUSA and len(p) > 1:
            p = p[:-1] + _PAUSA[p[-1]]
        return self.d(p)

    def sa_label(self, iast_text: str) -> str:
        if self.script == "iast" or not iast_text:
            return iast_text
        return self.d(translit.to_slp1(iast_text, "iast"))


# --------------------------------------------------------------------------- #
# describing one reading
# --------------------------------------------------------------------------- #


def _root_part(a: Analysis, ctx: _Ctx) -> str:
    """``sam-ava-√i 2P``"""
    if not a.root:
        return ctx.d(a.lemma)
    pre = "".join(ctx.d(p) + "-" for p in a.prefixes)
    cls = f"{a.gana or ''}{a.pada_type or ''}"
    out = f"{pre}√{ctx.d(a.root)}"
    return f"{out} {cls}" if cls else out


def _case_text(a: Analysis, genders=None, cases=None) -> tuple[str, str]:
    """(gender text, case+number text), folding several genders / cases with a slash."""
    gs = genders if genders else ([a.gender] if a.gender else [])
    cs = cases if cases else ([a.case] if a.case else [])
    g = "/".join(labels.GENDER_EN[x] for x in gs if x)
    c = "/".join(labels.CASE_EN[x] for x in cs if x)
    n = labels.NUMBER_EN.get(a.number, "") if a.number else ""
    return g, " ".join(p for p in (c, n) if p)


def _reading_parts(a: Analysis, ctx: _Ctx, genders=None, cases=None) -> tuple[str, str]:
    """(lemma column, parse column) of one reading; genders / cases fold several readings."""
    g, cn = _case_text(a, genders, cases)
    if a.pos == "nominal":
        lemma = ctx.d(a.lemma) + (" " + g if g else "")
        parse = cn or a.label_en
        if a.krt and a.root:
            parse += f", {labels.krt_label(a.krt, a.tense, a.voice)} of {_root_part(a, ctx)}"
    elif a.pos == "indeclinable":
        lemma, parse = ctx.d(a.lemma), "indeclinable"
    elif a.pos == "stem":
        lemma, parse = ctx.d(a.lemma), "compound member"
    elif a.pos == "verb":
        lemma = _root_part(a, ctx)
        if a.prefixes:
            lemma += f" ({ctx.d(a.lemma)})"
        parse = a.label_en
    else:  # participle, absolutive, infinitive
        what = labels.krt_label(a.krt, a.tense, a.voice) if a.krt else a.pos
        if a.pos == "participle":
            lemma = ctx.d(a.stem or a.lemma)
            tail = " ".join(p for p in (g, cn) if p)
            parse = f"{what} of {_root_part(a, ctx)}" + (f", {tail}" if tail else "")
        else:
            lemma = _root_part(a, ctx)
            if a.prefixes:
                lemma += f" ({ctx.d(a.lemma)})"
            parse = what
    extra = [x for x in a.secondary if x not in parse]
    if extra:
        parse += " (" + ", ".join(extra) + ")"
    if ctx.sa and a.label_sa:
        parse = ctx.sa_label(a.label_sa)
    return lemma, parse


_SPECIES = re.compile(r"^(?:\[[^\]]*\]\s*)?(?:(?:name|title|N\.) of\b|a proper name\b|"
                      r"an? (?:kind|species|form|sort) of\b|[A-Z][a-z]+ [A-Za-z][a-z]+\b)")


def _members_meaning(a: Analysis, ctx: "_Ctx") -> Optional[str]:
    """For the one-line view of a word whose members the morphemes show and whose
    dictionary meaning is only a name, a plant or the like (mahAPalA "a kind of
    colocynth", viSAlAkzI "a form of Durgā"): the members' meanings, then that meaning
    as one word. (The full view shows the members on rows of their own.)"""
    members = [m for m in a.morphemes if m.kind == "member"]
    if len(members) < 2 or not a.glosses:
        return None
    if not all(_SPECIES.match(split_senses(g.text)[0]) for g in a.glosses if g.text):
        return None
    parts = " + ".join(f"{ctx.d(m.form)} {_short(m.gloss)}".strip() for m in members)
    return parts + _AS_ONE + a.glosses[0].text


def _meaning(a: Analysis) -> Optional[tuple[str, str]]:
    """(text, source) of the lemma's own dictionary meaning when it adds to the morphemes."""
    if not a.glosses:
        return None
    g = a.glosses[0]
    if a.pos in _VERBAL:
        if g.headword == a.root:
            return None
        return g.text, g.source
    if a.pos in ("nominal", "indeclinable", "stem"):
        if any(m.gloss == g.text and display_width(g.text) <= GLOSS_MAX for m in a.morphemes):
            return None
        return g.text, g.source
    return None


def _senses(text: str, n: int = 2) -> str:
    return "; ".join(split_senses(text)[:n]) if text else ""


def _brief_gloss(a: Analysis, ctx: "_Ctx") -> str:
    first = _members_meaning(a, ctx)
    if first is not None:
        return first
    if a.glosses:
        return _senses(a.glosses[0].text)
    for m in a.morphemes:
        if m.kind in ("root", "stem") and m.gloss:
            return _senses(m.gloss)
    return ""


def _label_col(m, ctx: Optional[_Ctx] = None) -> str:
    lab = m.label or ""
    if m.kind == "stem" and lab.endswith("(stem)"):
        return ""
    if m.kind == "member" and lab and " " not in lab:
        # a member's label is its dictionary form (IAST); shown only where it differs
        if lab == labels.iast(m.form):
            return ""
        return ctx.sa_label(lab) if ctx else lab
    return lab


def _wrap(text: str, first_col: int, ctx: _Ctx) -> list[str]:
    """Wrap ``text`` for a column starting at ``first_col``; continuation lines hang there."""
    if not ctx.width or not text:
        return [text]
    room = max(20, ctx.width - first_col)
    return textwrap.wrap(text, room, break_long_words=False) or [text]


def _hang(line: str, hang: int, ctx: _Ctx) -> list[str]:
    """Wrap one head line (it may carry colour codes) with a hanging indent."""
    plain = _ANSI.sub("", line)
    if not ctx.width or display_width(plain) <= ctx.width:
        return [line]
    if plain != line:  # colour: wrap the plain text, then colour nothing (keeps widths right)
        line = plain
    return textwrap.wrap(line, ctx.width, subsequent_indent=" " * hang,
                         break_long_words=False) or [line]


# --------------------------------------------------------------------------- #
# collapsing alternative readings
# --------------------------------------------------------------------------- #


def _group_key(a: Analysis) -> tuple:
    return (a.pos, a.lemma, a.stem, a.root, a.gana, a.prefixes, a.secondary, a.krt, a.tense,
            a.person, a.number, a.voice, a.pada_type)


def _collapse(readings: list[Analysis], ctx: _Ctx) -> list[tuple[str, str]]:
    """Fold readings that differ only in gender or case; return (lemma, parse) per line.

    Exact: cases are merged only across readings with the same gender, then genders
    only across readings with the same case list, so no combination is invented.
    """
    groups: dict[tuple, list[Analysis]] = {}
    for a in readings:
        groups.setdefault(_group_key(a), []).append(a)
    out = []
    for members in groups.values():
        rep = members[0]
        if len(members) == 1 or not any(m.case for m in members):
            out.append(_reading_parts(rep, ctx))
            continue
        by_gender: dict[Optional[str], list[str]] = {}
        for m in members:
            cs = by_gender.setdefault(m.gender, [])
            if m.case not in cs:
                cs.append(m.case)
        by_cases: dict[tuple, list] = {}
        for g, cs in by_gender.items():
            by_cases.setdefault(tuple(cs), []).append(g)
        for cs, gs in by_cases.items():
            out.append(_reading_parts(rep, ctx, genders=[g for g in gs if g],
                                      cases=[c for c in cs if c]))
    return out


# --------------------------------------------------------------------------- #
# blocks
# --------------------------------------------------------------------------- #


def _morph_lines(a: Analysis, indent: int, ctx: _Ctx) -> list[str]:
    rows = []
    for m in a.morphemes:
        if m.kind == "derivation":
            rows.append(None if not m.label else ctx.en(m.label))
        else:
            rows.append((ctx.d(m.form) or "-", m.kind, _label_col(m, ctx),
                         cap_gloss(ctx.en(m.gloss))))
    table = [r for r in rows if isinstance(r, tuple)]
    if not rows:
        return []
    w0 = max([display_width(r[0]) for r in table] + [0])
    w1 = max([len(r[1]) for r in table] + [0])
    w2 = max([display_width(r[2]) for r in table] + [0])
    st = ctx.style
    lines = []
    for row in rows:
        if row is None:
            continue
        if isinstance(row, str):        # a derivation: one line under its member
            for k, x in enumerate(_wrap(row, indent + 2, ctx)):
                lines.append(" " * (indent + 2) + st(x, "dim"))
            continue
        form, kind, label, gloss = row
        prefix = " " * indent + st(_pad(form, w0), "bold") + "  " + st(_pad(kind, w1), "dim") + "  "
        label_cell = _pad(label, w2) + ("  " if w2 else "")
        col = indent + w0 + 2 + w1 + 2 + display_width(label_cell)
        if ctx.width and gloss and col + HANG_MIN > ctx.width:
            # too narrow for a gloss column: the gloss hangs under the form
            lines.append((prefix + st(label_cell, "dim")).rstrip())
            lines += [" " * (indent + 2) + x for x in _wrap(gloss, indent + 2, ctx)]
            continue
        wrapped = _wrap(gloss, col, ctx) if gloss else [""]
        lines.append((prefix + st(label_cell, "dim") + wrapped[0]).rstrip())
        for extra in wrapped[1:]:
            lines.append(" " * col + extra)
    return lines


def _compact_gloss(a: Analysis) -> Optional[str]:
    """The meaning of an indeclinable whose only morpheme is its own stem, else None."""
    if a.pos != "indeclinable" or len(a.morphemes) != 1 or a.morphemes[0].kind != "stem":
        return None
    return a.morphemes[0].gloss or (a.glosses[0].text if a.glosses else None)


def _meaning_lines(a: Analysis, indent: int, ctx: _Ctx, force: bool = False) -> list[str]:
    m = (a.glosses[0].text, a.glosses[0].source) if force and a.glosses else _meaning(a)
    if not m:
        return []
    text, source = m
    text = ctx.en(text)
    tag = f" [{source}]"
    lead = "means  "
    col = indent + len(lead)
    wrapped = _wrap(text + tag, col, ctx)
    lines = [" " * indent + ctx.style(lead, "dim") + wrapped[0]]
    lines += [" " * col + w for w in wrapped[1:]]
    return lines


def _alternatives(tok: Token, show_all: bool) -> list[Analysis]:
    """The readings after the first that differ from it and are not hidden by HIDE_MARGIN."""
    best = tok.analyses[0]
    rest = [a for a in tok.analyses[1:]
            if (a.case, a.gender) != (best.case, best.gender) or _group_key(a) != _group_key(best)]
    if show_all:
        return rest
    return [a for a in rest if best.score - a.score <= HIDE_MARGIN and not _same_word(best, a)]


def _same_word(best: Analysis, a: Analysis) -> bool:
    """``a`` only explains the stem of the noun ``best`` as a derivative of a root
    (bhūti as the action noun of √bhū): the learner has the word already."""
    if best.pos != "nominal" or best.krt or not a.krt or not a.stem:
        return False
    return a.stem.rstrip("aAiI") == (best.stem or best.lemma).rstrip("aAiI")


def _word_block(tok: Token, ctx: _Ctx, padw: int, indent: int, max_readings: int,
                head: Optional[str] = None, show_all: bool = False,
                hidden: Optional[list] = None) -> list[str]:
    """One word: head line, morphemes, meaning, alternatives. ``indent`` is its left margin."""
    st = ctx.style
    label = head if head is not None else (ctx.pada(tok.pada) if tok.analyses else ctx.d(tok.pada))
    if not tok.analyses:
        return [" " * indent + st(_pad(label, padw), "bold")
                + st("no analysis", "red")]
    best = tok.analyses[0]
    lemma, parse = _reading_parts(best, ctx)
    compact = _compact_gloss(best)
    if compact is not None:
        compact = ctx.en(compact)
        # an indeclinable has nothing to cut: its meaning goes on the head line
        lemma = "" if best.lemma == tok.pada else lemma + "  "
        lines = _hang(" " * indent + st(_pad(label, padw), "bold") + lemma
                      + st(parse, "cyan") + "  " + cap_gloss(compact), indent + padw, ctx)
        if display_width(compact) > GLOSS_MAX:
            lines += _meaning_lines(best, indent + padw + 2, ctx, force=True)
    else:
        lines = _hang(" " * indent + st(_pad(label, padw), "bold") + lemma + "  "
                      + st(parse, "cyan"), indent + padw, ctx)
        inner = indent + padw + 2
        lines += _morph_lines(best, inner, ctx)
        lines += _meaning_lines(best, inner, ctx)
    # alternatives
    rest = _alternatives(tok, show_all)
    shown = 0
    collapsed = _collapse(rest, ctx)
    if hidden is not None:
        every = _collapse([a for a in tok.analyses[1:]
                           if (a.case, a.gender) != (best.case, best.gender)
                           or _group_key(a) != _group_key(best)], ctx)
        hidden.append(len(every) - min(len(collapsed), max(0, max_readings - 1)))
    for lm, parse_text in collapsed:
        if shown >= max(0, max_readings - 1):
            break
        lines += _hang(" " * indent + st(_pad("or", padw), "yellow") + lm + "  " + parse_text,
                       indent + padw, ctx)
        shown += 1
    return lines


def _words(seg: Segmentation) -> list[list[Token]]:
    """Group tokens into words: a compound's members form one group."""
    words, cur = [], []
    for t in seg.tokens:
        cur.append(t)
        if not t.compound_with_next:
            words.append(cur)
            cur = []
    if cur:
        words.append(cur)
    return words


def _word_label(word: list[Token], ctx: _Ctx) -> str:
    parts = [ctx.d(t.pada) for t in word[:-1]]
    last = word[-1]
    # a word nothing reads (computer) is shown as it stands, not put in pausa
    parts.append(ctx.pada(last.pada) if last.analyses or len(word) > 1 else ctx.d(last.pada))
    return "-".join(parts)


def _padaccheda(seg: Segmentation, ctx: _Ctx) -> str:
    return " | ".join(_word_label(w, ctx) for w in _words(seg))


def _first(text: str) -> str:
    """The first sense of a gloss, in quotes ("wheel")."""
    first = split_senses(text)[0] if text else ""
    return f'"{first}"' if first else ""


def _short(text: str) -> str:
    """The first sense of a gloss up to its first comma or bracket, in quotes."""
    first = split_senses(text)[0] if text else ""
    first = re.split(r",| \(", first)[0].strip()
    return f'"{first}"' if first else ""


def _member_name(t: Token, ctx: _Ctx) -> tuple[str, str, str]:
    """(member-, dictionary form if different, meaning) of a non-final compound member."""
    name = ctx.d(t.pada) + "-"
    if not t.analyses:
        return name, "", ""
    a = t.analyses[0]
    form = ""
    shown = a.stem if (a.krt and a.stem) else a.lemma     # a participle's dictionary form is its stem
    if shown and shown != t.pada:
        form = "(" + ctx.d(shown) + ")"
    gloss = ""
    members = [m for m in a.morphemes if m.kind == "member"]
    if members:
        # a member that is itself a compound with no meaning of its own (or only a
        # name): its members' meanings, then the name
        gloss = " + ".join(f"{ctx.d(m.form)} {_short(m.gloss)}".strip() for m in members)
        if a.glosses:
            gloss += _AS_ONE + a.glosses[0].text
        return name, form, gloss
    if a.glosses and any(m.kind == "derivation" for m in a.morphemes):
        gloss = a.glosses[0].text           # the prefixed verb's meaning, not the bare root's
    for m in ([] if gloss else a.morphemes):
        if m.gloss and m.kind in ("stem", "root"):
            gloss = m.gloss
            break
    if not gloss and a.glosses:
        gloss = a.glosses[0].text
    return name, form, gloss


def render_text(result: Result, *, script: str = "iast", brief: bool = False,
                max_readings: int = 3, show_alternatives: bool = True, color: bool = False,
                width: Optional[int] = None, sanskrit_labels: bool = False,
                show_all: bool = False) -> str:
    """The Whitaker-style text for ``result`` (see the module docstring).

    ``max_readings`` is the most readings shown per word (the first and the ``or``
    lines); ``show_all`` also shows the readings below HIDE_MARGIN.
    """
    ctx = _Ctx(script, sanskrit_labels, color, width)
    st = ctx.style
    lines = [result.input]
    if not result.segmentations:
        return "\n".join(lines) + "\n"
    best = result.segmentations[0]
    lines.append("= " + _padaccheda(best, ctx))
    lines.append("")
    words = _words(best)
    padw = max((display_width(_word_label(w, ctx)) for w in words), default=0) + 2
    hidden: list[int] = []
    if brief:
        lines += _brief_lines(words, ctx)
    else:
        for w in words:
            if len(w) == 1:
                lines += _word_block(w[0], ctx, padw, 0, max_readings, show_all=show_all,
                                     hidden=hidden)
                continue
            lines.append(st(_pad(_word_label(w, ctx), padw), "bold") + "compound")
            lines += _compound_members(w, ctx, padw, max_readings, show_all, hidden)
    n_hidden = sum(h for h in hidden if h > 0)
    if n_hidden and not show_all:
        lines.append("")
        lines.append(st(f"{n_hidden} less likely reading{'s' if n_hidden > 1 else ''} not shown"
                        " (--all shows them)", "dim"))
    if show_alternatives:
        first = _padaccheda(best, ctx)
        for other in result.segmentations[1:]:
            text = _padaccheda(other, ctx)
            if text == first:
                continue
            if (best.score - other.score <= OTHER_MARGIN
                    and all(t.analyses for t in other.tokens)):
                lines.append("")
                lines.append("other division: " + text)
            break
    return "\n".join(lines).rstrip() + "\n"


def _compound_members(word: list[Token], ctx: _Ctx, padw: int, max_readings: int,
                      show_all: bool = False, hidden: Optional[list] = None) -> list[str]:
    st = ctx.style
    indent = 2
    lines: list[str] = []
    members = [_member_name(t, ctx) for t in word[:-1]]
    w0 = max([display_width(m[0]) for m in members] + [display_width(ctx.pada(word[-1].pada))]) + 2
    w1 = max([display_width(m[1]) for m in members] + [0])
    inner = indent + padw  # members sit under the head's text column
    for t, (name, form, gloss) in zip(word, members):
        if not t.analyses:
            lines.append(" " * inner + st(_pad(name, w0), "bold") + st("no analysis", "red"))
            continue
        form_cell = _pad(form, w1) + ("  " if w1 else "")
        col = inner + w0 + display_width(form_cell)
        # a member that is a compound: its members and its meaning as one word
        gloss = cap_gloss(ctx.en(gloss), 2 * GLOSS_MAX if _AS_ONE in gloss else GLOSS_MAX)
        wrapped = _wrap(gloss, col, ctx) if gloss else [""]
        lines.append((" " * inner + st(_pad(name, w0), "bold") + form_cell + wrapped[0]).rstrip())
        lines += [" " * col + x for x in wrapped[1:]]
        for m in t.analyses[0].morphemes:
            if m.kind == "derivation" and m.label:
                lines += [" " * (inner + 2) + st(x, "dim")
                          for x in _wrap(ctx.en(m.label), inner + 2, ctx)]
    last = word[-1]
    lines += _word_block(last, ctx, w0, inner, max_readings, show_all=show_all, hidden=hidden)
    return lines


def _brief_lines(words: list[list[Token]], ctx: _Ctx) -> list[str]:
    rows = []
    for w in words:
        label = _word_label(w, ctx)
        tok = w[-1]
        if not tok.analyses:
            rows.append((label, "", "no analysis", ""))
            continue
        a = tok.analyses[0]
        lemma, parse = _reading_parts(a, ctx)
        if len(w) > 1:
            heads = [(t.analyses[0].lemma if t.analyses else t.pada) for t in w[:-1]]
            lemma = "-".join(ctx.d(h) for h in heads) + "-" + lemma
        rows.append((label, lemma, parse, ctx.en(_brief_gloss(a, ctx))))
    # a label or lemma wider than BRIEF_COL_MAX (a long compound) does not widen its
    # column: it stands on a line of its own and its row follows on the next
    w0 = min(max(display_width(r[0]) for r in rows), BRIEF_COL_MAX) + 2
    w1 = min(max(display_width(r[1]) for r in rows), BRIEF_COL_MAX) + 2
    w2 = min(max(display_width(r[2]) for r in rows), BRIEF_PARSE_MAX) + 2
    st = ctx.style
    out = []
    for label, lemma, parse, gloss in rows:
        col = w0 + w1 + w2
        gloss = cap_gloss(gloss)
        wrapped = _wrap(gloss, col, ctx) if gloss else [""]
        cell = _pad(parse, w2) if display_width(parse) <= w2 - 2 else parse + "  "
        if display_width(label) > w0 - 2:
            out.append(st(label, "bold"))
            label = ""
        if display_width(lemma) > w1 - 2:
            out.append(" " * w0 + lemma)
            lemma = ""
        out.append((st(_pad(label, w0), "bold") + _pad(lemma, w1) + st(cell, "cyan")
                    + wrapped[0]).rstrip())
        out += [" " * col + x for x in wrapped[1:]]
    return out


# --------------------------------------------------------------------------- #
# JSON
# --------------------------------------------------------------------------- #


def render_json(result: Result, *, script: str = "iast") -> dict:
    """``result`` as plain data (``json.dumps`` works on it).

    Every Sanskrit string is a pair ``{"slp1": ..., "text": ...}``; ``text`` is in
    ``script`` and a pada's final s / r is written as visarga there. Schema
    (``"schema": "sktwords.result/1"``)::

        {schema, script, input, slp1: {slp1, text}, n_segmentations,
         segmentations: [
           {score, padaccheda: {slp1, text},
            words: [[token index, ...], ...],            # compound members share a word
            tokens: [
              {index, word, surface: S, pada: S, start, end, compound_with_next,
               analyses: [
                 {pos, lemma: S, stem: S|null, root: S|null, root_upadesha, gana,
                  prefixes: [S], secondary: [str], krt, tense, person, number, voice,
                  pada_type, gender, case, lexical, score, label_en, label_sa,
                  glosses: [{headword: S, grammar, text, source}],
                  morphemes: [{form: S, kind, label, gloss}]}]}]}]}

    where ``S`` is ``{"slp1": str, "text": str}``. Offsets index the SLP1 string.
    A morpheme of kind ``member`` is a member of a compound the dictionary lists whole
    (``label``: its dictionary form in IAST); one of kind ``derivation`` has the
    derivation of the member before it as its ``label`` (``<- ava-√lok "look at" + -ita
    (past passive participle)``) and the member's form as ``form``. The JSON keeps every
    reading of every token, whatever HIDE_MARGIN hides in the text.
    """
    ctx = _Ctx(script, False, False, None)

    def dual(s: Optional[str], pada: bool = False) -> Optional[dict]:
        if s is None:
            return None
        return {"slp1": s, "text": ctx.pada(s) if pada else ctx.d(s)}

    def analysis(a: Analysis) -> dict:
        return {
            "pos": a.pos, "lemma": dual(a.lemma), "stem": dual(a.stem), "root": dual(a.root),
            "root_upadesha": a.root_upadesha, "gana": a.gana,
            "prefixes": [dual(p) for p in a.prefixes], "secondary": list(a.secondary),
            "krt": a.krt, "tense": a.tense, "person": a.person, "number": a.number,
            "voice": a.voice, "pada_type": a.pada_type, "gender": a.gender, "case": a.case,
            "lexical": a.lexical, "score": a.score, "label_en": a.label_en,
            "label_sa": a.label_sa,
            "glosses": [{"headword": dual(g.headword), "grammar": g.grammar,
                         "text": ctx.en(g.text), "source": g.source} for g in a.glosses],
            "morphemes": [{"form": dual(m.form), "kind": m.kind, "label": ctx.en(m.label),
                           "gloss": ctx.en(m.gloss)} for m in a.morphemes],
        }

    segs = []
    for seg in result.segmentations:
        words, widx, cur = [], {}, []
        for i, t in enumerate(seg.tokens):
            cur.append(i)
            widx[i] = len(words)
            if not t.compound_with_next:
                words.append(cur)
                cur = []
        if cur:
            words.append(cur)
        segs.append({
            "score": seg.score,
            "padaccheda": {"slp1": " | ".join("-".join(seg.tokens[i].pada for i in w)
                                              for w in words),
                           "text": _padaccheda(seg, ctx)},
            "words": words,
            "tokens": [{
                "index": i, "word": widx[i], "surface": dual(t.surface),
                "pada": dual(t.pada, pada=True), "start": t.start, "end": t.end,
                "compound_with_next": t.compound_with_next,
                "analyses": [analysis(a) for a in t.analyses],
            } for i, t in enumerate(seg.tokens)],
        })
    return {"schema": SCHEMA, "script": script, "input": result.input,
            "slp1": dual(result.slp1), "n_segmentations": len(segs), "segmentations": segs}
