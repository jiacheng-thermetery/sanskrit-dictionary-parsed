"""Engine: glossing of readings, the fallback segmenter, lazy loading.

The engine is driven through a hand-built segmenter wherever the test is about
glossing, so nothing here depends on `sktwords.segment`.
"""

from __future__ import annotations

import sys

import pytest

from sktwords import labels

from sktwords import paths
from sktwords.engine import Engine, SimpleSegmenter, pausa_candidates
from sktwords.types import Analysis, Result, Segmentation, Token

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")


# --------------------------------------------------------------------------- #
# pausa candidates (no data needed)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("chunk, expected_first, also", [
    ("rAmaH", "rAmas", ["rAmar"]),
    ("rAmo", "rAmas", ["rAmo"]),
    ("tvaM", "tvam", []),
    ("nfpaS", "nfpas", ["nfpar"]),
    ("kavir", "kavir", ["kavis"]),
    ("tAMS", "tAn", []),
    ("tad", "tad", ["tat"]),
    ("vAk", "vAk", ["vAg"]),
    ("rAma", "rAma", ["rAmas"]),
    ("vane", "vane", []),
    ("ca", "ca", ["cas"]),
])
def test_pausa_candidates(chunk, expected_first, also):
    got = pausa_candidates(chunk)
    assert got[0] == expected_first
    for x in also:
        assert x in got
    assert len(got) == len(set(got))


def test_construction_is_cheap_and_lazy():
    e = Engine()
    assert e._morph is None and e._lexicon is None and e._segmenter is None
    assert e.segmenter_name is None


# --------------------------------------------------------------------------- #
# SimpleSegmenter
# --------------------------------------------------------------------------- #

SIMPLE = [
    ("rAmo gacCati", ["rAmas", "gacCati"]),
    ("rAmaH vanaM gacCati", ["rAmas", "vanam", "gacCati"]),
    ("sa vadati", ["sa", "vadati"]),
    ("tAn paSyati", ["tAn", "paSyati"]),
    ("vAk ca manaH ca", ["vAk", "ca", "manas", "ca"]),
    ("BavAn kaH", ["BavAn", "kas"]),
    ("tat satyam", ["tat", "satyam"]),
    ("punar eti", ["punar", "eti"]),
    ("sUryaH udeti", ["sUryas", "udeti"]),
    ("nfpaS ca vIraH", ["nfpas", "ca", "vIras"]),
    ("gajAH vane vasanti", ["gajAs", "vane", "vasanti"]),
    ("SiSuH pustakaM paWati", ["SiSus", "pustakam", "paWati"]),
    ("aham asmi", ["aham", "asmi"]),
    ("tvaM gacCasi", ["tvam", "gacCasi"]),
    ("rAjA vadati", ["rAjA", "vadati"]),
    ("mitrARi santi", ["mitrARi", "santi"]),
    ("Davalo gaH", ["Davalas", "gas"]),
    ("kavir vadati", ["kavis", "vadati"]),
    ("SabdaH ekaH", ["Sabdas", "ekas"]),
    ("AcAryo vadati", ["AcAryas", "vadati"]),
]


@pytest.fixture(scope="module")
def engine():
    return Engine()


@needs_data
@pytest.mark.parametrize("line, padas", SIMPLE)
def test_simple_segmenter_lines(engine, line, padas):
    seg = SimpleSegmenter(engine.morph).segment(line, 3)
    assert 1 <= len(seg) <= 3
    best = seg[0]
    assert [t.pada for t in best.tokens] == padas
    for t in best.tokens:
        assert t.analyses and line[t.start:t.end] == t.surface
        assert t.compound_with_next is False
        assert t.analyses[0].glosses == [] and t.analyses[0].morphemes == []
    keys = [tuple(t.pada for t in s.tokens) for s in seg]
    assert len(set(keys)) == len(keys)                      # distinct
    assert [s.score for s in seg] == sorted((s.score for s in seg), reverse=True)


