"""The gold scorer (tools/eval_gold.py): hand-made cases, then the real engine.

The hand-made cases build fake predictions and need no data. The data tests
only check that scoring completes and that the totals are consistent; they set
no accuracy threshold.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from sktwords import paths
from sktwords.types import Analysis, Gloss, Morpheme, Token

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import goldfmt  # noqa: E402
from goldfmt import GoldLine, ZhTerm, _parse_terms, _parse_words  # noqa: E402


def _load_tool():
    spec = importlib.util.spec_from_file_location("eval_gold", HERE.parent / "tools" / "eval_gold.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["eval_gold"] = mod
    spec.loader.exec_module(mod)
    return mod


eg = _load_tool()

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")


# --------------------------------------------------------------------------- #
# builders
# --------------------------------------------------------------------------- #

def gold(padaccheda: str, lemmas: str, terms: str = "-", gid: str = "t") -> GoldLine:
    words = _parse_words(padaccheda, lemmas, "test")
    return GoldLine(gid, padaccheda, "", words, "", _parse_terms(terms, "test") if terms != "-" else [])


def tok(pada: str, lemma: str | None = None, cwn: bool = False, *, stem=None, root=None,
        readings=None, gloss=True, morph=True) -> Token:
    """A predicted token. `readings` is a list of lemmas, first reading first."""
    lems = readings if readings is not None else [lemma if lemma is not None else pada]
    ans = []
    for i, lm in enumerate(lems):
        a = Analysis(pada=pada, pos="nominal", lemma=lm, stem=stem if i == 0 else None,
                     root=root if i == 0 else None)
        if gloss:
            a.glosses = [Gloss(lm, "m", "x", "builtin")]
        if morph:
            a.morphemes = [Morpheme(lm, "stem", "stem")]
        ans.append(a)
    return Token(pada, pada, 0, len(pada), ans, cwn)


# SLP1 throughout
LINE = "rAmaH vanam gacCati"


def perfect():
    return [tok("rAmas", "rAma"), tok("vanam", "vana"), tok("gacCati", "gam")]


def g3():
    return gold("rāmaḥ vanam gacchati", "rāma vana gam")


# --------------------------------------------------------------------------- #
# division
# --------------------------------------------------------------------------- #

def test_perfect_prediction_scores_everything():
    ls = eg.score_line(g3(), perfect())
    assert (ls.n_right, ls.n_words, ls.exact) == (3, 3, True)
    assert all(x.first_ok and x.any_ok for x in ls.lemmas) and len(ls.lemmas) == 3
    assert ls.gloss_tokens == 3 and ls.morph_tokens == 3


def test_pausa_spellings_are_equivalent():
    # kosha spells visarga as s or r; gold may use either
    ls = eg.score_line(gold("punaḥ gacchati", "punar gam"), [tok("punar"), tok("gacCati", "gam")])
    assert ls.n_right == 2


def test_token_straddling_a_word_boundary_fails():
    line = gold("rāmaḥ vanam gacchati", "rāma vana gam")
    # one token covering "rAmas vanam" is not a division of either word
    ls = eg.score_line(line, [tok("rAmasvanam"), tok("gacCati", "gam")])
    assert ls.n_right == 1 and not ls.exact
    assert [w.ok for w in ls.words] == [False, False, True]


def test_unsplit_compound_passes():
    line = gold("dharma-kṣetre kuru-kṣetre", "dharma-kṣetra kuru-kṣetra")
    pred = [tok("DarmakzetrE".replace("E", "e"), "Darmakzetra", stem="Darmakzetra"),
            tok("kurukzetre", "kurukzetra")]
    ls = eg.score_line(line, pred)
    assert ls.n_right == 2 and ls.exact
    assert all(x.first_ok for x in ls.lemmas)


def test_split_at_marked_boundary_passes_with_member_lemmas():
    line = gold("dharma-kṣetre", "dharma-kṣetra")
    pred = [tok("Darma", "Darma", cwn=True), tok("kzetre", "kzetra")]
    ls = eg.score_line(line, pred)
    assert ls.n_right == 1 and ls.exact and ls.flag_errors == 0
    assert len(ls.lemmas) == 2 and all(x.first_ok for x in ls.lemmas)


def test_split_at_unmarked_place_fails():
    line = gold("dharma-kṣetre", "dharma-kṣetra")
    pred = [tok("Dar", "Dar", cwn=True), tok("makzetre", "makzetra")]
    assert eg.score_line(line, pred).n_right == 0
    # splitting a member itself is also not at a marked boundary
    line = gold("kṣetre gacchati", "kṣetra gam")
    pred = [tok("kzet", "kzet"), tok("re"), tok("gacCati", "gam")]
    ls = eg.score_line(line, pred)
    assert [w.ok for w in ls.words] == [False, True]


def test_extra_token_means_line_not_exact():
    line = gold("rāmaḥ gacchati", "rāma gam")
    ls = eg.score_line(line, [tok("rAmas", "rAma"), tok("ca"), tok("gacCati", "gam")])
    assert ls.n_right == 2 and not ls.exact


def test_empty_prediction():
    ls = eg.score_line(g3(), [])
    assert ls.n_right == 0 and not ls.exact and ls.lemmas == []


def test_wrong_flag_on_right_division_is_reported_not_failed():
    line = gold("tad-yathā", "tad-yathā")
    ls = eg.score_line(line, [tok("tat", "tad"), tok("yaTA", "yaTA")])
    assert ls.n_right == 1 and ls.flag_errors == 1


# --------------------------------------------------------------------------- #
# lemma
# --------------------------------------------------------------------------- #

def test_wrong_lemma_fails_first_but_any_reading_counts():
    pred = perfect()
    pred[2] = tok("gacCati", readings=["gacCat", "gam"])
    ls = eg.score_line(g3(), pred)
    assert ls.n_right == 3
    bad = [x for x in ls.lemmas if not x.first_ok]
    assert len(bad) == 1 and bad[0].any_ok


def test_wrong_lemma_in_every_reading_fails_both():
    pred = perfect()
    pred[0] = tok("rAmas", readings=["ram", "rAm"])
    ls = eg.score_line(g3(), pred)
    bad = [x for x in ls.lemmas if not x.first_ok]
    assert len(bad) == 1 and not bad[0].any_ok


def test_lemma_alternatives_stem_and_root_are_accepted():
    line = gold("samavetāḥ", "samaveta/samave/i")
    for lemma, stem, root in [("samave", None, None), ("x", "samaveta", None), ("x", None, "i")]:
        ls = eg.score_line(line, [tok("samavetAs", lemma, stem=stem, root=root)])
        assert ls.lemmas[0].first_ok, (lemma, stem, root)
    ls = eg.score_line(line, [tok("samavetAs", "other")])
    assert not ls.lemmas[0].first_ok


def test_unsplit_compound_accepts_last_member_or_whole_lemma():
    line = gold("dharma-kṣetre", "dharma-kṣetra")
    for lemma in ("kzetra", "Darmakzetra"):
        ls = eg.score_line(line, [tok("Darmakzetre", lemma)])
        assert ls.lemmas[0].first_ok, lemma
    ls = eg.score_line(line, [tok("Darmakzetre", "Darma")])
    assert not ls.lemmas[0].first_ok


def test_lemma_only_counted_for_right_words():
    ls = eg.score_line(g3(), [tok("rAmasvanam", "x"), tok("gacCati", "gam")])
    assert len(ls.lemmas) == 1


def test_token_without_analyses_counts_as_wrong_lemma_and_no_gloss():
    t = Token("rAmas", "rAmas", 0, 5, [], False)
    ls = eg.score_line(gold("rāmaḥ", "rāma"), [t])
    assert ls.n_right == 1 and not ls.lemmas[0].first_ok and not ls.lemmas[0].any_ok
    assert ls.gloss_tokens == 0 and ls.morph_tokens == 0


def test_gloss_and_morpheme_coverage_use_first_reading():
    pred = perfect()
    pred[1] = tok("vanam", "vana", gloss=False, morph=False)
    ls = eg.score_line(g3(), pred)
    assert (ls.gloss_tokens, ls.morph_tokens) == (2, 2)


# --------------------------------------------------------------------------- #
# Chinese cross-check
# --------------------------------------------------------------------------- #

def terms(spec):
    return _parse_terms(spec, "test")


def test_terms_found_and_missing():
    pred = [tok("rUpam", "rUpa"), tok("SUnyatA", readings=["SUnya", "SUnyatA"])]
    ts = eg.score_terms(terms("色=rūpa 空=śūnyatā 受=vedanā"), pred)
    assert [x.first_pos for x in ts.terms] == [0, None, None]   # first reading is SUnya
    assert [x.any_pos for x in ts.terms] == [0, 1, None]


def test_term_found_only_in_a_later_reading():
    pred = [tok("x", readings=["wrong", "rUpa"])]
    ts = eg.score_terms(terms("色=rūpa"), pred)
    assert ts.terms[0].first_pos is None and ts.terms[0].any_pos == 0


def test_term_alternatives_and_stem_root():
    pred = [tok("avalokiteSvaras", "z", stem="avalokita")]
    ts = eg.score_terms(terms("觀=avalokita|avalok"), pred)
    assert ts.terms[0].first_pos == 0


def test_ordered_run_in_order_and_out_of_order():
    pred = [tok("a", "vedanA"), tok("b", "saMjYA"), tok("c", "saMskAra")]
    ts = eg.score_terms(terms("[ 受=vedanā 想=saṃjñā 行=saṃskāra ]"), pred)
    assert ts.groups_first_ok == {0: True} and ts.groups_any_ok == {0: True}
    ts = eg.score_terms(terms("[ 受=vedanā 行=saṃskāra 想=saṃjñā ]"), pred)
    assert ts.groups_first_ok == {0: False}


def test_run_order_judged_separately_for_first_and_any_readings():
    pred = [tok("a", readings=["x", "vedanA"]), tok("b", "saMjYA")]
    ts = eg.score_terms(terms("[ 想=saṃjñā 受=vedanā ]"), pred)
    # first readings: only saMjYA is found (vedanA is missing), so no order violation
    assert ts.groups_first_ok == {0: True}
    # any reading: saMjYA is at 1, vedanA at 0: out of order
    assert ts.groups_any_ok == {0: False}


def test_two_runs_are_independent():
    pred = [tok("a", "a1"), tok("b", "b1"), tok("c", "c1"), tok("d", "d1")]
    ts = eg.score_terms(terms("[ 甲=a1 乙=b1 ] [ 丙=d1 丁=c1 ]"), pred)
    assert ts.groups_first_ok == {0: True, 1: False}


def with_members(pada, lemma, members, *, extra_readings=()):
    """A token whose first reading carries ``member`` morphemes (labels in IAST, as the engine sets them)."""
    t = tok(pada, lemma)
    t.analyses[0].morphemes = ([Morpheme(m, "member", m, "x") for m in members]
                               + [Morpheme("s", "ending", "su (nom. sg.)", "")])
    for lm, mem in extra_readings:
        a = Analysis(pada=pada, pos="nominal", lemma=lm)
        a.morphemes = [Morpheme(x, "member", x, "x") for x in mem]
        t.analyses.append(a)
    return t


def test_member_morphemes_satisfy_terms_the_token_level_misses():
    pred = [with_members("avalokiteSvaras", "avalokiteSvara", ["avalokita", "īśvara"])]
    ts = eg.score_terms(terms("觀=avalokita 自在=īśvara"), pred)
    assert [x.first_pos for x in ts.terms] == [None, None]          # token level: unsplit
    assert [x.m_first for x in ts.terms] == [(0, 0), (0, 1)]        # (token, member)
    assert [x.m_any for x in ts.terms] == [(0, 0), (0, 1)]


def test_one_unsplit_compound_satisfies_two_terms_of_a_run_in_order():
    pred = [with_members("prajYApAramitA", "prajYApAramitA", ["prajñā", "pāramitā"])]
    ts = eg.score_terms(terms("[ 般若=prajñā 波羅蜜多=pāramitā ]"), pred)
    assert [x.first_pos for x in ts.terms] == [None, None]
    assert ts.groups_m_first_ok == {0: True} and ts.groups_m_any_ok == {0: True}
    ts = eg.score_terms(terms("[ 波羅蜜多=pāramitā 般若=prajñā ]"), pred)
    assert ts.groups_m_first_ok == {0: False}       # the members stand in the other order


def test_member_match_of_a_later_reading_counts_only_for_any():
    pred = [with_members("x", "wrong", ["a"], extra_readings=[("other", ["īśvara"])])]
    ts = eg.score_terms(terms("自在=īśvara"), pred)
    assert ts.terms[0].m_first is None and ts.terms[0].m_any == (0, 0)


def test_token_lemma_and_members_in_one_run_are_ordered_by_member_index():
    pred = [with_members("prajYApAramitA", "prajYApAramitA", ["prajñā", "pāramitā"])]
    # the whole lemma is at (0, -1), before its members
    ts = eg.score_terms(terms("[ 經=prajñāpāramitā 般若=prajñā ]"), pred)
    assert ts.groups_m_first_ok == {0: True}
    ts = eg.score_terms(terms("[ 般若=prajñā 經=prajñāpāramitā ]"), pred)
    assert ts.groups_m_first_ok == {0: False}


def test_member_label_with_a_space_is_ignored():
    t = tok("kaScit", "kim")
    t.analyses[0].morphemes = [Morpheme("cit", "member", "cit (indefinite particle)", "some")]
    ts = eg.score_terms(terms("誰=cit"), [t])
    assert ts.terms[0].m_first is None


# --------------------------------------------------------------------------- #
# totals
# --------------------------------------------------------------------------- #

def test_totals_add_up():
    line = g3()
    ls = eg.score_line(line, perfect())
    t = eg.totals([(line, ls, None, [])])
    assert t["words"] == 3 and t["right"] == 3 and t["exact"] == 1 and t["lines"] == 1
    assert t["lem_n"] == 3 and t["lem_first"] == 3 and t["tokens"] == 3


def test_display_helpers():
    assert eg.pred_padaccheda([tok("Darma", cwn=True), tok("kzetre")]) == "dharma-kṣetre"
    assert eg.pred_padaccheda([tok("rAmas"), tok("gacCati")]) == "rāmaḥ gacchati"


# --------------------------------------------------------------------------- #
# the real engine
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def engine():
    from sktwords.engine import Engine
    return Engine()


@needs_data
@pytest.mark.parametrize("name", list(eg.FIXTURES))
def test_scoring_the_real_engine_completes_and_is_consistent(engine, name):
    rows = eg.run_file(name, engine)
    assert len(rows) == len(goldfmt.load(name))
    t = eg.totals(rows)
    assert t["words"] == sum(len(line.words) for line, *_ in rows) > 0
    assert 0 <= t["right"] <= t["words"]
    assert 0 <= t["exact"] <= t["lines"]
    assert t["lem_first"] <= t["lem_any"] <= t["lem_n"]
    assert t["gloss"] <= t["tokens"] and t["morph"] <= t["tokens"]
    assert t["terms"] >= t["t_any"] >= t["t_first"] or t["terms"] == 0
    assert t["terms"] >= t["tm_any"] >= t["tm_first"] >= t["t_first"] or t["terms"] == 0
    assert t["tm_any"] >= t["t_any"]
    # every right word contributes at least one token to the lemma count
    assert t["lem_n"] >= t["right"]
    for line, ls, ts, _ in rows:
        assert ls.n_words == len(line.words)
        assert ls.exact == (ls.n_right == ls.n_words and sum(len(w.tokens) for w in ls.words) == ls.n_tokens)
    report = eg.format_report(name, rows)
    assert "--- totals" in report
    assert eg.to_json(name, rows)["totals"] == t
