"""Tests of the sandhi splitter (sktwords.segment).

The first part checks the junction rules themselves (no data needed). The
second part runs the Segmenter on sentences written for these tests or of the
Hitopadeśa / Nala / Raghuvaṃśa kind, and skips cleanly when vidyut's data is
not installed. Every expected split was checked by hand.
"""

from __future__ import annotations

import time

import pytest

from sktwords import paths
from sktwords.segment import (
    Segmenter,
    audit_table,
    build_index,
    forward_rules,
    join_words,
    load_table,
)
from sktwords.types import Segmentation

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")


# --------------------------------------------------------------------------- #
# Junction rules, family by family (no data needed)
# --------------------------------------------------------------------------- #

def first_join(left: str, right: str) -> str:
    return join_words(left, right)[0]


@pytest.mark.parametrize("left,right,printed", [
    # vowel fusion: savarna-dirgha, guna, vrddhi
    ("ca", "api", "cApi"),
    ("mahA", "aSvas", "mahASvas"),
    ("iti", "iva", "itIva"),
    ("maDu", "udakam", "maDUdakam"),
    ("pitf", "fRam", "pitFRam"),
    ("ca", "iti", "ceti"),
    ("mahA", "ISvaras", "maheSvaras"),
    ("sUrya", "udayas", "sUryodayas"),
    ("mahA", "fzis", "maharzis"),
    ("ca", "eva", "cEva"),
    ("mahA", "ozaDis", "mahOzaDis"),
    ("vana", "OzaDis", "vanOzaDis"),
])
def test_vowel_fusion(left, right, printed):
    assert first_join(left, right) == printed


@pytest.mark.parametrize("left,right,printed", [
    # semivowel substitution (yaN)
    ("iti", "api", "ity api"),
    ("maDu", "atra", "maDv atra"),
    ("pitf", "arTam", "pitr arTam"),
    ("nadI", "eva", "nady eva"),
])
def test_semivowel(left, right, printed):
    assert first_join(left, right) == printed


@pytest.mark.parametrize("left,right,forms", [
    # e/o + a: avagraha printed, or (less usual) omitted
    ("vane", "api", ["vane 'pi", "vane pi"]),
    ("praBo", "atra", ["praBo 'tra", "praBo tra"]),
    ("rAmas", "api", ["rAmo 'pi", "rAmo pi"]),
])
def test_avagraha(left, right, forms):
    out = join_words(left, right)
    assert out[:2] == forms


@pytest.mark.parametrize("left,right,printed", [
    # e / o / E / O before other vowels
    ("vane", "iha", "vana iha"),
    ("tasmE", "adAt", "tasmA adAt"),
    ("tO", "api", "tAv api"),
    ("viSo", "iti", "viSav iti"),
])
def test_diphthongs(left, right, printed):
    assert printed in join_words(left, right)[:2]
    assert first_join(left, right) == printed or left[-1] == "o"


@pytest.mark.parametrize("left,right,printed", [
    # visarga in all environments
    ("rAmas", "gacCati", "rAmo gacCati"),        # as + voiced -> o
    ("devAs", "gacCanti", "devA gacCanti"),      # As + voiced -> A
    ("devAs", "atra", "devA atra"),              # As + vowel -> A
    ("rAmas", "iha", "rAma iha"),                # as + vowel other than a -> a, hiatus
    ("haris", "gacCati", "harir gacCati"),       # is + voiced -> ir
    ("gurus", "atra", "gurur atra"),             # us + vowel -> ur
    ("rAmas", "ca", "rAmaS ca"),                 # before c -> S
    ("rAmas", "tatra", "rAmas tatra"),           # before t -> s
    ("rAmas", "Sete", "rAmaS Sete"),             # before a sibilant -> the sibilant
    ("rAmas", "karoti", "rAmaH karoti"),         # before k -> H
    ("haris", "ramate", "harI ramate"),          # ir + r -> I r
    ("punar", "ramate", "punA ramate"),          # final r + r -> A r
    ("punar", "api", "punar api"),               # final r before a vowel stays
    ("rAmas", "", "rAmaH"),                      # pausa
])
def test_visarga(left, right, printed):
    assert first_join(left, right) == printed


def test_sas_before_consonant_is_handled_by_segmenter_not_rules():
    # sa / eza before a consonant: the segmenter restores sas / ezas; the plain
    # rule table prints the usual o.
    assert first_join("sas", "gacCati") == "so gacCati"


@pytest.mark.parametrize("left,right,printed", [
    ("vanam", "gacCAmi", "vanaM gacCAmi"),       # m -> anusvara before a consonant
    ("vanam", "atra", "vanam atra"),             # m stays before a vowel
])
def test_final_m(left, right, printed):
    assert first_join(left, right) == printed


def test_final_m_class_nasal():
    assert "vanaN gacCAmi" in join_words("vanam", "gacCAmi")
    assert "tan nimittam" in join_words("tam", "nimittam")


@pytest.mark.parametrize("left,right,printed", [
    ("tat", "ca", "tac ca"),
    ("tat", "jalam", "taj jalam"),
    ("tat", "laBate", "tal laBate"),
    ("tat", "na", "tan na"),
    ("tat", "SrutvA", "tac CrutvA"),
    ("tat", "hi", "tad Di"),
    ("tat", "atra", "tad atra"),
    ("tat", "gacCati", "tad gacCati"),
    ("tat", "karoti", "tat karoti"),
])
def test_final_t(left, right, printed):
    assert first_join(left, right) == printed


