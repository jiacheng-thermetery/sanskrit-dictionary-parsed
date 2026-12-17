"""Reader for the hand-written gold files under tests/fixtures/.

The file format is described in the header comment of each fixture.
Everything is converted to SLP1 on load.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from sktwords.translit import homorganic_anusvara, to_slp1

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _slp(s: str) -> str:
    return homorganic_anusvara(to_slp1(s, "iast"))


@dataclass
class GoldMember:
    form: str               # SLP1; the last member of a word is inflected, others are stems
    lemmas: tuple[str, ...]  # accepted lemmas, SLP1


@dataclass
class GoldWord:
    members: list[GoldMember]


@dataclass
class ZhTerm:
    zh: str
    lemmas: tuple[str, ...]  # accepted Sanskrit lemmas, SLP1
    group: int | None        # index of the ordered run this term belongs to, else None


@dataclass
class GoldLine:
    id: str
    text: str                # IAST as printed
    slp1: str                # the same in SLP1
    words: list[GoldWord]
    chinese: str = ""
    terms: list[ZhTerm] = field(default_factory=list)


def _parse_words(padaccheda: str, lemmas: str, where: str) -> list[GoldWord]:
    p_words, l_words = padaccheda.split(), lemmas.split()
    if len(p_words) != len(l_words):
        raise ValueError(f"{where}: {len(p_words)} words but {len(l_words)} lemma groups")
    words = []
    for pw, lw in zip(p_words, l_words):
        p_members, l_members = pw.split("-"), lw.split("-")
        if len(p_members) != len(l_members):
            raise ValueError(f"{where}: {pw!r} and {lw!r} have different member counts")
        words.append(
            GoldWord(
                [
                    GoldMember(_slp(p), tuple(_slp(alt) for alt in l.split("/")))
                    for p, l in zip(p_members, l_members)
                ]
            )
        )
    return words


def _parse_terms(spec: str, where: str) -> list[ZhTerm]:
    terms: list[ZhTerm] = []
    group, n_groups = None, 0
    for tok in spec.split():
        if tok == "[":
            group, n_groups = n_groups, n_groups + 1
        elif tok == "]":
            group = None
        else:
            if "=" not in tok:
                raise ValueError(f"{where}: bad term {tok!r}")
            zh, lem = tok.split("=", 1)
            terms.append(ZhTerm(zh, tuple(_slp(a) for a in lem.split("|")), group))
    return terms


def load(name: str) -> list[GoldLine]:
    """Load ``tests/fixtures/<name>``."""
    lines = []
    for n, raw in enumerate((FIXTURES / name).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.startswith("#"):
            continue
        cols = raw.split("\t")
        where = f"{name}:{n}"
        if len(cols) not in (4, 6):
            raise ValueError(f"{where}: expected 4 or 6 columns, got {len(cols)}")
        line = GoldLine(
            id=cols[0],
            text=cols[1],
            slp1=to_slp1(cols[1], "iast"),
            words=_parse_words(cols[2], cols[3], where),
        )
        if len(cols) == 6 and cols[4] != "-":
            line.chinese = cols[4]
            if cols[5] != "-":
                line.terms = _parse_terms(cols[5], where)
        lines.append(line)
    return lines