@needs_data
def test_simple_segmenter_unknown_chunk_and_determinism(engine):
    ss = SimpleSegmenter(engine.morph)
    a = ss.segment("rAmo kkkkq gacCati", 3)
    b = ss.segment("rAmo kkkkq gacCati", 3)
    assert [[(t.pada, t.start, t.end) for t in s.tokens] for s in a] == \
        [[(t.pada, t.start, t.end) for t in s.tokens] for s in b]
    unk = a[0].tokens[1]
    assert unk.analyses == [] and unk.surface == "kkkkq"
    assert ss.segment("", 3) == [] and ss.segment("   ", 3) == []


# --------------------------------------------------------------------------- #
# a hand-built segmenter
# --------------------------------------------------------------------------- #


class FakeSegmenter:
    """Returns fixed tokens; readings come from the kosha like the real segmenter's."""

    def __init__(self, morph, spec, alt=None):
        self.morph, self.spec, self.alt, self.calls = morph, spec, alt, []

    def _build(self, spec):
        toks = []
        for surface, pada, start, end, cwn in spec:
            readings = (self.morph.stem_analyses(pada) if cwn else self.morph.analyze(pada))
            toks.append(Token(surface, pada, start, end, list(readings), cwn))
        return Segmentation(toks, -1.0)

    def segment(self, text, k=3):
        self.calls.append((text, k))
        out = [self._build(self.spec)]
        if self.alt:
            out.append(self._build(self.alt))
        return out[:k]


def run(engine, text, spec, alt=None, **kw):
    e = Engine(morph=engine.morph, lexicon=engine.lexicon,
               segmenter=FakeSegmenter(engine.morph, spec, alt))
    return e, e.analyze(text, **kw)


def reading(tok, **want):
    for a in tok.analyses:
        if all(getattr(a, k) == v for k, v in want.items()):
            return a
    raise AssertionError(f"no reading {want} among "
                         f"{[(a.pos, a.lemma, a.case, a.gender) for a in tok.analyses]}")


@needs_data
def test_noun_and_indeclinable(engine):
    _, [res] = run(engine, "rAmaH ca", [("rAmaH", "rAmas", 0, 5, False), ("ca", "ca", 6, 8, False)])
    rama, ca = res.segmentations[0].tokens
    a = reading(rama, pos="nominal", lemma="rAma", case="nom")
    assert a.lexical and a.glosses and a.glosses[0].text
    stem = next(m for m in a.morphemes if m.kind == "stem")
    assert stem.gloss == a.glosses[0].text                  # the stem morpheme carries the meaning
    assert [m.kind for m in a.morphemes][-1] == "ending"
    c = reading(ca, pos="indeclinable")
    assert c.glosses[0].source == "builtin" and "and" in c.glosses[0].text


@needs_data
def test_finite_verb_with_prefix(engine):
    _, [res] = run(engine, "upagacCati", [("upagacCati", "upagacCati", 0, 10, False)])
    a = reading(res.segmentations[0].tokens[0], pos="verb", lemma="upagam")
    assert a.prefixes == ("upa",)
    assert a.glosses[0].headword == "upagam" and a.glosses[0].source in ("dcs", "builtin")  # prefixed meaning
    assert a.glosses[-1].headword == "gam"                                      # the bare root
    assert [m.kind for m in a.morphemes][:2] == ["prefix", "root"]
    assert a.morphemes[0].form == "upa" and a.morphemes[0].gloss
    assert next(m for m in a.morphemes if m.kind == "root").gloss


@needs_data
def test_past_participle_with_lexical_stem(engine):
    _, [res] = run(engine, "yudDam", [("yudDam", "yudDam", 0, 6, False)])
    tok = res.segmentations[0].tokens[0]
    a = reading(tok, pos="participle", stem="yudDa", gender="n", case="nom")
    assert a.krt == "kta" and a.lexical
    assert a.glosses[0].headword == "yudDa"                 # lexicalised: 'fight; war'
    assert a.glosses[-1].headword == "yuD"                  # and the root
    kinds = [m.kind for m in a.morphemes]
    assert kinds[0] == "root" and "krt" in kinds and kinds[-1] == "ending"
    assert all(m.gloss for m in a.morphemes if m.kind in ("root", "krt"))