@pytest.mark.parametrize("left,right,printed", [
    ("san", "atra", "sann atra"),                # doubling after a short vowel
    ("devAn", "atra", "devAn atra"),             # no doubling after a long one
    ("tAn", "ca", "tAMS ca"),
    ("tAn", "tatra", "tAMs tatra"),
    ("tAn", "lokAn", "tAl lokAn"),
    ("tAn", "SrutvA", "tAY CrutvA"),
    ("tAn", "jayati", "tAY jayati"),
])
def test_final_n(left, right, printed):
    assert first_join(left, right) == printed


def test_final_n_alternatives():
    assert "tAM lokAn" in join_words("tAn", "lokAn")
    assert "tAY SrutvA" in join_words("tAn", "SrutvA")


@pytest.mark.parametrize("left,right,printed", [
    ("vAk", "atra", "vAg atra"),
    ("vAk", "mama", "vAN mama"),
    ("zaw", "atra", "zaq atra"),
    ("zaw", "mAsAs", "zaR mAsAs"),
    ("ap", "mayam", "am mayam"),
    ("vAk", "hi", "vAg Gi"),
])
def test_final_stops(left, right, printed):
    assert first_join(left, right) == printed


def test_initial_ch_after_vowel():
    assert first_join("tava", "CAyA") == "tava cCAyA"
    assert "tava CAyA" in join_words("tava", "CAyA")


def test_index_has_spaceless_keys():
    index = build_index(forward_rules())
    assert any(r.first == "t" and r.second == "c" for r in index["cc"])
    assert any(r.first == "as" and r.second == "a" for r in index["o'"])
    assert any(r.fused and r.first == "a" and r.second == "a" for r in index["A"])


def test_rules_are_slp1():
    letters = set("aAiIuUfFxXeEoOMHkKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzsh'")
    for r in forward_rules():
        assert set(r.left + r.right) <= letters


@needs_data
def test_table_audit():
    rows = load_table(paths.vidyut_dir() / "sandhi" / "rules.csv")
    assert len(rows) > 1000
    found = audit_table(rows)
    # The only rows the grammar here does not produce are the wrong ones.
    assert set(found["extra"]) <= {("n", "l", "~l l"), ("n", "S", "c C"), ("n", "h", "d D")}
    # The table has no rule for a final o (vocatives, bho).
    assert "o" in found["missing_firsts"]


# --------------------------------------------------------------------------- #
# The segmenter
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def seg():
    s = Segmenter()
    s.segment("rAmo gacCati")       # warm-up
    return s


def words(segmentation: Segmentation) -> str:
    return " ".join(t.pada + ("-" if t.compound_with_next else "") for t in segmentation.tokens)


def best(seg, text: str) -> str:
    return words(seg.segment(text, 1)[0])


def in_top(seg, text: str, expected: str, k: int = 3) -> bool:
    return expected in [words(s) for s in seg.segment(text, k)]


SENTENCES = [
    # Nala
    # DCS has no lemma vIrasenasuta; it writes vIrasena- sutas (vIrasena- is a member 10 times)
    ("AsId rAjA nalo nAma vIrasenasuto balI",
     "AsIt rAjA nalas nAma vIrasena- sutas balI"),
    ("upapanno guREr izwE rUpavAn aSvakovidaH",
     "upapannas guREs izwEs rUpavAn aSva- kovidas"),
    # Raghuvamsa
    ("vAgarTAviva sampfktO vAgarTapratipattaye",
     "vAk- arTO iva sampfktO vAk- arTa- pratipattaye"),
    ("jagataH pitarO vande pArvatIparameSvarO",
     "jagatas pitarO vande pArvatI- parameSvarO"),
    # Hitopadesa
    ("asti BAgIraTItIre pAwaliputranAmaDeyaM nagaram",
     "asti BAgIraTI- tIre pAwaliputranAmaDeyam nagaram"),
    ("sa BUpatir ekadA kenApi paWyamAnaM SlokadvayaM SuSrAva",
     "sas BUpatis ekadA kena api paWyamAnam Sloka- dvayam SuSrAva"),
    # sentences written for these tests
    ("rAjA rAjYo gfham agacCat", "rAjA rAjYas gfham agacCat"),
    ("sa vane vasati", "sas vane vasati"),
    ("kaScid vyADaH", "kaScit vyADas"),
]


@needs_data
@pytest.mark.parametrize("text,expected", SENTENCES)
def test_sentences(seg, text, expected):
    assert best(seg, text) == expected


