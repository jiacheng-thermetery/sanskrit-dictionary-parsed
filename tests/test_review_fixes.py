"""Regressions for the findings of the end-to-end review (F1 ... F25).

Each test names the finding it guards. Most need the vidyut data.
"""

from __future__ import annotations

import io

import pytest

from sktwords import cli, paths, translit
from sktwords.engine import Engine, detect_scheme
from sktwords.lexicon import Lexicon, concise, is_reference_sense
from sktwords.render import render_text

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt --setup`)")


@pytest.fixture(scope="module")
def lex(tmp_path_factory):
    """A lexicon that cannot see an installed Monier-Williams database."""
    return Lexicon(data_dir=tmp_path_factory.mktemp("nomw"))


@pytest.fixture(scope="module")
def engine(lex):
    return Engine(lexicon=lex)


def _tokens(engine, text, scheme="iast"):
    [res] = engine.analyze(text, scheme=scheme)
    return res.segmentations[0].tokens


def _token(engine, text, pada, scheme="iast"):
    return next(t for t in _tokens(engine, text, scheme) if t.pada == pada)


# --- no data needed ------------------------------------------------------------ #


def test_f4_cross_references_are_recognised():
    for ref in ("&c. See under vi-√ rañj.", "See s.v. p. 564.", "id.", "&c.",
                "= asta-kṣitibhṛt, q.v.", "See √ śrambh.", "&c. See p. 1103, col. 1."):
        assert is_reference_sense(ref), ref
    for real in ("discoloured, changed in colour", "laid, placed, deposited", "a seer"):
        assert not is_reference_sense(real), real


def test_f21_names_come_after_the_common_senses():
    assert concise("name of a village; Acacia sirissa; a tree") == \
        "a tree; name of a village; Acacia sirissa"


def test_f5_unreadable_characters_are_found():
    assert translit.unreadable("rAmò vanaM", "rāmo vanaṁ") == ["ò"]
    assert translit.unreadable("kr2zRaH", "kRShNaH") == ["2"]
    assert translit.unreadable("rAmaH 12 .", "rāmaḥ 12 .") == []


def test_f5_f15_scheme_detection():
    assert detect_scheme("kṛṣṇo 'rjunaṁ vadati") == "iast"
    assert detect_scheme("rāmo vanaṁ gacchati") == "iast"
    assert detect_scheme("kr̥ṣṇō vadati") == "iso"
    assert detect_scheme("k.r.s.no 'rjuna.m vadati") == "velthuis"
    assert detect_scheme("rAmo vanaM gacchati. sItA vadati") == "hk"


def test_f5_iast_dot_above_anusvara():
    assert translit.to_slp1("vanaṁ", "iast") == "vanaM"


def test_f24_broken_pipe_is_quiet(monkeypatch, capsys):
    class Closed(io.StringIO):
        def write(self, s):
            raise BrokenPipeError(32, "Broken pipe")

        def isatty(self):
            return False

    class FakeEngine:
        segmenter_name = "Segmenter"
        warnings: list = []

        def analyze(self, *a, **k):
            raise BrokenPipeError(32, "Broken pipe")

    monkeypatch.setattr(cli.setup_data, "vidyut_data_present", lambda d=None: True)
    monkeypatch.setattr(cli, "_make_engine", lambda d=None: FakeEngine())
    assert cli.main(["rAmaH"]) == 0
    assert "error" not in capsys.readouterr().err


@pytest.mark.parametrize("word", ["exit", "quit", ":q", "EXIT"])
def test_f22_quit_words_end_the_prompt(word, monkeypatch, capsys):
    feed = iter([word, "should not be read"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(feed))
    assert list(cli._interactive()) == []


# --- with data ------------------------------------------------------------------ #


@needs_data
@pytest.mark.parametrize("text, pada, words", [
    ("kṣaṇasaṃpad iyaṃ sudurlabhā", "durlaBA", ("hard to obtain",)),       # not Alhagi Maurorum
    ("tanvī śyāmā", "tanvI", ("slender", "thin")),                        # not a metre
])
def test_f1_feminine_of_an_adjective_has_the_adjective_meaning(engine, text, pada, words):
    tok = _token(engine, text, pada)
    first = tok.analyses[0].glosses[0].text
    assert any(w in first for w in words), first


@needs_data
def test_f1_feminine_compound_adjective_shows_its_members(engine):
    a = _token(engine, "nivṛttis tu mahāphalā", "mahAPalA").analyses[0]
    assert [m.form for m in a.morphemes if m.kind == "member"] == ["mahA", "Pala"]


@needs_data
def test_f1_feminine_noun_in_its_own_right_keeps_its_meaning(lex):
    assert lex.lookup("BAryA", "nominal", "f")[0].text.startswith("wife")


@needs_data
@pytest.mark.parametrize("word, good, bad", [
    ("suptasya", "asleep", "braids"),
    ("hftam", "take", "portion"),
    ("rUQaH", "climb", "scar"),
])
def test_f2_participle_meaning_is_not_a_noun_homograph(engine, word, good, bad):
    a = next(x for x in engine.word(word, "slp1") if x.pos == "participle")
    first = a.glosses[0].text
    assert good in first and bad not in " ".join(g.text for g in a.glosses), first


@needs_data
def test_f3_name_of_another_gender_does_not_hide_the_meaning(lex):
    # Sakti as the n. last member of a bahuvrIhi: "power", not "name of a sage"
    assert lex.lookup("Sakti", "nominal", "n")[0].text.startswith("power")


@needs_data
def test_f3_compound_member_with_only_a_name_shows_its_members(engine):
    tok = _token(engine, "nīcair gacchaty upari ca daśā cakranemikrameṇa", "cakranemi")
    assert [m.form for m in tok.analyses[0].morphemes if m.kind == "member"] == ["cakra", "nemi"]
    out = render_text(engine.analyze("cakranemikrameṇa", scheme="iast")[0])
    assert 'cakra "wheel"' in out


@needs_data
def test_f6_periphrastic_perfect_across_a_space(engine):
    toks = _tokens(engine, "tarkayām āsa sīteti")
    assert toks[0].pada == "tarkayAmAsa"
    a = toks[0].analyses[0]
    assert (a.pos, a.root, a.tense) == ("verb", "tark", "lit")


@needs_data
def test_f6_no_neuter_of_a_long_vowel_stem(engine):
    assert all(a.gender != "n" for a in engine.morph.analyze("cintayAm"))
    # where the kosha's "neuter" row is the feminine form, it is read as the feminine
    assert [(a.gender, a.case) for a in engine.morph.analyze("DfzwatayA")] == [("f", "ins")]


@needs_data
def test_f8_no_compound_across_a_printed_space(engine):
    toks = _tokens(engine, "raṃhaḥ śiloccaye")
    assert [t.pada for t in toks] == ["raMhas", "Siloccaye"]
    assert not toks[0].compound_with_next


@needs_data
def test_f8_letters_iast_does_not_have_are_reported(engine):
    engine.analyze("rāmaḥ hello world", scheme="iast")
    assert any("not used in IAST" in w for w in engine.warnings)


@needs_data
def test_f5_ia_st_with_dot_above_is_read_whole(engine):
    res = engine.analyze("kṛṣṇo 'rjunaṁ vadati")
    assert [t.pada for t in res[0].segmentations[0].tokens] == ["kfzRas", "arjunam", "vadati"]
    assert engine.warnings == []


@needs_data
def test_f15_velthuis_and_itrans_are_not_cut_at_their_dots(engine):
    res = engine.analyze("k.r.s.no 'rjuna.m vadati")
    assert len(res) == 1 and res[0].input == "k.r.s.no 'rjuna.m vadati"
    assert [t.pada for t in res[0].segmentations[0].tokens] == ["kfzRas", "arjunam", "vadati"]
    res = engine.analyze("kRRiShNo.arjunaM vadati", scheme="itrans")
    assert len(res) == 1 and res[0].input == "kRRiShNo.arjunaM vadati"


@needs_data
def test_f15_an_unknown_letter_is_reported_and_the_line_is_kept(engine):
    res = engine.analyze("kRShNaH arjunaM vadati", scheme="itrans")
    assert engine.warnings and "could not read" in engine.warnings[0]
    assert [t.pada for t in res[0].segmentations[0].tokens][-2:] == ["arjunam", "vadati"]


@needs_data
def test_f10_indeclinable_in_pausa(engine):
    a = engine.word("svit", "slp1")[0]
    assert (a.pos, a.lemma) == ("indeclinable", "svid")
    out = render_text(engine.analyze("atha kadācid avasannāyām", scheme="iast")[0])
    assert "= atha | kadācit |" in out


@needs_data
@pytest.mark.parametrize("text, pada", [("kathaṃ etat", "kaTam"), ("naiko ṛṣir", "ekas")])
def test_f11_printed_spellings_are_read(engine, text, pada):
    tok = _token(engine, text, pada)
    assert tok.analyses


@needs_data
def test_f12_ahan_has_a_meaning(engine):
    a = engine.word("ahnA", "slp1")[0]
    assert a.lemma == "ahan" and "day" in a.glosses[0].text


@needs_data
def test_f14_perfect_asa_means_was(engine):
    a = engine.word("Asa", "slp1")[0]
    assert a.root == "as" and a.glosses[0].text.startswith("to be")


@needs_data
def test_f16_other_division_only_when_it_is_a_reading(engine):
    out = render_text(engine.analyze("rāmaḥ", scheme="iast")[0])
    assert "other division" not in out
    out = render_text(engine.analyze("rāmo vanaṃ gacchati", scheme="iast")[0])
    assert "other division" not in out


@needs_data
def test_f19_sanskrit_inside_a_gloss_is_in_the_output_script(engine):
    out = render_text(engine.analyze("yathā", scheme="iast")[0])
    assert "(yathā ... tathā)" in out and "yaTA" not in out
    out = render_text(engine.analyze("yathā", scheme="iast")[0], script="deva")
    assert "{" not in out and "yaTA" not in out


@needs_data
def test_f20_morpheme_table(engine):
    def forms(text, pada):
        return [(m.form, m.kind) for m in _token(engine, text, pada).analyses[0].morphemes]
    assert ("A", "reduplication") in forms("sītām avāpa", "avApa")
    assert ("A", "taddhita") in forms("yatraitās tu", "etAs")
    assert forms("hetoḥ", "hetos")[:2] == [("hetu", "stem"), ("os", "ending")]
    secondary = [m for m in _token(engine, "kāryate", "kAryate").analyses[0].morphemes
                 if m.kind == "secondary"]
    assert secondary and secondary[0].label.startswith("ṇic")


@needs_data
def test_f20_vati_is_an_indeclinable(engine):
    a = engine.word("brAhmaRavat", "slp1")[0]
    assert a.pos == "indeclinable"
    assert any(m.label.startswith("vati") for m in a.morphemes)


@needs_data
def test_f13_krt_derivative_is_not_cut_into_homographs(engine):
    a = _token(engine, "samādhim āsthāya", "samADim").analyses[0]
    assert not any(m.kind == "member" for m in a.morphemes)


@needs_data
def test_f21_common_words_have_their_usual_sense(engine):
    assert "understand" in engine.word("avehi", "slp1")[0].glosses[0].text
    assert "little" in engine.word("stoka", "slp1")[0].glosses[0].text


@needs_data
def test_f25_unglossed_compound_shows_its_members(engine):
    a = _token(engine, "pracchannaguptaṃ dhanam", "pracCannaguptam").analyses[0]
    assert [m.form for m in a.morphemes if m.kind == "member"] == ["pracCanna", "gupta"]


@needs_data
def test_f23_brief_columns_do_not_grow_with_a_long_compound(engine):
    long = ("anekaratnamaṇimuktāpravālavaiḍūryasphaṭikasuvarṇarajatamayaprāsādaśikhara"
            "gavākṣajālopaśobhitā nagarī")
    out = render_text(engine.analyze(long, scheme="iast")[0], brief=True)
    row = next(ln for ln in out.splitlines() if ln.startswith("nagarī"))
    assert row.index("nagarī f.") < 40


# --- third round: findings not reached before, and the acceptance texts --------------- #


@needs_data
def test_a_derivative_of_an_indeclinable_with_its_vowel_shortened(engine):
    # miTyA "falsely" -> miTya-tva (and the negated amiTya-tva): one word, labelled
    for text, lemma in (("amithyatvāt", "amiTyatva"), ("mithyatvena", "miTyatva")):
        [tok] = _tokens(engine, text)
        a = tok.analyses[0]
        assert a.lemma == lemma and "final vowel shortened" in a.label_en
        rows = [m for m in a.morphemes if m.kind == "stem"]
        assert rows and rows[-1].gloss, rows


@needs_data
def test_a_a_pile_of_fragments_is_one_unknown_word(engine):
    toks = _tokens(engine, "rāmaḥ computer gacchati")
    assert [t.pada for t in toks] == ["rAmas", "computer", "gacCati"]
    assert not toks[1].analyses


@needs_data
@pytest.mark.parametrize("text, padas", [
    ("vane phalāni", ["vane", "PalAni"]),          # not vane + aPalAni
    ("gate bodhi svāhā", ["gate", "boDi", "svAhA"]),
    ("vane 'pi", ["vane", "api"]),                 # the avagraha printed: elision
])
def test_b_no_elided_a_after_e_before_a_space_without_avagraha(engine, text, padas):
    assert [t.pada for t in _tokens(engine, text)] == padas


@needs_data
@pytest.mark.parametrize("word", ["caramāṇaḥ", "labhamānaḥ", "vardhamānam"])
def test_c_present_middle_participle_is_sanac_cut_before_the_m(engine, word):
    [tok] = _tokens(engine, word)
    a = tok.analyses[0]
    assert a.krt == "SAnac" and "habit" not in a.label_en
    forms = [m.form for m in a.morphemes]
    krt = next(m for m in a.morphemes if m.kind == "krt")
    assert krt.form[0] == "m" and "muk" in krt.label and "cānaś" not in krt.label, forms
    assert not any(m.kind == "vikarana" and m.form.endswith("m") for m in a.morphemes), forms


@needs_data
@pytest.mark.parametrize("text, pada, lemma", [
    ("caryāṃ carati", "caryAm", "caryA"),
    ("kriyāṃ karoti", "kriyAm", "kriyA"),
])
def test_d_feminine_action_noun_before_the_gerundive(engine, text, pada, lemma):
    tok = _token(engine, text, pada)
    assert tok.analyses[0].lemma == lemma
    assert any(a.krt for a in tok.analyses[1:])          # the gerundive is still offered


@needs_data
def test_e_member_that_is_itself_a_compound_shows_its_members(engine):
    out = render_text(engine.analyze("prajñāpāramitācaryām", scheme="iast")[0])
    line = next(x for x in out.splitlines() if x.strip().startswith("prajñāpāramitā- "))
    assert 'prajñā "wisdom"' in line and "as one word" in line


@needs_data
def test_e_member_that_is_a_derivative_is_not_cut(engine):
    out = render_text(engine.analyze("sādhanapadam", scheme="iast")[0])
    line = next(x for x in out.splitlines() if x.strip().startswith("sādhana- "))
    assert "+" not in line


@needs_data
def test_f7_feminine_singular_beside_a_feminine_singular(engine):
    toks = _tokens(engine, "madhye kṣāmā cakitahariṇīprekṣaṇā nimnanābhiḥ")
    assert "prekzaRA" in [t.pada for t in toks]


@needs_data
def test_f18_adjective_takes_the_gender_of_its_neighbour(engine):
    a = _token(engine, "dharmasya tattvaṃ nihitaṃ guhāyām", "nihitam").analyses[0]
    assert a.gender == "n"


@needs_data
@pytest.mark.parametrize("text, padas", [
    ("lajjānamramukhī bālā", ["lajjA", "namra", "muKI", "bAlA"]),
    ("adhyāso nāma atasmiṃs tadbuddhiḥ", ["aDyAsas", "nAma", "a", "tasmin", "tat", "budDis"]),
])
def test_f9_compounds_are_not_split_into_non_words(engine, text, padas):
    assert [t.pada for t in _tokens(engine, text)] == padas


@needs_data
def test_f9_body_part_feminine_in_i(engine):
    a = engine.morph.analyze("muKI")[0]
    assert (a.lemma, a.gender, a.case) == ("muKa", "f", "nom")


@needs_data
def test_f14_dual_and_benedictive_are_rare(engine):
    a = _token(engine, "kim ivānyat prahariṣyato vidheḥ", "praharizyatas").analyses[0]
    assert a.pos == "participle" and a.case == "gen"


@needs_data
def test_f20_line_final_s_as_the_dictionary_spells_it(engine):
    toks = _tokens(engine, "na pūjyante sarvās")
    assert toks[-1].pada == "sarvAs" and not toks[-2].compound_with_next


def test_f4_markup_and_etc_are_dropped_from_mw():
    from sktwords.lexicon import _clean_mw
    assert _clean_mw("{{Lbody=5777}}") == ""
    assert _clean_mw("godhead, divinity, &c.") == "godhead, divinity"
    assert _clean_mw("f. id.") == ""


@needs_data
def test_f20_vati_after_a_compound_member(engine):
    a = _token(engine, "paṅgvandhavad ubhayor api", "anDavat").analyses[0]
    assert a.pos == "indeclinable"


@needs_data
def test_agreement_bonus_does_not_cut_a_word_in_two(engine):
    # SUnyatAyA na: the genitive/ablative with its visarga dropped, not SUnyatA + yA
    toks = _tokens(engine, "rūpān na pṛthak śūnyatā śūnyatāyā na pṛthag rūpam")
    assert [t.pada for t in toks] == ["rUpAt", "na", "pfTak", "SUnyatA", "SUnyatAyAs",
                                      "na", "pfTak", "rUpam"]
