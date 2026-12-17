"""The gold files must be internally consistent before anything is scored against them."""

from collections import Counter

import pytest

from goldfmt import load

# Xuanzang, Taishō 251, body text without punctuation (260 characters).
T251 = (
    "觀自在菩薩行深般若波羅蜜多時照見五蘊皆空度一切苦厄"
    "舍利子色不異空空不異色色即是空空即是色受想行識亦復如是"
    "舍利子是諸法空相不生不滅不垢不淨不增不減"
    "是故空中無色無受想行識無眼耳鼻舌身意無色聲香味觸法"
    "無眼界乃至無意識界無無明亦無無明盡乃至無老死亦無老死盡"
    "無苦集滅道無智亦無得以無所得故菩提薩埵依般若波羅蜜多故"
    "心無罣礙無罣礙故無有恐怖遠離顛倒夢想究竟涅槃"
    "三世諸佛依般若波羅蜜多故得阿耨多羅三藐三菩提"
    "故知般若波羅蜜多是大神咒是大明咒是無上咒是無等等咒"
    "能除一切苦真實不虛故說般若波羅蜜多咒即說咒曰"
    "揭諦揭諦波羅揭諦波羅僧揭諦菩提薩婆訶"
)

_VOWELS = set("aAiIuUfFxXeEoO")


def _skeleton(s: str) -> str:
    """Consonants only: sandhi mostly changes vowels and word-final sounds."""
    return "".join(c for c in s if c.isalpha() and c not in _VOWELS)


@pytest.mark.parametrize("name", ["bg_1_1-20.tsv", "heart_sutra.tsv"])
def test_padaccheda_matches_text(name):
    for line in load(name):
        joined = "".join(m.form for w in line.words for m in w.members)
        a, b = _skeleton(line.slp1), _skeleton(joined)
        # Undoing sandhi changes a few consonants (visarga, nasals, final stops)
        # but never the overall length by much.
        assert abs(len(a) - len(b)) <= max(3, len(a) // 5), (line.id, a, b)
        for w in line.words:
            for m in w.members:
                assert m.form and all(m.lemmas), line.id


def test_bg_has_twenty_verses():
    ids = [line.id for line in load("bg_1_1-20.tsv")]
    assert len(ids) == len(set(ids))
    assert {i.split(".")[1].rstrip("ab") for i in ids} == {str(n) for n in range(1, 21)}


def test_heart_sutra_chinese_is_t251():
    lines = load("heart_sutra.tsv")
    body = "".join(line.chinese for line in lines if line.id != "hs.19")
    # The fixture omits the one phrase with no Sanskrit counterpart and
    # reorders two clauses to follow the Sanskrit; the characters are the same.
    assert len(T251) == 260
    assert Counter(body + "度一切苦厄") == Counter(T251)


def test_heart_sutra_terms_occur_in_their_phrase():
    for line in load("heart_sutra.tsv"):
        pos = 0
        for t in line.terms:
            assert t.zh in line.chinese, (line.id, t.zh)
            if t.group is not None:
                found = line.chinese.find(t.zh, pos)
                assert found >= 0, (line.id, t.zh, "out of order")
                pos = found + len(t.zh)
            else:
                pos = 0