SANDHI_CASES = [
    # visarga
    ("rAmo gacCati", "rAmas gacCati"),
    ("rAmaS ca", "rAmas ca"),
    ("rAmas tatra", "rAmas tatra"),
    ("rAmaH Sete", "rAmas Sete"),
    ("rAmaS Sete", "rAmas Sete"),
    ("rAmaH karoti", "rAmas karoti"),
    ("devA atra", "devAs atra"),
    ("rAma iha", "rAmas iha"),
    ("harir gacCati", "haris gacCati"),
    ("harir atra", "haris atra"),
    ("guruS carati", "gurus carati"),
    ("guruH paWati", "gurus paWati"),
    ("punar api", "punar api"),
    ("punA ramate", "punar ramate"),
    ("sa gacCati", "sas gacCati"),
    ("eza gacCati", "ezas gacCati"),
    ("sa eva", "sas eva"),
    # m
    ("vanaM gacCAmi", "vanam gacCAmi"),
    ("vanam atra", "vanam atra"),
    # t / d
    ("tac ca", "tat ca"),
    ("taj jalam", "tat jalam"),
    ("tal laBate", "tat laBate"),
    ("tan na", "tat na"),
    ("tac CrutvA", "tat SrutvA"),
    ("tad Di", "tat hi"),
    # n
    ("sann atra", "san atra"),
    ("rAjann ehi", "rAjan ehi"),
    ("tAMS ca", "tAn ca"),
    ("tAMs tatra", "tAn tatra"),
    ("tAl lokAn", "tAn lokAn"),
    ("tAMl lokAn", "tAn lokAn"),
    ("tAY CrutvA", "tAn SrutvA"),
    ("tAY SrutvA", "tAn SrutvA"),
    # stops
    ("vAg atra", "vAk atra"),
    ("vAN mama", "vAk mama"),
    # vowels
    ("ceti", "ca iti"),
    ("cEva", "ca eva"),
    ("kenApi", "kena api"),
    ("ityapi", "iti api"),
    ("ityuktvA", "iti uktvA"),
    ("iti uktvA", "iti uktvA"),
    ("vana iha", "vane iha"),
    ("tasmA adAt", "tasmE adAt"),
    ("tAv api", "tO api"),
    ("kavI iti", "kavI iti"),
    ("gurU atra", "gurU atra"),
    # initial ch
    ("tava cCAyA", "tava CAyA"),
    # avagraha present and absent
    ("so 'ham", "sas aham"),
    ("so ham", "sas aham"),
    ("te 'pi", "te api"),
    ("te pi", "te api"),
    ("rAmo 'pi", "rAmas api"),
    ("rAmo pi", "rAmas api"),
    ("vane 'pi", "vane api"),
    ("vanepi", "vane api"),
]


@needs_data
@pytest.mark.parametrize("text,expected", SANDHI_CASES)
def test_sandhi_families(seg, text, expected):
    assert best(seg, text) == expected


COMPOUNDS = [
    # two members
    ("gajendraH", "gaja- indras"),
    ("sUryodaye", "sUrya- udaye"),
    ("Darmakzetre", "Darma- kzetre"),
    ("maharziH", "mahA- fzis"),
    # three
    ("mahArAjakumAraH", "mahA- rAja- kumAras"),
    ("nfpatipurohitAmAtyAH", "nfpati- purohita- amAtyAs"),
    # four
    ("vAgarTapratipattaye", "vAk- arTa- pratipattaye"),
    # five
    ("sarvaSAstrArTatattvajYAH", "sarva- SAstra- arTa- tattva- jYAs"),
]


@needs_data
@pytest.mark.parametrize("text,expected", COMPOUNDS)
def test_compounds(seg, text, expected):
    assert in_top(seg, text, expected, 3)


@needs_data
def test_lexicalised_compound_whole_or_split(seg):
    # narendra and mahArAja are listed words; either reading is acceptable
    assert in_top(seg, "narendraH", "narendras") or in_top(seg, "narendraH", "nara- indras")
    assert in_top(seg, "mahArAjaH", "mahArAjas", 3) and in_top(seg, "mahArAjaH", "mahA- rAjas", 3)


@needs_data
def test_narendras_tatra(seg):
    # the case vidyut's own segmenter fails on
    out = [words(s) for s in seg.segment("narendrastatrAgacCat", 3)]
    assert out[0] in ("narendras tatra AgacCat", "narendras tatra agacCat")
    assert "narendras tatra AgacCat" in out


@needs_data
def test_ambiguous_long_vowel(seg):
    # A = a + a, a + A, A + a or A + A: both readings are offered
    out = [words(s) for s in seg.segment("rAmasyASvaH", 3)]
    assert out[0] == "rAmasya aSvas"
    out = [words(s) for s in seg.segment("narendrastatrAgacCat", 3)]
    assert {"narendras tatra AgacCat", "narendras tatra agacCat"} <= set(out)


@needs_data
def test_no_spaces(seg):
    assert best(seg, "rAmovanaMgacCati") == "rAmas vanam gacCati"
    # without spaces, sa may also be the prefix sa- ("with the king"): both are offered
    assert in_top(seg, "saBUpatirekadAkenApiSlokaMSuSrAva",
                  "sas BUpatis ekadA kena api Slokam SuSrAva")


@needs_data
def test_no_spaces_full_sentence(seg):
    assert best(seg, "rAjArAjYogfhamagacCat") == "rAjA rAjYas gfham agacCat"


@needs_data
def test_unknown_word_in_middle(seg):
    out = seg.segment("rAmo xqxqxq gacCati", 3)
    toks = out[0].tokens
    assert toks[0].pada == "rAmas"
    assert toks[-1].pada == "gacCati"
    unknown = [t for t in toks if not t.analyses]
    assert unknown and all("xqxqxq"[:2] in t.surface or t.surface in "xqxqxq" for t in unknown)
    assert "".join(t.surface for t in unknown) == "xqxqxq"


@needs_data
def test_kbest_distinct_and_ordered(seg):
    for text in ("narendrastatrAgacCat", "rAmasyASvaH", "sa BUpatir ekadA kenApi SlokaM SuSrAva"):
        out = seg.segment(text, 5)
        assert 1 <= len(out) <= 5
        keys = [tuple((t.pada, t.start, t.end, t.compound_with_next) for t in s.tokens) for s in out]
        assert len(set(keys)) == len(keys)
        scores = [s.score for s in out]
        assert scores == sorted(scores, reverse=True)