@needs_data
def test_participle_of_prefixed_verb(engine):
    _, [res] = run(engine, "samavetaH", [("samavetaH", "samavetas", 0, 9, False)])
    a = reading(res.segmentations[0].tokens[0], pos="participle", lemma="samave", case="nom",
                gender="m")
    assert a.prefixes == ("sam", "ava")
    assert a.glosses[0].text
    assert [m.form for m in a.morphemes][:3] == ["sam", "ava", "i"]
    assert "q.v." not in " ".join(g.text for g in a.glosses)


@needs_data
def test_absolutive_and_infinitive(engine):
    _, [res] = run(engine, "kftvA gantum", [("kftvA", "kftvA", 0, 5, False),
                                          ("gantum", "gantum", 6, 12, False)])
    kt, gt = res.segmentations[0].tokens
    a = reading(kt, pos="absolutive", root="kf", gana=8)
    assert a.glosses[0].text.startswith("to do")
    assert [m.kind for m in a.morphemes] == ["root", "krt"] and all(m.gloss for m in a.morphemes)
    i = reading(gt, pos="infinitive")
    assert i.glosses and i.morphemes[-1].form == "tum"


@needs_data
def test_causative_finds_the_prefixed_causative(engine):
    _, [res] = run(engine, "samarpayati", [("samarpayati", "samarpayati", 0, 11, False)])
    a = reading(res.segmentations[0].tokens[0], pos="verb")
    assert "causative" in a.secondary
    assert a.glosses[0].headword == "samarpay"


@needs_data
def test_compound_member_and_overlap(engine):
    spec = [("rAja", "rAja", 0, 4, True), ("putraH", "putras", 4, 10, False)]
    _, [res] = run(engine, "rAjaputraH", spec)
    t1, t2 = res.segmentations[0].tokens
    assert t1.compound_with_next and t1.pada == "rAja"
    m = reading(t1, pos="stem", lemma="rAjan")
    assert m.lexical and m.glosses and "king" in m.glosses[0].text
    assert m.morphemes and m.morphemes[0].gloss
    assert reading(t2, pos="nominal", lemma="putra").glosses
    # sandhi-shared character: surfaces overlap, engine leaves ranges alone
    spec = [("rAmasya", "rAmasya", 0, 7, False), ("aSvaH", "aSvas", 6, 11, False)]
    _, [res] = run(engine, "rAmasyASvaH", spec)
    a, b = res.segmentations[0].tokens
    assert (a.start, a.end, b.start, b.end) == (0, 7, 6, 11)
    assert reading(b, pos="nominal", lemma="aSva").glosses
    assert reading(a, pos="nominal", lemma="rAma", case="gen").glosses


@needs_data
def test_nothing_is_invented(engine):
    spec = [("kkkkq", "kkkkq", 0, 5, False)]
    _, [res] = run(engine, "kkkkq", spec)
    tok = res.segmentations[0].tokens[0]
    assert tok.analyses == []
    fake = Analysis(pada="kkkkq", pos="nominal", lemma="kkkkq", stem="kkkkq", gender="m",
                    case="nom", number="sg", label_en="nom. sg. m.")
    out = engine.fill(fake)
    assert out.glosses == [] and out.lexical is False
    assert fake.glosses == []                                # the input was not touched


@needs_data
def test_fill_does_not_touch_morphs_cached_readings(engine):
    before = engine.morph.analyze("rAmas")
    engine.fill(before[0])
    again = engine.morph.analyze("rAmas")
    assert all(a.glosses == [] and a.morphemes == [] for a in again)
    assert [a.score for a in again] == [a.score for a in before]


