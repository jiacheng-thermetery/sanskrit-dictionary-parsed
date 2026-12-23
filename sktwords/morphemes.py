"""Cut an analysed word into its morphemes.

`breakdown` replays vidyut's Pāṇinian derivation of the word and follows each
term (prefix, root, suffix, ending) from the moment the grammar introduces it
to its final sound shape. Where two vowels have merged across a boundary the
merger is undone, so that the pieces read ``sam + ava + i + ta + as`` for
``samavetAs``; joined together, the forms give the word back up to the sandhi
at the seams.

The root is glossed from the dictionary (`root_meaning`), not with the
dhātupāṭha's semantic tag. A gati word or a cvi stem before a verb (alaM-kṛ,
svī-kṛ) is a piece of kind ``prefix`` labelled "gati". Readings `Morph` builds
itself (`morph.Derived`) are cut as: the base stem + the taddhita suffix + the
ending; the noun + the denominative suffix + ...; an injunctive without its
augment.
"""

from __future__ import annotations

import re
from dataclasses import replace
from difflib import SequenceMatcher
from typing import Optional

from vidyut.kosha import PadaEntry, PratipadikaEntry
from vidyut.prakriya import DhatuPada, Pada, Prayoga, Purusha, Vacana, Vyakarana
from vidyut.prakriya import Lakara as VLakara

from .labels import (
    AUGMENT,
    AUXILIARY_GLOSS,
    CASE_EN,
    CASE_GLOSS,
    CVI_GLOSS,
    GATI_GLOSS,
    NUMBER_EN,
    PADA_EN,
    PERSON_EN,
    PERSON_GLOSS,
    PREFIX_CANON,
    PREFIX_GLOSS,
    SANADI_INFO,
    SUP,
    SUP_SURFACE,
    TADDHITA_INFO,
    TIN,
    TIN_PADA,
    VIKARANA,
    iast,
    krt_gloss,
    krt_label,
)
from .morph import EPIC_VOICE, INDEFINITE_BASES, Derived, join_prefixes, split_indefinite
from .morph import _VOICE_SWAPS
from .types import Analysis, Morpheme

_VOWELS = frozenset("aAiIuUfFxXeEoO")
_LAKARA = re.compile(r"l[a-zA-Z]~?[wN]|l|la")
_MOOD_SIGNS = ("yAsu~w", "sIyu~w")
_AVYAYA_POS = ("absolutive", "infinitive", "indeclinable")
_DEVOICE = {"g": "k", "q": "w", "d": "t", "b": "p"}
# Where reduplication comes from, by the rule that orders it.
_DVITVA = {8: "perfect", 10: "class 3 present", 11: "aorist"}

_vyakarana: Optional[Vyakarana] = None


def _default_vyakarana() -> Vyakarana:
    global _vyakarana
    if _vyakarana is None:
        _vyakarana = Vyakarana(log_steps=True, nlp_mode=True)
    return _vyakarana


class _Slot:
    """One term of a derivation as it changes from rule to rule."""

    __slots__ = ("role", "tag", "text", "undo", "group", "rule")

    def __init__(self, role: str, tag: str, text: str, rule: Optional[tuple] = None):
        self.role = role      # prefix pad augment reduplication root aux stem secondary
                              # vikarana mood la krt feminine tin sup agama
        self.tag = tag        # the term as the grammar teaches it ("kta", "tip", "AN")
        self.text = text
        self.undo: list[tuple[str, str, str]] = []
        self.group = 0        # slots sharing a non-zero group are shown as one piece
        self.rule = rule


def _rule(code: str) -> Optional[tuple[int, int, int]]:
    """An Aṣṭādhyāyī rule number as a tuple; None for other references."""
    parts = code.split(":")[0].split(".")
    if len(parts) < 3 or not all(p.isdigit() for p in parts[:3]) or len(parts[0]) != 1:
        return None
    return int(parts[0]), int(parts[1]), int(parts[2])


def _classify(rule: Optional[tuple], text: str) -> tuple[str, str]:
    """Role and tag of a term from the rule that introduces it."""
    if text == "":
        return "pad", ""
    if rule is None:
        return "agama", text
    if rule[:2] == (1, 4):
        return "prefix", text
    if rule in ((6, 4, 71), (6, 4, 72)):
        return "augment", text
    if rule[0] == 3:
        if _LAKARA.fullmatch(text):
            return "la", text
        if (3, 1, 5) <= rule <= (3, 1, 32):
            # 3.1.25 forms the stem of class 10; the same suffix by 3.1.26 is the causative
            return ("vikarana" if rule == (3, 1, 25) else "secondary"), text
        if rule == (3, 1, 40):
            return "aux", text
        if (3, 1, 33) <= rule <= (3, 1, 90):
            return "vikarana", text
        if rule <= (3, 4, 76):
            return "krt", text
        if text in _MOOD_SIGNS:
            return "mood", text
        return "agama", text
    if rule == (4, 1, 2):
        return "sup", text
    if rule[0] == 4:
        return "feminine", text
    return "agama", text