@needs_data
def test_k_limits(seg):
    assert len(seg.segment("rAmo gacCati", 1)) == 1
    assert len(seg.segment("rAmo gacCati", 2)) <= 2


@needs_data
@pytest.mark.parametrize("text", [
    "rAmasyASvaH", "so 'haM vanaM gacCAmi", "tac CrutvA", "sann atra",
    "narendrastatrAgacCat", "tava cCAyA", "AsId rAjA nalo nAma vIrasenasuto balI",
])
def test_offsets_and_surfaces(seg, text):
    for s in seg.segment(text, 3):
        prev_end = 0
        for t in s.tokens:
            assert t.surface == text[t.start:t.end]
            assert " " not in t.surface
            assert t.start >= 0 and t.end <= len(text) and t.start < t.end
            # ranges overlap by at most the fused letters
            assert t.start >= prev_end - 2
            prev_end = t.end
        covered = set()
        for t in s.tokens:
            covered.update(range(t.start, t.end))
        assert covered == {i for i, ch in enumerate(text) if ch != " "}


@needs_data
def test_overlap_on_fused_vowel(seg):
    s = seg.segment("rAmasyASvaH", 1)[0]
    a, b = s.tokens
    assert (a.surface, b.surface) == ("rAmasyA", "ASvaH")
    assert a.end == 7 and b.start == 6          # both cover the fused A


@needs_data
def test_avagraha_surface(seg):
    s = seg.segment("so 'ham", 1)[0]
    assert [(t.pada, t.surface) for t in s.tokens] == [("sas", "so"), ("aham", "'ham")]


@needs_data
def test_compound_member_form(seg):
    s = seg.segment("gajendraH", 1)[0]
    first = s.tokens[0]
    assert first.compound_with_next and first.pada == "gaja"
    assert first.analyses and first.analyses[0].pos == "stem"
    assert not s.tokens[-1].compound_with_next


@needs_data
def test_readings_ranked_in_context(seg):
    s = seg.segment("rAmo gacCati", 1)[0]
    for t in s.tokens:
        scores = [a.score for a in t.analyses]
        assert scores == sorted(scores, reverse=True)
        assert all(not a.glosses and not a.morphemes for a in t.analyses)
    assert s.tokens[0].analyses[0].lemma == "rAma"
    assert s.tokens[1].analyses[0].lemma == "gam"


@needs_data
def test_deterministic(seg):
    text = "sa BUpatir ekadA kenApi paWyamAnaM SlokadvayaM SuSrAva"
    a = [(words(s), s.score) for s in seg.segment(text, 3)]
    b = [(words(s), s.score) for s in Segmenter(morph=seg.morph).segment(text, 3)]
    assert a == b


@needs_data
@pytest.mark.parametrize("text", ["a", "H", "M", "'", "kz", "xxxx", "aaaaaa", "rAma", "Om"])
def test_never_empty(seg, text):
    out = seg.segment(text, 3)
    assert out and out[0].tokens


@needs_data
@pytest.mark.parametrize("text", ["", " ", "   ", "\t"])
def test_empty_input(seg, text):
    assert seg.segment(text) == []


@needs_data
def test_non_slp1_characters_skipped(seg):
    out = seg.segment("rAmo, gacCati!", 1)[0]
    assert [t.pada for t in out.tokens] == ["rAmas", "gacCati"]
    for t in out.tokens:
        assert t.surface == "rAmo, gacCati!"[t.start:t.end]


@needs_data
def test_space_inside_a_word(seg):
    # an e-text that broke a word: the chunk cannot be read, so it is joined
    out = seg.segment("rAmo vana m gacCati", 1)[0]
    assert [t.pada for t in out.tokens] == ["rAmas", "vanam", "gacCati"]


@needs_data
def test_speed_verse_lines(seg):
    lines = [
        "AsId rAjA nalo nAma vIrasenasuto balI",
        "upapanno guREr izwE rUpavAn aSvakovidaH",
        "vAgarTAviva sampfktO vAgarTapratipattaye",
        "jagataH pitarO vande pArvatIparameSvarO",
        "asti BAgIraTItIre pAwaliputranAmaDeyaM nagaram",
        "rAjA rAjYo gfham agacCat sa vane vasati",
    ]
    for line in lines:
        seg.segment(line)                       # warm-up
    t0 = time.perf_counter()
    for _ in range(3):
        for line in lines:
            seg.segment(line)
    avg = (time.perf_counter() - t0) / (3 * len(lines))
    assert avg < 0.030


@needs_data
def test_speed_long_compound(seg):
    text = ("mahArAjADirAjaparameSvaraparamaBawwArakasarvaSAstrArTatattvajYAnasampanna"
            "mantriparizadupAsitasiMhAsanArUQaSrIdevaguptapAdAnuDyAtapitfpAdaprasAdalabDaSrIH")
    assert len(text) >= 150
    t0 = time.perf_counter()
    out = seg.segment(text, 3)
    assert time.perf_counter() - t0 < 2.0
    assert out and all(t.compound_with_next for t in out[0].tokens[:-1])


@needs_data
@pytest.mark.parametrize("text", [
    "a" * 300,
    "kaka" * 60,
    " ".join(["rAmo gacCati vanaM ca"] * 20),
    "".join("aAiukgtnmrsvyhS"[(i * 7) % 15] for i in range(400)),
])
def test_speed_worst_case(seg, text):
    t0 = time.perf_counter()
    out = seg.segment(text, 3)
    assert time.perf_counter() - t0 < 5.0
    assert out