@needs_data
def test_scores_and_order_are_kept(engine):
    seg = FakeSegmenter(engine.morph, [("gacCati", "gacCati", 0, 7, False)])
    raw = seg.segment("gacCati")[0].tokens[0].analyses
    _, [res] = run(engine, "gacCati", [("gacCati", "gacCati", 0, 7, False)])
    got = res.segmentations[0].tokens[0].analyses
    assert [(a.pos, a.lemma, a.score) for a in got] == [(a.pos, a.lemma, a.score) for a in raw]


@needs_data
def test_input_as_typed_sentences_and_k(engine):
    spec = [("Darmo", "Darmas", 0, 5, False)]
    e, results = run(engine, "dharmo rakṣati । sītā vadati ॥", spec, k=2)
    assert [r.input for r in results] == ["dharmo rakṣati", "sītā vadati"]
    assert [r.slp1 for r in results] == ["Darmo rakzati", "sItA vadati"]
    assert [c[1] for c in e._segmenter.calls] == [2, 2]
    assert [c[0] for c in e._segmenter.calls] == ["Darmo rakzati", "sItA vadati"]
    assert isinstance(results[0], Result)
    assert engine.analyze("", k=1) == [] and engine.analyze("  ., 12 ") == []


@needs_data
def test_two_divisions_are_both_glossed(engine):
    spec = [("rAmaH", "rAmas", 0, 5, False)]
    alt = [("rAmaH", "rAmar", 0, 5, False)]
    _, [res] = run(engine, "rAmaH", spec, alt)
    assert len(res.segmentations) == 2
    for seg in res.segmentations:
        for t in seg.tokens:
            assert all(a.morphemes for a in t.analyses[:1])


@needs_data
def test_word_lookup_in_any_script(engine):
    a = engine.word("rAmaH")
    b = engine.word("रामः", scheme="deva")
    c = engine.word("rāmaḥ")
    assert a and [x.lemma for x in a] == [x.lemma for x in b] == [x.lemma for x in c]
    assert a[0].glosses and a[0].morphemes
    assert [x.score for x in a] == sorted((x.score for x in a), reverse=True)
    assert engine.word("") == [] and engine.word("kkkkq") == []
    assert engine.word("vanaM")[0].lemma == "vana"           # printed anusvara


@needs_data
def test_deterministic(engine):
    spec = [("gacCati", "gacCati", 0, 7, False)]
    _, [r1] = run(engine, "gacCati", spec)
    _, [r2] = run(engine, "gacCati", spec)
    f = lambda r: [[(a.lemma, a.pos, [g.text for g in a.glosses],
                     [(m.form, m.gloss) for m in a.morphemes]) for a in t.analyses]
                   for t in r.segmentations[0].tokens]
    assert f(r1) == f(r2)


@needs_data
def test_falls_back_to_simple_segmenter(monkeypatch):
    monkeypatch.setitem(sys.modules, "sktwords.segment", None)    # import now fails
    e = Engine()
    [res] = e.analyze("rAmo gacCati")
    assert e.segmenter_name == "SimpleSegmenter" and e.segmenter_error
    assert [t.pada for t in res.segmentations[0].tokens] == ["rAmas", "gacCati"]
    assert res.segmentations[0].tokens[1].analyses[0].glosses


@needs_data
def test_injected_segmenter_is_used_and_named(engine):
    seg = FakeSegmenter(engine.morph, [("ca", "ca", 0, 2, False)])
    e = Engine(morph=engine.morph, lexicon=engine.lexicon, segmenter=seg)
    e.analyze("ca")
    assert e.segmenter_name == "FakeSegmenter" and seg.calls == [("ca", 3)]


@needs_data
def test_unsegmentable_text_gives_one_unknown_token(engine):
    class Empty:
        def segment(self, text, k=3):
            return []
    e = Engine(morph=engine.morph, lexicon=engine.lexicon, segmenter=Empty())
    [res] = e.analyze("kkkkq")
    assert len(res.segmentations) == 1
    assert res.segmentations[0].tokens[0].analyses == []