def _lcp(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def _lcs(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[-1 - i] == b[-1 - i]:
        i += 1
    return i


def _retag(slot: _Slot, text: str, rule: Optional[tuple]) -> None:
    """Follow a term through a substitution that changes what it is."""
    if slot.role == "la":
        if text in TIN_PADA:
            slot.role, slot.tag = "tin", text
        elif not _LAKARA.fullmatch(text):
            slot.role, slot.tag = "krt", text
    elif slot.role == "vikarana" and text in VIKARANA:
        slot.tag = text
    slot.text = text


def _record_mergers(slots: list[_Slot], before: list[str], rule: Optional[tuple] = None) -> None:
    """Note what each side of a boundary looked like before two vowels merged across it.

    The lengthening of a stem's i / u / ṛ before the a of an ending (A. 6.1.102,
    agnIn, gurUn, pitFn) is not undone: no sandhi of the seams would give the
    word back from agni + an, so the long vowel stays with the stem.
    """
    live = [i for i, text in enumerate(before) if text]
    for i, j in zip(live, live[1:]):
        a, b = slots[i], slots[j]
        a0, b0 = before[i], before[j]
        if (a0 == a.text and b0 == b.text) or a0[-1] not in _VOWELS or b0[0] not in _VOWELS:
            continue
        if rule == (6, 1, 102) and a0[-1] not in "aA" and len(b0) > 1:
            continue
        if "agama" in (a.role, b.role):
            continue
        if b0 == b.text and len(a0) > 1 and a0[-2] in _VOWELS:
            # two vowels inside one term (ta-a from tad): nothing crossed the boundary
            continue
        keep_a, keep_b = _lcp(a0, a.text), _lcs(b0, b.text)
        if keep_a < len(a0) - 1 or keep_b < len(b0) - 1:
            continue
        if a0 != a.text:
            a.undo.append(("tail", a.text[keep_a:], a0[keep_a:]))
        if b0 != b.text:
            b.undo.append(("head", b.text[:len(b.text) - keep_b], b0[:len(b0) - keep_b]))


def _trace(history, first_role: str) -> list[_Slot]:
    """Follow every term of a derivation to its final shape."""
    start = history[0].result
    # a denominative starts with its suffix already in place: putra + kyac
    slots = [_Slot(first_role if i == 0 else "secondary" if text in SANADI_INFO else "pad",
                   text, text) for i, text in enumerate(start)]
    prev = list(start)
    group = 0
    for step in history[1:]:
        cur = step.result
        if cur == prev:
            continue
        rule = _rule(step.code)
        if len(cur) == len(prev):
            for slot, text in zip(slots, cur):
                if slot.text != text:
                    _retag(slot, text, rule)
            if rule and rule[:2] == (6, 1) and 84 <= rule[2] <= 111:
                _record_mergers(slots, prev, rule)
            prev = list(cur)
            continue
        dvitva = rule is not None and rule[:2] == (6, 1) and rule[2] <= 12
        new: list[_Slot] = []
        pair = None
        if dvitva and len(cur) == len(prev) + 1:
            pair = next((i for i in range(len(prev))
                         if cur[i] == cur[i + 1] == prev[i] and cur[i + 2:] == prev[i + 1:]), None)
        if pair is not None:
            new = slots[:pair] + [_Slot("reduplication", "", cur[pair], rule)] + slots[pair:]
        else:
            matcher = SequenceMatcher(None, prev, cur, autojunk=False)
            for op, i1, i2, j1, j2 in matcher.get_opcodes():
                if op == "equal":
                    new.extend(slots[i1:i2])
                elif op == "insert":
                    for text in cur[j1:j2]:
                        new.append(_Slot(*_classify(rule, text), text, rule))
                elif op == "replace":
                    old, fresh = slots[i1:i2], cur[j1:j2]
                    if len(old) == 1 and len(fresh) > 1 and dvitva:
                        # a vowel-initial root doubles inside itself: keep the pieces together
                        group += 1
                        old[0].group = group
                        for k, text in enumerate(fresh):
                            if k == 0:
                                old[0].text = text
                                new.append(old[0])
                            else:
                                piece = _Slot(old[0].role, old[0].tag, text, rule)
                                piece.group = group
                                new.append(piece)
                    elif len(old) == 1 and len(fresh) > 1:
                        keeps = max(range(len(fresh)), key=lambda k: (_lcp(old[0].text, fresh[k]), -k))
                        for k, text in enumerate(fresh):
                            if k == keeps:
                                _retag(old[0], text, rule)
                                new.append(old[0])
                            else:
                                new.append(_Slot(*_classify(rule, text), text, rule))
                    else:
                        for k, text in enumerate(fresh):
                            if k < len(old):
                                _retag(old[k], text, rule)
                                new.append(old[k])
                            else:
                                new.append(_Slot(*_classify(rule, text), text, rule))
                # deleted terms simply disappear
        slots = new
        prev = list(cur)
    return slots


def _restore(slot: _Slot) -> str:
    """The final text of a term with vowel mergers at its edges undone."""
    text = slot.text
    absorbed = not text
    for side, after, before in reversed(slot.undo):
        if absorbed and text:
            # a term that merged whole into its neighbours on both sides (the ā of
            # ṭāp in etAs, the reduplication of Ap in Apa) is that one vowel, not two
            break
        if side == "tail" and text.endswith(after):
            text = text[:len(text) - len(after)] + before
        elif side == "head" and text.startswith(after):
            text = before + text[len(after):]
    return text


def _pieces(slots: list[_Slot]) -> list[tuple[_Slot, str]]:
    """Terms with a sound shape, augments joined to the term they belong to."""
    shown: list[list] = []
    for slot in slots:
        text = _restore(slot)
        if slot.role == "pad":
            continue
        if slot.group and shown and shown[-1][0].group == slot.group:
            shown[-1][1] += text
            continue
        shown.append([slot, text])
    out: list[list] = []
    carry = ""
    for index, (slot, text) in enumerate(shown):
        if slot.role != "agama":
            out.append([slot, carry + text])
            carry = ""
            continue
        if not text:
            continue
        tag = slot.tag.replace("~", "")
        rest = [s for s, t in shown[index + 1:] if s.role != "agama"]
        forward = tag.endswith("w") or (tag == "tuk" and rest and rest[0].role == "krt")
        if forward and rest:
            carry += text
        elif out:
            out[-1][1] += carry + text
            carry = ""
        else:
            carry += text
    if carry and out:
        out[-1][1] += carry
    return [(slot, text) for slot, text in out]


def _root_morpheme(a: Analysis, text: str, artha: str) -> Morpheme:
    label = "√" + iast(a.root or text)
    if a.gana:
        label += f" (class {a.gana})"
    return Morpheme(text, "root", label, artha)


# The endings of the perfect that replace the tiṅ (A. 3.4.81, 3.4.82).
_LIT_ENDINGS = {"tip": "Ral", "tas": "atus", "Ji": "us", "sip": "Tal", "Tas": "aTus", "Ta": "a",
                "mip": "Ral", "vas": "va", "mas": "ma", "ta": "eS", "Ja": "irec"}


def _ending(a: Analysis, text: str, tin: str = "") -> Morpheme:
    if a.pos == "verb":
        name = tin or TIN.get((a.pada_type or "P", a.person, a.number), "")
        pada_type = a.pada_type or TIN_PADA.get(name)
        if a.tense == "lit":
            # the substitute that actually surfaces: ṇal, not tip
            name = _LIT_ENDINGS.get(name, name)
        what = f"{PERSON_EN.get(a.person, '')} {NUMBER_EN.get(a.number, '')}".strip()
        if pada_type:
            what += " " + PADA_EN[pada_type]
        label = f"{iast(name)} ({what})" if name else what
        return Morpheme(text, "ending", label, PERSON_GLOSS.get((a.person, a.number), ""))
    name = SUP.get((a.case, a.number), "")
    what = f"{CASE_EN.get(a.case, '')} {NUMBER_EN.get(a.number, '')}".strip()
    label = f"{iast(name)} ({what})" if name else what
    return Morpheme(text, "ending", label, CASE_GLOSS.get(a.case, ""))


def _krt_morpheme(a: Analysis, text: str) -> Morpheme:
    krt = a.krt or ""
    return Morpheme(text, "krt", f"{iast(krt)} ({krt_label(krt, a.tense, a.voice)})",
                    krt_gloss(krt, a.tense, a.voice))


def _stem_morpheme(a: Analysis, text: str) -> Morpheme:
    if a.pos == "indeclinable" or a.stem is None:
        return Morpheme(text, "stem", "avyaya (indeclinable)", "")
    return Morpheme(text, "stem", f"{iast(a.stem)} (stem)", "")


def _reduplication_label(a: Analysis, rule: Optional[tuple]) -> str:
    kind = _DVITVA.get(rule[2]) if rule else None
    if kind is None:
        for name in ("desiderative", "intensive"):
            if name in a.secondary:
                kind = name
                break
    return f"reduplication ({kind})" if kind else "reduplication"


def _prefix_morphemes(tag: str) -> list[Morpheme]:
    out = []
    for name in tag.split():
        name = PREFIX_CANON.get(name, name)
        if name in PREFIX_GLOSS or not name:
            out.append(Morpheme(name, "prefix", "upasarga", PREFIX_GLOSS.get(name, "")))
        elif name in GATI_GLOSS:
            out.append(Morpheme(name, "prefix", "gati", GATI_GLOSS[name]))
        elif name[-1] in "IU":
            base, meaning = _cvi_base(name)
            label = f"gati: {iast(base)} with cvi (-{iast(name[-1])})" if base else "gati (cvi)"
            gloss = f"{meaning} ({CVI_GLOSS})" if meaning else CVI_GLOSS
            out.append(Morpheme(name, "prefix", label, gloss))
        else:
            out.append(Morpheme(name, "prefix", "gati", ""))
    return out


def _cvi_base(form: str) -> tuple[str, str]:
    """The noun a cvi form is made from (svI from sva, BasmI from Basman) and its meaning."""
    body = form[:-1]
    tails = ("u",) if form[-1] == "U" else ("a", "an", "i", "in", "as")
    try:
        lex = _default_lexicon()
        for tail in tails:
            found = [g for g in lex.lookup(body + tail, "nominal") if g.text]
            if found:
                return body + tail, found[0].text
    except Exception:
        pass
    return "", ""


def _stem_gloss(stem: str, lexicon=None) -> str:
    """The first dictionary meaning of a nominal stem, or ""."""
    try:
        lex = lexicon if lexicon is not None else _default_lexicon()
        found = lex.lookup(stem, "nominal")
    except Exception:
        return ""
    return found[0].text if found else ""


_LENGTHEN = {"a": "A", "i": "I", "u": "U"}


def _base_pieces(form: str, base: str, lexicon) -> list[Morpheme]:
    """The base of a secondary derivative: one stem row, or the negation a- / an- and
    the stem when only the stem is in the dictionary (a-nitya-tva). A stem the
    dictionary has only with a long final vowel (miTya-tva for miTyA, an indeclinable
    whose vowel is shortened before the suffix) is glossed from that word and says so.
    """
    def row(f: str, b: str) -> Optional[Morpheme]:
        gloss = _stem_gloss(b, lexicon)
        if gloss:
            return Morpheme(f, "stem", f"{iast(b)} (stem)", gloss)
        if len(b) >= 3 and b[-1] in _LENGTHEN:
            long = b[:-1] + _LENGTHEN[b[-1]]
            gloss = _stem_gloss(long, lexicon)
            if gloss:
                return Morpheme(f, "stem", f"{iast(long)} (final vowel shortened)", gloss)
        return None

    whole = row(form, base)
    if whole is not None:
        return [whole]
    for neg in ("an", "a"):
        rest = base[len(neg):]
        if (base.startswith(neg) and len(rest) >= 2
                and (neg == "a") == (rest[0] not in "aAiIuUfFxXeEoO")):
            r = row(form[len(neg):], rest)
            if r is not None:
                return [Morpheme(form[:len(neg)], "stem", f"{neg} (negation)", "not, un-"), r]
    return [Morpheme(form, "stem", f"{iast(base)} (stem)", "")]


def _derived(a: Analysis, v: Vyakarana, lexicon) -> Optional[list[Morpheme]]:
    """Morphemes of a reading `Morph` built itself (see `morph.Derived`)."""
    d = a.raw
    if d.kind == "injunctive":
        entry = d.entry
        dhatu_entry = _dhatu_entry(entry)
        try:
            found = [p for p in v.derive(entry) if p.text == d.base]
        except Exception:
            return None
        if not found:
            return None
        artha = (dhatu_entry.artha_en or "") if dhatu_entry is not None else ""
        artha = root_meaning(a, artha, lexicon)
        out = _render(a, _trace(found[0].history, "root"), artha, with_ending=True)
        # the augment is what mā takes away
        return [m for m in out if m.kind != "augment"]
    if d.kind == "denominative":
        try:
            found = [p for p in v.derive(d.entry) if p.text == a.pada]
        except Exception:
            return None
        if not found:
            return None
        out = _render(a, _trace(found[0].history, "stem"), "", with_ending=True)
        for m in out:
            if m.kind == "stem":
                m.label = f"{iast(d.base)} (noun stem)"
                m.gloss = _stem_gloss(d.base, lexicon)
                break
        return out
    if d.kind == "taddhita":
        info = TADDHITA_INFO[d.piece]
        base = _base_pieces(a.pada[:d.cut], d.base, lexicon)
        suffix_label = f"{iast(info.name)} ({info.en})"
        if a.pos == "indeclinable":
            return base + [Morpheme(a.pada[d.cut:], "taddhita", suffix_label, info.gloss)]
        found = []
        if not (a.stem and a.pada.startswith(a.stem)):
            try:
                found = [p for p in v.derive(d.entry) if p.text == a.pada]
            except Exception:
                found = []
        if d.piece == "tA" and a.pada[d.cut:d.cut + 2] in ("tA", "ta"):
            # avivekitA + yA: the stem's -A is shortened before some endings (senayA)
            body, ending = a.pada[:d.cut + 2], _ending(a, a.pada[d.cut + 2:])
        elif a.stem and a.pada.startswith(a.stem):
            # guhyatama + m, avivekitA + (nothing)
            body, ending = a.stem, _ending(a, a.pada[len(a.stem):])
        elif (a.stem and a.stem[-1] == "a" and a.pada.startswith(a.stem[:-1])
              and a.pada[len(a.stem) - 1:len(a.stem)] == "A"):
            # anitya-tva + At: the stem's a and the ending's A make one A (6.1.101)
            body, ending = a.stem, _ending(a, a.pada[len(a.stem) - 1:])
        elif found:
            pieces = _render(a, _trace(found[0].history, "stem"), "", with_ending=True)
            body = "".join(m.form for m in pieces if m.kind != "ending")
            ending = next((m for m in reversed(pieces) if m.kind == "ending"), _ending(a, ""))
        else:
            split = _split_stem(a)
            if len(split) != 2:
                return None
            body, ending = split[0].form, split[1]
        if len(body) <= d.cut:
            return None
        return base + [Morpheme(body[d.cut:], "taddhita", suffix_label, info.gloss), ending]
    return None


def _render(a: Analysis, slots: list[_Slot], artha: str, with_ending: bool) -> list[Morpheme]:
    """Morphemes for the traced terms of a derivation."""
    out: list[Morpheme] = []
    pieces = _pieces(slots)
    last_ending = max((i for i, (s, _) in enumerate(pieces) if s.role in ("tin", "sup")),
                      default=-1)
    for index, (slot, text) in enumerate(pieces):
        role = slot.role
        if role == "prefix":
            out.extend(_prefix_morphemes(slot.tag))
        elif role in ("tin", "sup"):
            if with_ending and index == last_ending:
                out.append(_ending(a, text, slot.tag if role == "tin" else ""))
            elif text:
                out.append(Morpheme(text, "ending", iast(slot.tag), ""))
        elif not text and role == "secondary" and a.pos == "verb":
            # a causative ṇic the grammar drops before the passive yak (kAryate, darSyate:
            # A. 6.4.51 Ner aniwi): still a morpheme of the word, shown without a sound
            info = SANADI_INFO.get(slot.tag)
            out.append(Morpheme("", "secondary",
                                (f"{iast(slot.tag)} ({info.en}), elided" if info
                                 else f"{iast(slot.tag)}, elided"), info.gloss if info else ""))
        elif not text:
            continue
        elif role == "root":
            out.append(_root_morpheme(a, text, artha))
        elif role == "stem":
            out.append(_stem_morpheme(a, text))
        elif role == "aux":
            root = slot.tag.replace("~", "")
            root = {"qukfY": "kf", "kfY": "kf"}.get(root.replace("\\", ""), root)
            out.append(Morpheme(text, "root", f"√{iast(root)} (auxiliary)",
                                AUXILIARY_GLOSS.get(root, "")))
        elif role == "augment":
            sign = AUGMENT.get(slot.tag)
            out.append(Morpheme(text, "augment", f"{iast(slot.tag)} ({sign.en})" if sign
                                else "augment", sign.gloss if sign else "past"))
        elif role == "reduplication":
            out.append(Morpheme(text, "reduplication", _reduplication_label(a, slot.rule), ""))
        elif role == "secondary":
            info = SANADI_INFO.get(slot.tag)
            out.append(Morpheme(text, "secondary", f"{iast(slot.tag)} ({info.en})" if info
                                else iast(slot.tag), info.gloss if info else ""))
        elif role in ("vikarana", "mood"):
            sign = VIKARANA.get(slot.tag)
            out.append(Morpheme(text, "vikarana", f"{iast(slot.tag)} ({sign.en})" if sign
                                else iast(slot.tag), sign.gloss if sign else ""))
        elif role in ("krt", "la"):
            out.append(_krt_morpheme(a, text))
        elif role == "feminine":
            out.append(Morpheme(text, "taddhita", f"{iast(slot.tag)} (feminine suffix)", ""))
        else:
            out.append(Morpheme(text, "stem", iast(slot.tag), ""))
    _tidy(a, out)
    return out


_SHORT = {"A": "a", "I": "i", "U": "u", "F": "f"}


def _tidy(a: Analysis, out: list[Morpheme]) -> None:
    """Move two seams to where grammars of the language put them."""
    for m, after in zip(out, out[1:]):
        # paSya + a + ti: the present stem a root is replaced by already ends in the class sign
        if (m.kind == "root" and after.kind == "vikarana" and after.form == "a"
                and len(m.form) > 2 and m.form.endswith("a")):
            m.form = m.form[:-1]
    # gurU + n, agnI + n, nadI + s: before the -n / -s of the acc. pl. the stem's vowel is long
    if (a.case == "acc" and a.number == "pl" and a.gender != "n" and len(out) >= 2
            and out[-1].kind == "ending" and len(out[-1].form) == 2 and a.stem
            and out[-1].form[0] in _SHORT
            and out[-2].form[-1:] in (_SHORT[out[-1].form[0]], out[-1].form[0])):
        out[-2].form = out[-2].form[:-1] + out[-1].form[0]
        out[-1].form = out[-1].form[1:]
    # PalAn + i: the nasal and the long vowel of a neuter plural belong to the ending -Ani
    if (a.gender == "n" and a.number == "pl" and len(out) >= 2 and out[-1].kind == "ending"
            and out[-1].form == "i" and a.stem and a.stem[-1] in "aiuf"):
        body = out[-2].form
        if len(body) > 2 and body[-1] in "nR" and _SHORT.get(body[-2]) == a.stem[-1]:
            out[-2].form = body[:-2] + a.stem[-1]
            out[-1].form = body[-2:] + "i"
    # hetu + os, BUmi + es: where the grammar strengthens the stem's last vowel before
    # the ending (guRa, A. 7.3.111) the stem piece would read heto, BUme; the stem is
    # shown as the dictionary has it and the strengthened vowel with the ending
    if (a.pos == "nominal" and a.stem and not a.krt and len(out) >= 2
            and out[-1].kind == "ending" and out[-2].kind == "stem" and a.stem[-1] in _VOWELS
            and out[-2].form != a.stem and out[-2].form + out[-1].form != a.pada
            and out[-2].form[:-1] == a.stem[:-1] and a.pada.startswith(a.stem[:-1])
            and len(a.pada) >= len(a.stem)):
        out[-2].form = a.stem
        out[-1].form = a.pada[len(a.stem) - 1:]


def _same_word(a: str, b: str) -> bool:
    """Equal up to the voicing of a final stop, which the kosha writes both ways."""
    if a == b:
        return True
    return (len(a) == len(b) and a[:-1] == b[:-1]
            and _DEVOICE.get(a[-1], a[-1]) == _DEVOICE.get(b[-1], b[-1]))


def _dhatu_entry(raw):
    if raw is None:
        return None
    if isinstance(raw, PadaEntry.Tinanta):
        return raw.dhatu_entry
    entry = raw.pratipadika_entry if isinstance(raw, PadaEntry.Subanta) else raw
    if isinstance(entry, PratipadikaEntry.Krdanta):
        return entry.dhatu_entry
    return None


def _derive(v: Vyakarana, a: Analysis):
    """The derivation of the analysed word, or None when vidyut does not reproduce it."""
    raw = a.raw
    if raw is None:
        return None
    target = a.stem if a.pos == "stem" else a.pada
    try:
        found = [p for p in v.derive(raw) if _same_word(p.text, target)]
    except Exception:
        return None
    if not found:
        return None
    if a.pos == "verb" and a.pada_type and len(found) > 1:
        for p in found:
            if any(text in TIN_PADA and TIN_PADA[text] == a.pada_type
                   for step in p.history for text in step.result):
                return p
    return found[0]


def _split_stem(a: Analysis) -> list[Morpheme]:
    """Stem and ending by the letters the word shares with its stem."""
    if a.pos in _AVYAYA_POS or a.pos == "stem" or a.pos == "verb" or not a.stem:
        if a.root and a.pos != "stem":
            label = "√" + iast(a.lemma)
            return [Morpheme(a.pada, "stem", label, "")]
        return [_stem_morpheme(a, a.pada)]
    if a.case == "abl" and a.pada.endswith("ttas"):
        # mattas, tvattas: the pronoun's compound stem with the adverbial suffix
        return [_stem_morpheme(a, a.pada[:-3]),
                Morpheme("tas", "taddhita", "tasil (ablative suffix)", "from")]
    shared = _lcp(a.pada, a.stem)
    for ending in SUP_SURFACE.get((a.case, a.number), ()):
        cut = len(a.pada) - len(ending)
        if a.pada.endswith(ending) and cut >= max(shared, 1):
            return [_stem_morpheme(a, a.pada[:cut]), _ending(a, ending)]
    if shared == 0 or shared < len(a.stem) - 3:
        return [_stem_morpheme(a, a.pada), _ending(a, "")]
    return [_stem_morpheme(a, a.pada[:shared]), _ending(a, a.pada[shared:])]


def _tense_participle(v: Vyakarana, a: Analysis, artha: str) -> Optional[list[Morpheme]]:
    """Future and passive participles, which vidyut derives only as finite verbs."""
    dhatu_entry = _dhatu_entry(a.raw)
    if dhatu_entry is None or not a.stem:
        return None
    middle = (a.krt or "") != "Satf"
    try:
        forms = v.derive(Pada.Tinanta(
            dhatu=dhatu_entry.dhatu,
            prayoga=Prayoga.Karmani if a.voice == "passive" else Prayoga.Kartari,
            lakara=VLakara.Lrt if a.tense == "lrt" else VLakara.Lat,
            purusha=Purusha.Prathama, vacana=Vacana.Eka,
            dhatu_pada=DhatuPada.Atmanepada if middle else DhatuPada.Parasmaipada))
    except Exception:
        return None
    word = a.stem if a.pos == "stem" else a.pada
    for p in forms:
        if not p.text.endswith("ate" if middle else "ati"):
            continue
        base = p.text[:-2] if middle else p.text[:-2]
        if not word.startswith(base):
            continue
        slots = _trace(p.history, "root")
        out = _render(a, slots, artha, with_ending=False)
        while out and out[-1].kind == "ending":
            out.pop()
        rest = word[len(base):]
        if middle:
            if rest[:3] not in ("mAn", "mAR"):
                continue
            out.append(_krt_morpheme(a, rest[:3] + "a"))
            rest = rest[4:] if rest[3:4] == "a" else rest[3:]
        else:
            shape = re.match(r"nt|n|t|d", rest)
            suffix = shape.group(0) if shape else ""
            out.append(_krt_morpheme(a, "a" + suffix))
            rest = rest[len(suffix):]
        if a.pos != "stem":
            out.append(_ending(a, rest))
        return out
    return None


_lexicon = None


def _default_lexicon():
    global _lexicon
    if _lexicon is None:
        from .lexicon import Lexicon
        _lexicon = Lexicon()
    return _lexicon


def root_meaning(a: Analysis, artha: str = "", lexicon=None) -> str:
    """English meaning of the bare root of ``a``, for its root morpheme.

    The dictionary's (builtin glossary first) is preferred: the dhātupāṭha's
    ``artha`` is a Pāṇinian semantic tag ("gatau" for pat), not a translation,
    and is the fallback only.
    """
    if not a.root:
        return artha
    lex = lexicon if lexicon is not None else _default_lexicon()
    try:
        found = lex.root_gloss(a.root, a.gana, hint=artha or None)
    except Exception:
        found = []
    return found[0].text if found else artha


def breakdown(analysis: Analysis, vyakarana: Optional[Vyakarana] = None,
              lexicon=None) -> list[Morpheme]:
    """The morphemes of an analysed word, left to right (see `_breakdown`)."""
    return _muk(analysis, _breakdown(analysis, vyakarana, lexicon))


_SANAC_LABEL = f"{iast('SAnac')} (present middle participle)"


def _muk(a: Analysis, out: list[Morpheme]) -> list[Morpheme]:
    """A participle in -mAna shown as stem in -a + mAna: the m is the augment muk
    (7.2.82 Ane muk), which the derivation adds to the a of the stem (car-a-mARa,
    not car-am-ARa). A participle read through cAnaS is labelled as the present
    middle participle it is read as (see `Morph._read_krdanta`)."""
    if a.krt != "SAnac":
        return out
    for i, m in enumerate(out):
        if m.kind != "krt":
            continue
        if m.label.startswith(iast("cAnaS")):
            m.label = _SANAC_LABEL
        if (i > 0 and m.form[:1] == "A" and out[i - 1].form.endswith("am")
                and out[i - 1].kind in ("vikarana", "sanadi", "augment")):
            out[i - 1].form = out[i - 1].form[:-1]
            m.form = "m" + m.form
            m.label = (m.label[:-1] + "; m: the augment muk)") if m.label.endswith(")") else m.label
        break
    return out


def _breakdown(analysis: Analysis, vyakarana: Optional[Vyakarana] = None,
               lexicon=None) -> list[Morpheme]:
    """The morphemes of an analysed word, left to right.

    ``analysis`` must come from `Morph.analyze` or `Morph.stem_analyses`, whose
    ``raw`` field holds the kosha entry to derive. A ``vyakarana`` passed in
    must log its steps and run in ``nlp_mode`` (which keeps final ``s`` and
    ``r`` as the kosha spells them). When vidyut has no derivation that ends in
    the word, the result falls back to stem + ending.

    The root morpheme is glossed from ``lexicon`` (a `sktwords.lexicon.Lexicon`;
    by default one over the packaged resources) with `root_meaning`.
    """
    a = analysis
    v = vyakarana or _default_vyakarana()
    if isinstance(a.raw, Derived):
        special = _derived(a, v, lexicon)
        if special:
            return special
        return _split_stem(a)
    dhatu_entry = _dhatu_entry(a.raw)
    artha = (dhatu_entry.artha_en or "") if dhatu_entry is not None else ""
    if dhatu_entry is not None and a.root:
        artha = root_meaning(a, artha, lexicon)
    if a.krt in ("Satf", "SAnac") and (a.tense == "lrt" or a.voice == "passive"):
        out = _tense_participle(v, a, artha)
        return out if out else _split_stem(a)
    if a.pos == "stem" and dhatu_entry is None:
        # an underived member is shown as it stands in the compound (rAja for rAjan)
        return [_stem_morpheme(a, a.pada)]
    prakriya = _derive(v, a)
    if prakriya is None and a.pos == "verb":
        special = _epic_voice(a, v, artha) or _gati_augment(a, v, artha)
        if special:
            return special
    if prakriya is None:
        split = split_indefinite(a.pada)
        if split is not None and a.lemma in INDEFINITE_BASES:
            left, particle = split
            return _breakdown(replace(a, pada=left), v) + [Morpheme(
                particle, "member", f"{iast(particle)} (indefinite particle)",
                "(not) any, even" if particle == "cana" else "some, any")]
        return _split_stem(a)
    slots = _trace(prakriya.history, "root" if dhatu_entry is not None else "stem")
    out = _render(a, slots, artha, with_ending=a.pos not in _AVYAYA_POS and a.pos != "stem")
    if a.pos in _AVYAYA_POS or a.pos == "stem":
        out = [m for m in out if m.kind != "ending" or m.form]
    if a.pos == "stem" and out and a.stem and a.stem != a.pada and a.stem.startswith(a.pada):
        # vAdi for vAdin: the member drops the stem's final n
        lost = a.stem[len(a.pada):]
        if out[-1].form.endswith(lost):
            out[-1].form = out[-1].form[:-len(lost)]
    if a.pos != "stem" and prakriya.text != a.pada:
        # the kosha lists a final stop both voiced and voiceless; show the one asked about
        for m in reversed(out):
            if m.form:
                if m.form[-1] == prakriya.text[-1]:
                    m.form = m.form[:-1] + a.pada[-1]
                break
    return out or _split_stem(a)


def _fit_ending(a: Analysis, pieces: list[Morpheme]) -> Optional[list[Morpheme]]:
    """``pieces`` of a neighbouring form, with the ending replaced by what ``a.pada`` has.

    Trailing pieces after the root are dropped until the rest is a beginning of
    the word; what remains of the word becomes the ending.
    """
    body = [m for m in pieces if m.kind != "ending"]
    while body:
        head = "".join(m.form for m in body)
        if a.pada.startswith(head) and len(head) < len(a.pada):
            return body + [_ending(a, a.pada[len(head):])]
        if (head[-1:] in _VOWELS and a.pada.startswith(head[:-1]) and len(head) < len(a.pada)
                and a.pada[len(head) - 1] in _VOWELS):
            # the stem's last vowel has merged with the ending (yuDya + et)
            return body + [_ending(a, a.pada[len(head) - 1:])]
        if body[-1].kind in ("root", "prefix"):
            break
        body.pop()
    return None


def _epic_voice(a: Analysis, v: Vyakarana, artha: str) -> Optional[list[Morpheme]]:
    """A verb in the voice its root does not take (yuDyet): cut like the form of the
    other voice (yuDyeta), with this word's ending."""
    if EPIC_VOICE not in a.label_en or a.raw is None:
        return None
    for ending, other, _, person, number, voice in _VOICE_SWAPS.get(a.pada[-1:], ()):
        if voice != a.pada_type or person != a.person or number != a.number:
            continue
        if not a.pada.endswith(ending):
            continue
        alt = a.pada[:-len(ending)] + other
        try:
            found = [p for p in v.derive(a.raw) if p.text == alt]
        except Exception:
            return None
        if found:
            pieces = _render(replace(a, pada=alt), _trace(found[0].history, "root"), artha,
                             with_ending=True)
            fitted = _fit_ending(a, pieces)
            if fitted:
                return fitted
    return None


def _gati_augment(a: Analysis, v: Vyakarana, artha: str) -> Optional[list[Morpheme]]:
    """A gati word before an augmented tense (prAdur-AsIt): the gati + the verb's pieces.

    vidyut puts the augment before the gati word; the verb is derived without it.
    """
    raw = a.raw
    if not isinstance(raw, PadaEntry.Tinanta) or not a.prefixes:
        return None
    gati = a.prefixes[0]
    if gati not in GATI_GLOSS:
        return None
    d = raw.dhatu_entry.dhatu
    rest_prefixes = [p for p in d.prefixes if PREFIX_CANON.get(p, p) != gati]
    try:
        from vidyut.kosha import DhatuEntry
        bare = PadaEntry.Tinanta(
            dhatu_entry=DhatuEntry(dhatu=d.with_prefixes(rest_prefixes),
                                   clean_text=raw.dhatu_entry.clean_text,
                                   artha_sa=raw.dhatu_entry.artha_sa,
                                   artha_en=raw.dhatu_entry.artha_en),
            prayoga=raw.prayoga, lakara=raw.lakara, purusha=raw.purusha, vacana=raw.vacana)
        for p in v.derive(bare):
            if join_prefixes((gati,), p.text) != a.pada and not a.pada.endswith(p.text):
                continue
            inner = replace(a, pada=p.text, prefixes=a.prefixes[1:])
            pieces = _render(inner, _trace(p.history, "root"), artha, with_ending=True)
            head = a.pada[:len(a.pada) - len(p.text)]
            return [Morpheme(head, "prefix", "gati", GATI_GLOSS[gati])] + pieces
    except Exception:
        return None
    return None


def joined(morphemes: list[Morpheme]) -> str:
    """The forms of the morphemes written together, without sandhi."""
    return "".join(m.form for m in morphemes)