# --------------------------------------------------------------------------- #
# Regressions from the review of the splitter
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("left,right,printed", [
    # bhos before a voiced letter or a vowel: s -> y, dropped (8.3.17, 8.3.22)
    ("Bos", "rAjan", "Bo rAjan"),
    ("Bos", "atra", "Bo atra"),
    ("Bagos", "dehi", "Bago dehi"),
])
def test_bhos_rules(left, right, printed):
    assert printed in join_words(left, right)


@pytest.mark.parametrize("left,right,printed", [
    # n left unassimilated, as e-texts print it (a penalised reading)
    ("tAn", "SAstra", "tAn SAstra"),
    ("mahAn", "lABas", "mahAn lABas"),
    ("san", "cintayAmAsa", "san cintayAmAsa"),
])
def test_plain_n_rules(left, right, printed):
    outs = join_words(left, right)
    assert printed in outs and outs[0] != printed     # the assimilated print comes first


def test_alt_spellings():
    from sktwords.segment import _alt_spellings
    assert "taraMga" in _alt_spellings("taraNga")
    assert "DanaMjaya" in _alt_spellings("DanaYjaya")
    assert "pattram" in _alt_spellings("patram")
    assert "sattvam" in _alt_spellings("satvam")
    assert _alt_spellings("santAna") == [] and _alt_spellings("rAma") == []


def test_final_cost():
    from sktwords.segment import _final_cost
    from sktwords.types import Analysis
    assert _final_cost(Analysis(pada="gajas", pos="nominal", lemma="gaja")) == 0.0
    assert _final_cost(Analysis(pada="gatas", pos="participle", lemma="gam")) == 0.0
    assert _final_cost(Analysis(pada="aham", pos="nominal", lemma="asmad")) is None
    assert _final_cost(Analysis(pada="tvam", pos="nominal", lemma="yuzmad")) is None
    assert _final_cost(Analysis(pada="gacCati", pos="verb", lemma="gam")) is None
    assert _final_cost(Analysis(pada="eva", pos="indeclinable", lemma="eva")) is None
    assert _final_cost(Analysis(pada="pUrvam", pos="indeclinable", lemma="pUrvam")) < 0


@needs_data
@pytest.mark.parametrize("text,expected", [
    # F1: a verb, pronoun or particle does not end a compound, a particle or a finite
    # verb is not a member
    ("rAjAhaM", "rAjA aham"),
    ("vidyAdadAtivinayam", "vidyA dadAti vinayam"),
    ("nAstimAtfsamoguruH", "na asti mAtf- samas gurus"),
    ("rAjAgacCati", "rAjA gacCati"),
    # F2: members the kosha spells with anusvara
    ("BujaNgarAjaH", "BujaMga- rAjas"),
    ("puNgavaSrezWaH", "puMgava- SrezWas"),
    # F7: unassimilated n
    ("SradDAvAn laBate jYAnam", "SradDAvAn laBate jYAnam"),
    ("tAn SAstravimuKAn", "tAn SAstravimuKAn"),
    ("mahAn lABaH", "mahAn lABas"),
    ("BagavAn Sete", "BagavAn Sete"),
    # F8: bhos
    ("Bo brAhmaRa", "Bos brAhmaRa"),
    ("Bo mitra kva gacCasi", "Bos mitra kva gacCasi"),
    ("Bo Bo rAjan", "Bos Bos rAjan"),
    # F9: the kosha's pattra / sattva
    ("patraM puzpaM PalaM toyam", "pattram puzpam Palam toyam"),
    ("satvam", "sattvam"),
    # F15: sa / eza before a consonant are sas / ezas
    ("eza DarmaH", "ezas Darmas"),
    # F16: candrabindu, jihvamuliya, upadhmaniya
    ("mahAM~l lABaH", "mahAn lABas"),
    ("aZkaroti", "as karoti"),
    ("aVpati", "as pati"),
])
def test_review_regressions(seg, text, expected):
    assert best(seg, text) == expected


@needs_data
@pytest.mark.parametrize("text,wrong", [
    # F1 / F6: wrong compounds the review found; none may be the first reading
    ("yadAtmAnaM na jAnAti", "yat- AtmAnam"),
    ("rAjAhaM", "rAja- aham"),
    ("kARena cakzuzA kiM vA cakzuHpIqEva kevalam", "- eva"),
    ("grIvABaNgABirAmaM muhur anupatati", "anu- patati"),
    ("yakzakanyAhaM tArAvalI nAma", "kanyA- aham"),
    ("vidyAdadAtivinayam", "dadAti-"),
    ("nAstimAtfsamoguruH", "nAsti-"),
])
def test_wrong_compounds_gone(seg, text, wrong):
    assert wrong not in best(seg, text)


@needs_data
def test_member_filter(seg):
    for form in ("dadAti", "eva", "ca", "iti", "te", "nAsti", "syAt", "mA"):
        assert not seg._member_ok(form), form
    for form in ("rAja", "tat", "mat", "a", "su", "sa", "mahA", "prAdur", "samPulla"):
        assert seg._member_ok(form), form


@needs_data
def test_kosha_anusvara_member_in_long_compound(seg):
    out = best(seg, "madakalakalahaMsakUjitamuKaritasarovarataraNgaBaNgaSItalo mAruto vavO")
    assert "taraMga- BaNga- SItalas" in out
    assert best(seg, "SApenAstaMgamitamahimA").endswith("astaMgamita- mahimA")