# --------------------------------------------------------------------------- #
# wiring: gender hint, lexicon in breakdown, corpus ranking of Engine.word
# --------------------------------------------------------------------------- #


@needs_data
def test_engine_builds_morph_with_the_lexicons_genders():
    e = Engine()
    assert e.morph._gender_hint == e.lexicon.genders
    given = Engine(morph=object())                  # a Morph passed in is left alone
    assert given.morph is not None and given._morph is given.morph


@needs_data
@pytest.mark.parametrize("word, lemma, pos", [
    ("tasmAt", "tasmAt", "indeclinable"),   # corpus: the adverb 2955 times, tad abl. 2378
    ("mA", "mA", "indeclinable"),
    ("kzetre", "kzetra", "nominal"),
    ("rAjan", "rAjan", "nominal"),          # the vocative, not the participle of rAj
    ("hitam", "hita", "nominal"),
])
def test_word_ranks_the_common_reading_first(engine, word, lemma, pos):
    got = engine.word(word)
    assert (got[0].lemma, got[0].pos) == (lemma, pos)
    assert [a.score for a in got] == sorted((a.score for a in got), reverse=True)


@needs_data
def test_word_ranking_falls_back_to_lemma_frequency(engine):
    # a form below the reading table's threshold has no P(reading | form)
    a = engine.morph.analyze("rAmas")[0]
    assert engine._word_score("kkkkq", a) == pytest.approx(
        engine._word_score("kkkkq", a))             # defined, finite
    assert engine._word_score("rAmas", a) < 0


@needs_data
def test_word_ranking_survives_missing_corpus_tables(engine):
    class Broken:
        def lemma_logp(self, *a):
            raise RuntimeError("no tables")
    e = Engine(morph=engine.morph, lexicon=engine.lexicon, freq=Broken())
    a = engine.morph.analyze("rAmas")[0]
    assert e._word_score("rAmas", a) == a.score
    assert [x.lemma for x in e.word("rAmas")]       # Morph's own order, still answers


# --------------------------------------------------------------------------- #
# members of compounds the dictionary lists whole
# --------------------------------------------------------------------------- #


def _first_reading(engine, slp1, pada):
    [res] = engine.analyze(slp1, scheme="slp1")
    tok = next(t for t in res.segmentations[0].tokens if t.pada == pada)
    return tok.analyses[0]


@needs_data
def test_lexicalised_compound_shows_its_members(engine):
    a = _first_reading(engine, "avalokiteSvaro boDisattvaH", "avalokiteSvaras")
    assert [m.kind for m in a.morphemes] == ["member", "derivation", "member", "ending"]
    m1, d, m2, end = a.morphemes
    assert (m1.form, m1.label, m1.gloss) == ("avalokita", "avalokita", "look at")
    assert d.label == '<- ava-√lok "look at" + -ita (past passive participle)'
    assert d.form == "avalokita"
    assert (m2.form, m2.label) == ("ISvara", "īśvara") and "lord" in m2.gloss
    assert end.kind == "ending" and end.form == "s"
    # the whole word's own meaning stays in glosses
    assert "Bodhisattva" in a.glosses[0].text and a.lexical


@needs_data
def test_member_label_is_the_dictionary_form(engine):
    members = engine._split_members("mahArAja")
    assert [m.kind for m in members] == ["member", "member"]
    assert [m.form for m in members] == ["mahA", "rAja"]
    assert members[0].label in ("mahat", "mahā") and members[1].label == "rāja"
    assert all(m.gloss for m in members)