@needs_data
def test_tva_suffix_not_pronoun(seg):
    # amaratvam: one word or the DCS split amara- tva, never the pronoun tvam
    for text in ("amaratvam", "Satrutvam", "praButvam"):
        s = seg.segment(text, 1)[0]
        assert all(a.lemma != "yuzmad" for t in s.tokens[1:] for a in t.analyses[:1]), words(s)
    assert best(seg, "samatvaM yoga ucyate") == "samatvam yogas ucyate"


@needs_data
@pytest.mark.parametrize("text,index,lemma,pos", [
    # F3: prohibitive mA, vocative after an interjection
    ("mA kuru", 0, "mA", "indeclinable"),
    ("mA SucaH", 0, "mA", "indeclinable"),
    ("mA SucaH", 1, "Suc", "verb"),
    ("klEbyaM mA sma gamaH pArTa", 1, "mA", "indeclinable"),
    ("he rAjan kim karomi", 1, "rAjan", "nominal"),
])
def test_reading_rules(seg, text, index, lemma, pos):
    a = seg.segment(text, 1)[0].tokens[index].analyses[0]
    assert (a.lemma, a.pos) == (lemma, pos)


@needs_data
def test_kbest_is_exact(seg):
    # F10: the first k of a longer list are the k-best list
    for text in ("tatastenoktaM rAmeRa", "Bo jYAtam etad BavadBiH", "mahAn lABaH",
                 "sa BUpatir ekadA kenApi SlokaM SuSrAva"):
        short = [(words(s), round(s.score, 6)) for s in seg.segment(text, 3)]
        long = [(words(s), round(s.score, 6)) for s in seg.segment(text, 20)]
        assert short == long[:len(short)] and len(short) == min(3, len(long))
        assert len({w for w, _ in long}) == len(long)


@needs_data
def test_independent_of_history(seg):
    # F11: a line reads the same in a fresh Segmenter and after other lines
    lines = ["so 'pi markawaH kvacidagAt",
             "tasmAtpramARaM na vayo na vaMSaH kaScitkvacicCrEzWyamupEti loke"]
    others = ["kvacit", "kvacid gacCati", "kaScit puruzaH", "sa kvacit kaScid AgacCat",
              "tad etat kvacid apy asti"]
    fresh = Segmenter(morph=seg.morph)
    first = [[(words(s), s.score) for s in fresh.segment(t, 3)] for t in lines]
    for t in others:
        fresh.segment(t, 3)
    again = [[(words(s), s.score) for s in fresh.segment(t, 3)] for t in lines]
    other = Segmenter(morph=seg.morph)
    for t in others:
        other.segment(t, 3)
    third = [[(words(s), s.score) for s in other.segment(t, 3)] for t in lines]
    assert first == again == third


@needs_data
def test_spaced_avagraha_surface(seg):
    # F14: no space inside a surface, avagraha read as a
    s = seg.segment("so ' pi", 1)[0]
    assert [(t.pada, t.surface) for t in s.tokens] == [("sas", "so"), ("api", "pi")]
    s = seg.segment("'pi", 1)[0]
    assert [(t.pada, t.surface) for t in s.tokens] == [("api", "'pi")]


def _eval_tool():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent / "tools" / "eval_segmenter.py"
    spec = importlib.util.spec_from_file_location("eval_segmenter", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_eval_tool_unknown_token_has_no_lemma():
    # F17: an unknown stretch must not be credited with a lemma
    from sktwords.types import Analysis, Token
    tool = _eval_tool()
    seg = Segmentation(tokens=[
        Token(surface="ca", pada="ca", start=0, end=2,
              analyses=[Analysis(pada="ca", pos="indeclinable", lemma="ca")]),
        Token(surface="xyz", pada="xyz", start=3, end=6, analyses=[]),
    ], score=0.0)
    assert tool.prediction(seg) == [("ca", ("ca",), False), ("xyz", (), False)]


def test_eval_tool_flag_errors():
    # F5: compound flags of words whose forms match are compared
    from sktwords.evalkit import GoldWord
    tool = _eval_tool()
    gold = [GoldWord(form="tadA", lemma="tadA"), GoldWord(form="AtmAnam", lemma="Atman")]
    assert tool.flag_errors([("tadA", (), False), ("AtmAnam", (), False)], gold) == (2, 0)
    gold = [GoldWord(form="tat", lemma="tad"), GoldWord(form="AtmAnam", lemma="Atman")]
    assert tool.flag_errors([("tat", (), True), ("AtmAnam", (), False)], gold) == (2, 1)


# --------------------------------------------------------------------------- #
# Second round: reading statistics, derived words, chunks, nasals, split_compound
# --------------------------------------------------------------------------- #

def first_reading(seg, text: str, index: int):
    a = seg.segment(text, 1)[0].tokens[index].analyses[0]
    return a.lemma, a.case


@needs_data
@pytest.mark.parametrize("text,index,lemma,case", [
    # te: the enclitic of yuzmad after a verb of saying at the end of a clause,
    # tad nom. pl. at the start of one
    ("etad bravImi te", 2, "yuzmad", "dat"),
    ("te gacCanti", 0, "tad", "nom"),
    ("te 'pi gacCanti", 0, "tad", "nom"),
    ("BadraM te", 1, "yuzmad", None),
    # mA: the particle before an imperative, asmad acc. as mAm
    ("mA kuru", 0, "mA", None),
    ("mAM paSya", 0, "asmad", "acc"),
    ("tvA paSyAmi", 0, "yuzmad", "acc"),
    ("rAjan SfRu", 0, "rAjan", "voc"),
    ("SfRu rAjan", 1, "rAjan", "voc"),
    ("naraH gacCati", 0, "nara", "nom"),
    ("AcArya kiM karomi", 0, "AcArya", "voc"),
    ("AcAryasya vacanam", 0, "AcArya", "gen"),
    ("boDiM prApya", 0, "boDi", "acc"),
    ("tasmAt sarvezu kAlezu", 0, "tasmAt", None),
    ("tasmAd vfkzAt patati", 0, "tad", "abl"),
    # DCS files Aha under ah
    ("Aha rAjA", 0, "ah", None),
])
def test_reading_statistics(seg, text, index, lemma, case):
    got = first_reading(seg, text, index)
    assert got[0] == lemma, got
    if case is not None:
        assert got[1] == case, got


@needs_data
def test_reading_statistics_back_off(seg):
    # a form below the reading table's threshold is ranked as before (lemma, prior, tags)
    s = seg.segment("vIrasenasutaH", 1)[0]
    assert all(t.analyses for t in s.tokens)


def no_junk(out: str) -> bool:
    """No piece of one or two letters other than a real short word, no tvA."""
    pieces = [p.rstrip("-") for p in out.split()]
    return all(len(p) > 2 or p in ("ca", "na", "a", "an", "sa", "su", "hi", "vA", "tu")
               for p in pieces) and "tvA" not in pieces


@needs_data
@pytest.mark.parametrize("text,whole", [
    # a derivative the kosha lacks inside a longer chunk is an edge, read whole or in the
    # DCS manner (base- suffix), never as junk pieces (X- tvA at)
    ("SarIrasyAnityatvAd duHKam", ("anityatvAt", "anitya- tvAt")),
    ("cittasyASudDitvAn mokzo na", ("aSudDitvAt", "aSudDi- tvAt")),
    ("mokzasyAprAptitvAd duHKam", ("aprAptitvAt", "aprApti- tvAt")),
    ("jagato miTyAtvAd brahma satyam", ("miTyAtvAt", "miTyA- tvAt")),
    ("cittanirmalatAyAM satyAm", ("nirmalatAyAm", "nirmala- tAyAm")),
    ("sarvaDarmaSUnyatAyAM sTitaH", ("SUnyatAyAm", "SUnya- tAyAm")),
    ("anaBijYo 'ham aparicitatvAt", ("aparicitatvAt", "aparicita- tvAt")),
])
def test_derived_word_in_chunk(seg, text, whole):
    out = best(seg, text)
    assert any(w in out for w in whole), out
    assert no_junk(out), out


@needs_data
def test_derivative_of_compound_is_cut(seg):
    # citta-nirmala-tA: the compound and the abstract of its last member, not one word
    assert "cittanirmalatAyAm" not in best(seg, "cittanirmalatAyAM satyAm")


@needs_data
def test_derivative_tail(seg):
    for form in ("anityatvAt", "SUnyatAyAm", "tejomayena", "guRavantam"):
        assert seg._derivative_tail(form), form
    for form in ("gacCati", "rAmasya", "tvAt"):
        assert not seg._derivative_tail(form), form


@needs_data
@pytest.mark.parametrize("text,expected", [
    # a printed chunk that is one common word is not two words fused (oM is not A + Um)
    ("oM", "om"),
    ("oM namaH SivAya", "om namas SivAya"),
    ("rAma oM namaH", "rAmas om namas"),
])
def test_chunk_that_is_a_word(seg, text, expected):
    assert best(seg, text) == expected


@needs_data
@pytest.mark.parametrize("text,expected", [
    # a preverb + participle printed as one word is that word (saYjanayan), inside a
    # chunk too, not a short word + the bare form (san janayan, upa gacCan)
    ("saYjanayan", "saYjanayan"),
    ("harzaM saYjanayan", "harzam saYjanayan"),
    ("saYjanayaMstatra", "saYjanayan tatra"),
    ("upagacCaMstatra", "upagacCan tatra"),
    ("pravartayan", "pravartayan"),
])
def test_preverb_participle_one_word(seg, text, expected):
    assert best(seg, text) == expected


@needs_data
@pytest.mark.parametrize("text,expected", [
    # before a space a final m is printed as anusvara: a printed class nasal is that
    # nasal (tAn), or a stop nasalised before a nasal (tan na = tat na)
    ("tAn niboDa", "tAn niboDa"),
    ("tan na", "tat na"),
    ("tAn dfzwvA", "tAn dfzwvA"),
    ("tAY jagAma", "tAn jagAma"),
    ("rAmaM namAmi", "rAmam namAmi"),
])
def test_printed_class_nasal(seg, text, expected):
    assert best(seg, text) == expected


# split_compound: lexicalised compounds (pada or bare stem) with their division ...
COMPOUNDS = [
    ("avalokiteSvara", "avalokita- ISvara"), ("mahArAja", "mahA- rAja"),
    ("narendra", "nara- indra"), ("samyaksamboDi", "samyak- samboDi"),
    ("cakzuHSrotra", "cakzus- Srotra"), ("prajYApAramitA", "prajYA- pAramitA"),
    ("rAjaputras", "rAja- putras"), ("sUryodayaH", "sUrya- udayas"),
    ("candrodaya", "candra- udaya"), ("mahAtmA", "mahA- AtmA"),
    ("rAjarziH", "rAja- fzis"), ("brahmarzi", "brahma- fzi"), ("devarzi", "deva- fzi"),
    ("nIlotpalam", "nIla- utpalam"), ("pItAmbaraH", "pIta- ambaras"),
    ("kurukzetre", "kuru- kzetre"), ("mahAbAhuH", "mahA- bAhus"),
    ("mahAraTaH", "mahA- raTas"), ("padmanABa", "padma- nABa"),
    ("jagannATa", "jagat- nATa"), ("vidyADaraH", "vidyA- Daras"),
    ("himAlayaH", "hima- Alayas"), ("devAlayam", "deva- Alayam"),
    ("sUryavaMSa", "sUrya- vaMSa"), ("raGuvaMSa", "raGu- vaMSa"),
    ("kumArasamBava", "kumAra- samBava"), ("meGadUta", "meGa- dUta"),
    ("SivAlaya", "Siva- Alaya"), ("mahAdevaH", "mahA- devas"),
    ("maheSvara", "mahA- ISvara"), ("lokapAlAH", "loka- pAlAs"),
    ("dikpAla", "dik- pAla"), ("narapatiH", "nara- patis"),
    ("gajendraH", "gaja- indras"), ("surendra", "sura- indra"),
    ("munIndra", "muni- indra"), ("rAjendra", "rAja- indra"), ("deveSa", "deva- ISa"),
    ("sarveSvaraH", "sarva- ISvaras"), ("jIvAtman", "jIva- Atman"),
    ("paramAtmA", "parama- AtmA"), ("paramArTaH", "parama- arTas"),
    ("puruzottama", "puruza- uttama"), ("cakravartI", "cakra- vartI"),
    ("SatruGna", "Satru- Gna"), ("rAjagfham", "rAja- gfham"),
    ("nagaradvAre", "nagara- dvAre"), ("vanavAsa", "vana- vAsa"),
    ("guruputra", "guru- putra"), ("Sizyavarga", "Sizya- varga"),
    ("sUtraDAraH", "sUtra- DAras"), ("karmaPalam", "karma- Palam"),
    ("jYAnayoga", "jYAna- yoga"), ("karmayogaH", "karma- yogas"),
    ("Baktiyoga", "Bakti- yoga"), ("mokzaDarma", "mokza- Darma"),
    ("rAjaDarmAH", "rAja- DarmAs"), ("lokanATa", "loka- nATa"),
    ("prARanATa", "prARa- nATa"), ("sarvaDarmaSUnyatA", "sarva- Darma- SUnyatA"),
]
# ... and simple words, derivatives and prefixed words, which have none
NON_COMPOUNDS = """rAmasya gacCati kartavya puruzas devena Bavati agnis rAjYas putrasya cintayati
    vacanam saMsAra praDAna upadeSa vijaya Ananda prakASa vicAra SarIram BUmi nagaram kanyA
    bAlaka vidyA Darmas kAmena sundara manuzya mArgeRa sevaka kAraRa ekatvam pARqitya gamana
    kriyA jIvanam darSanam utsAha aDyayana avasTA saMskAra BArata dASaraTi Sakti Bakti kalyARa
    vfkza AkASa aSva pustaka hasta mitra SatruRA gacCantam kftvA BavitavyaM uttama maDyama
    samudra parvata nadI sAgara viSvAsa""".split()


@needs_data
def test_split_compound_lists_are_large_enough():
    assert len(COMPOUNDS) >= 60 and len(NON_COMPOUNDS) >= 60


@needs_data
@pytest.mark.parametrize("word,expected", COMPOUNDS)
def test_split_compound(seg, word, expected):
    out = seg.split_compound(word)
    assert len(out) == 1
    assert " ".join(t.pada + ("-" if t.compound_with_next else "") for t in out[0]) == expected


@needs_data
@pytest.mark.parametrize("word", NON_COMPOUNDS)
def test_split_compound_not_a_compound(seg, word):
    assert seg.split_compound(word, k=3) == []


@needs_data
@pytest.mark.parametrize("word", ["BUpatiH", "BUpAla"])
def test_split_compound_short_member_refused(seg, word):
    # BU- is a two-letter member not in the short list: no division, not BUpa- Ala
    assert seg.split_compound(word) == []


@needs_data
def test_split_compound_tokens(seg):
    out = seg.split_compound("avalokiteSvaraH", k=3)
    toks = out[0]
    assert [t.compound_with_next for t in toks] == [True, False]
    assert (toks[0].start, toks[0].end, toks[1].start, toks[1].end) == (0, 9, 8, 15)
    assert toks[0].analyses and all(a.pos == "stem" for a in toks[0].analyses)
    assert toks[1].analyses[0].lemma == "ISvara" and toks[1].analyses[0].case == "nom"
    # a bare stem ends in a stem
    last = seg.split_compound("prajYApAramitA")[0][-1]
    assert last.pada == "pAramitA" and last.analyses
    # k limits, never an empty division, nothing for junk input
    assert len(seg.split_compound("rAjaputras", k=3)) <= 3
    for bad in ("", "a", "rAma", "xyz123", "rAjaputras ca"):
        assert seg.split_compound(bad) == []


@needs_data
def test_negation_member_form(seg):
    # a- before a consonant, an- before a vowel: a- Ananda is no division
    assert seg.split_compound("Ananda") == []
    assert seg.split_compound("AkASa") == []