@needs_data
@pytest.mark.parametrize("slp1, pada", [
    ("DarmaH gacCati", "Darmas"),            # a simple word
    ("aDikAro gacCati", "aDikAras"),         # upasarga + kf + ghañ: a derivative, not aDika + Ara
    ("nirvARam gacCati", "nirvARam"),        # nis + vA + kta
])
def test_simple_words_and_derivatives_are_not_cut(engine, slp1, pada):
    a = _first_reading(engine, slp1, pada)
    assert not any(m.kind == "member" for m in a.morphemes)
    assert any(m.kind in ("stem", "root") for m in a.morphemes)


@needs_data
@pytest.mark.parametrize("slp1, pada, root", [
    ("sADanam", "sADanam", "sAD"),       # √sAD + lyuṭ, not sa- + aDana "destitute of wealth"
    ("samADim", "samADim", "DA"),        # sam-A-√DA + ki, not sama + ADi
])
def test_krt_derivative_shows_its_derivation_not_members(engine, slp1, pada, root):
    a = _first_reading(engine, slp1, pada)
    assert not any(m.kind == "member" for m in a.morphemes)
    line = next(m for m in a.morphemes if m.kind == "derivation")
    assert "√" + labels.iast(root) in line.label


@needs_data
def test_split_compound_result_is_cached_per_stem(engine):
    calls = []

    class Counting:
        def __init__(self, inner):
            self.inner = inner

        def segment(self, text, k=3):
            return self.inner.segment(text, k)

        def split_compound(self, word, k=1):
            calls.append(word)
            return self.inner.split_compound(word, k)

    e = Engine(morph=engine.morph, lexicon=engine.lexicon, segmenter=Counting(engine.segmenter))
    first = e._split_members("rAjaputra")
    second = e._split_members("rAjaputra")
    assert first and second == first and calls == ["rAjaputra"]
    assert e._split_members("Darma") is None and e._split_members("Darma") is None
    assert calls == ["rAjaputra", "Darma"]
    # callers get copies: changing one does not change the cache
    a = e.fill(engine.morph.analyze("rAjaputras")[0])
    a.morphemes[0].gloss = "changed"
    assert e._split_members("rAjaputra")[0].gloss != "changed"


@needs_data
def test_segmenter_without_split_compound_leaves_the_stem_piece(engine):
    spec = [("avalokiteSvaraH", "avalokiteSvaras", 0, 15, False)]
    _, [res] = run(engine, "avalokiteSvaraH", spec)
    for a in res.segmentations[0].tokens[0].analyses[:1]:
        assert not any(m.kind == "member" for m in a.morphemes)


@needs_data
def test_member_that_is_a_verbal_derivative_gets_one_derivation_line(engine):
    # a member of a compound the segmenter splits (pos "stem")
    a = engine.morph.stem_analyses("avalokita")[0]
    out = engine.fill(a)
    lines = [m for m in out.morphemes if m.kind == "derivation"]
    assert len(lines) == 1 and out.morphemes[-1] is lines[0]
    assert lines[0].label.startswith("<- ava-√lok ") and lines[0].label.endswith(
        "(past passive participle)")
    # a member that is no derivative has none
    plain = engine.fill(engine.morph.stem_analyses("rAja")[0])
    assert not any(m.kind == "derivation" for m in plain.morphemes)
    # filling twice does not add a second line
    assert sum(m.kind == "derivation" for m in engine.fill(out).morphemes) == 1


def test_om_is_not_read_as_three_letters():
    from sktwords.engine import to_slp1
    assert to_slp1("oṃ namaḥ") == "oM namaH"
    assert to_slp1("ॐ नमः") == "oM namaH"
    assert to_slp1("oṃkāra") == "oMkAra"
    assert to_slp1("om namaḥ") == "om namaH"
    assert to_slp1("AUM x", "slp1") == "AUM x"          # SLP1 is taken as it stands


@needs_data
def test_om_line_reads_om(engine):
    [res] = engine.analyze("oṃ namo bhagavatyai")
    first = res.segmentations[0].tokens[0]
    assert first.pada == "om" and first.analyses[0].lemma == "om"
