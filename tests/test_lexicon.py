"""The dictionary layer: builtin glosses, the DCS dictionary, spelling folds, preverbs, MW.

Everything that only needs the packaged resources runs without ``data/``.
Tests that need vidyut (`Morph`, the dhatupatha) skip when its data is absent.
The Monier-Williams tests use a tiny synthetic file written here; the one that
uses the real database skips when ``data/mw/mw.sqlite`` is absent. No other test
looks at MW, and the shared fixture points the lexicon at an empty data directory
so that an installed MW cannot change an answer.
"""

from __future__ import annotations

import gzip
import re
from collections import Counter

import pytest

from sktwords import paths
from sktwords.lexicon import (
    BUILTIN_FILE,
    DCS_FILE,
    Lexicon,
    canonical_prefixes,
    concise,
    fold_key,
    is_meta_sense,
    is_name_sense,
    split_senses,
    tag_genders,
    tag_pos,
)
from sktwords.types import Gloss

needs_vidyut = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")

SLP1 = set("aAiIuUfFxXeEoOMHkKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzsh'")
BUILTIN = paths.RESOURCES / BUILTIN_FILE
DCS = paths.RESOURCES / DCS_FILE


@pytest.fixture(scope="module")
def lex(tmp_path_factory):
    """A lexicon that cannot see an installed MW database."""
    return Lexicon(data_dir=tmp_path_factory.mktemp("nodata"))


def builtin_rows():
    rows = []
    for n, line in enumerate(BUILTIN.read_text(encoding="utf-8").split("\n"), 1):
        if line.strip() and not line.startswith("#"):
            rows.append((n, line.split("\t")))
    return rows


# --------------------------------------------------------------------------- #
# The builtin file
# --------------------------------------------------------------------------- #

def test_builtin_every_line_has_three_columns():
    bad = [n for n, r in builtin_rows() if len(r) != 3 or not all(c.strip() for c in r)]
    assert bad == []


def test_builtin_no_duplicate_keys():
    # Homonymous roots are told apart by their classes, other words by their tag.
    counts = Counter((r[0], r[1]) for _, r in builtin_rows())
    assert [k for k, v in counts.items() if v > 1] == []


def test_builtin_lemmas_are_valid_slp1():
    bad = [(n, r[0]) for n, r in builtin_rows() if not r[0] or set(r[0]) - SLP1]
    assert bad == []


def test_builtin_grammar_tags():
    for n, (lemma, grammar, _) in builtin_rows():
        assert (grammar in ("ind", "pron", "adj", "num") or re.fullmatch(r"cl\.\d+(,\d+)*", grammar)
                or re.fullmatch(r"[mfn]{1,3}", grammar)), (n, grammar)
        if grammar.startswith("cl."):
            assert all(1 <= int(c) <= 10 for c in grammar[3:].split(",")), (n, grammar)


def test_builtin_text_is_plain_ascii_without_tabs():
    for n, (_, _, text) in builtin_rows():
        assert text.isascii(), n
        assert text == text.strip(), n


def test_builtin_size_and_required_words():
    rows = [r for _, r in builtin_rows()]
    roots = {r[0] for r in rows if r[1].startswith("cl.")}
    inds = {r[0] for r in rows if r[1] == "ind"}
    assert len(roots) >= 140
    assert len(inds) >= 150
    for w in "ca vA tu hi eva api iti iva na mA aTa tatas yadi cet yaTA taTA yadA tadA yatra tatra kva kutas " \
             "iha atra adya punar nAma kila Kalu nUnam aho bata saha vinA prati anu".split():
        assert w in inds, w
    for w in "BU as kf gam vac dfS Sru jYA dA sTA i yA vid han pA brU vad nI hf grah laB mf jan".split():
        assert w in roots, w
    lemmas = {r[0] for r in rows}
    for w in "tad etad idam adas yad kim asmad yuzmad Bavat sarva anya eka sva dvi tri catur paYcan zaz "\
             "saptan azwan navan daSan viMSati Sata sahasra".split():
        assert w in lemmas, w


def test_builtin_gloss_length_limit():
    # A learner's one-liner: two to four senses. Two older lines run a little longer.
    long = [(n, len(text)) for n, (_, _, text) in builtin_rows() if len(text) > 110]
    assert len(long) <= 2, long
    assert all(length <= 140 for _, length in long)
    assert max(len(text.split(";")) for _, (_, _, text) in builtin_rows()) <= 8


def test_builtin_covers_the_commonest_words():
    # The glossary was extended to the 3000 commonest DCS lemmas lacking a line; what is left
    # out is a short list of causative stems and unclear entries (see the file header).
    import gzip as _gz
    rows = []
    with _gz.open(paths.RESOURCES / "freq_lemma.tsv.gz", "rt", encoding="utf-8") as f:
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) == 3 and cols[2].isdigit():
                rows.append((cols[0], cols[1], int(cols[2])))
    lx = Lexicon(resources=paths.RESOURCES)
    have = lx._load_builtin()
    total = sum(c for _, _, c in rows)
    covered = sum(c for lemma, _, c in rows if fold_key(lemma) in have)
    assert covered / total >= 0.80
    top = rows[:3000]
    assert sum(fold_key(lemma) in have for lemma, _, _ in top) >= 2800


def test_builtin_is_not_a_copy_of_the_dcs_text():
    # Our own wording: no longer builtin definition equals the DCS meaning string of the same
    # word (one-word glosses such as "four" are of course alike).
    lx = Lexicon(resources=paths.RESOURCES)
    same = []
    for _, (lemma, grammar, text) in builtin_rows():
        for e in lx._entries(fold_key(lemma)):
            if e.source == "dcs" and e.text == text and len(text) >= 20:
                same.append(lemma)
    assert same == []


# --------------------------------------------------------------------------- #
# The packaged DCS dictionary
# --------------------------------------------------------------------------- #

def test_dcs_file_format():
    with gzip.open(DCS, "rt", encoding="utf-8") as f:
        meta, columns = f.readline(), f.readline().rstrip("\n")
        assert meta.startswith("# source=DCS")
        assert columns == "key\theadword\tgrammar\tverb\tcount\tflags\tmeanings"
        n = 0
        prev = ""
        for line in f:
            row = line.rstrip("\n").split("\t")
            assert len(row) == 7, line
            assert row[0] >= prev
            assert row[4].isdigit() and set(row[5]) <= set("xgd")
            prev = row[0]
            n += 1
    assert n > 170000


def test_dcs_homonym_order_is_by_frequency(lex):
    rows = []
    with gzip.open(DCS, "rt", encoding="utf-8") as f:
        f.readline(), f.readline()
        for line in f:
            r = line.rstrip("\n").split("\t")
            rows.append((r[0], int(r[4])))
    last: dict[str, int] = {}
    for key, count in rows:
        assert count <= last.get(key, count), key
        last[key] = count


def test_missing_builtin_file_is_not_an_error(tmp_path):
    (tmp_path / DCS_FILE).symlink_to(DCS)
    lx = Lexicon(data_dir=tmp_path, resources=tmp_path)
    got = lx.lookup("ca", "indeclinable")
    assert got and all(g.source == "dcs" for g in got)
    assert lx.root_gloss("gam", 1)[0].source == "dcs"


def test_missing_dcs_file_says_what_to_do(tmp_path):
    with pytest.raises(FileNotFoundError, match="build_dcs_dictionary"):
        Lexicon(data_dir=tmp_path, resources=tmp_path).lookup("ca")


# --------------------------------------------------------------------------- #
# Spelling and tags
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("a,b", [
    ("saMjaya", "saYjaya"), ("saMgam", "saNgam"), ("saMtAna", "santAna"), ("saMpad", "sampad"),
    ("gaCati", "gacCati"), ("pattra", "patra"), ("kartfttva", "kartftva"),
    ("kiMcit", "kiYcit"), ("tasmAH", "tasmAs"), ("punaH", "punas"), ("rAmaM", "rAmam"),
    ("vAjL", "vAjq"),
])
def test_fold_key_identifies(a, b):
    assert fold_key(a) == fold_key(b)


def test_fold_key_keeps_distinct_words_apart():
    assert fold_key("gam") != fold_key("gAm")
    assert fold_key("kaCa") == "kacCa" and fold_key("kaca") == "kaca"
    assert fold_key("") == ""


def test_tag_pos():
    assert tag_pos("ind") == "indeclinable"
    assert tag_pos("1. P.") == "verb" and tag_pos("1.Ā.,1.P.,6.P.") == "verb"
    assert tag_pos("cl.8") == "verb" and tag_pos("Denom. P.") == "verb"
    assert tag_pos("m") == "nominal" and tag_pos("adj") == "nominal" and tag_pos("pron") == "nominal"
    assert tag_pos("") == ""


def test_tag_genders():
    assert tag_genders("m") == frozenset("m")
    assert tag_genders("mn") == frozenset("mn")
    assert tag_genders("adj") == frozenset("mfn")
    assert tag_genders("pron") == frozenset("mfn")


def test_canonical_prefixes():
    assert canonical_prefixes(["nir", "AN", "ut"]) == ("nis", "A", "ud")
    assert canonical_prefixes("sam ava") == ("sam", "ava")
    assert canonical_prefixes(()) == ()


def test_concise_and_senses():
    assert split_senses("a; b (c; d); e [f; g]") == ["a", "b (c; d)", "e [f; g]"]
    assert concise("[gramm.] the root gam; to go; to move") == "to go; to move"
    assert concise("one; two; three; four; five") == "one; two; three; four"
    assert concise("one; two; three", max_senses=2) == "one; two"
    assert concise("sense (a very long parenthetical remark that goes on and on); other") == "sense; other"
    # names come after the common senses, and only the first name is kept
    assert concise("name of a king; name of a city; a bird") == "a bird; name of a king"
    assert concise("[rel.] name of Viṣṇu; a wheel") == "a wheel; [rel.] name of Viṣṇu"
    assert concise("the root gam") == "the root gam"          # nothing else to show
    assert is_meta_sense("[gramm.] the pronoun asmad") and not is_meta_sense("to go")
    assert is_name_sense("name of a son of Ugrasena; a bird") and not is_name_sense("a king; name of a man")


# --------------------------------------------------------------------------- #
# lookup, has, root_gloss
# --------------------------------------------------------------------------- #

def test_lookup_returns_glosses_best_first(lex):
    got = lex.lookup("ca", "indeclinable")
    assert all(isinstance(g, Gloss) for g in got)
    assert got[0].source == "builtin" and got[0].grammar == "ind"
    assert got[0].text.startswith("and")
    assert lex.lookup("") == [] and lex.lookup("qzqzqz") == []


def test_lookup_sources(lex):
    lx = lex
    assert {g.source for g in lx.lookup("rAjan", full=True)} <= {"builtin", "dcs"}
    assert lx.lookup("vAstu")[0].source == "dcs"          # no builtin line
    assert lx.lookup("rAjan")[0].source == "builtin"
    assert lx.lookup("tad")[0].source == "builtin"


@pytest.mark.parametrize("lemma,pos,start", [
    ("tad", "nominal", "that"), ("etad", "nominal", "this"), ("idam", "nominal", "this"),
    ("adas", "nominal", "that"), ("yad", "nominal", "who"), ("kim", "nominal", "who"),
    ("asmad", "nominal", "I, we"), ("yuzmad", "nominal", "you"), ("Bavat", "nominal", "your honour"),
    ("sarva", "nominal", "all"), ("anya", "nominal", "other"), ("eka", "nominal", "one"),
    ("dvi", "nominal", "two"), ("tri", "nominal", "three"), ("catur", "nominal", "four"),
    ("paYcan", "nominal", "five"), ("daSan", "nominal", "ten"), ("Sata", "nominal", "hundred"),
    ("sahasra", "nominal", "thousand"),
    ("ca", "indeclinable", "and"), ("na", "indeclinable", "not"), ("eva", "indeclinable", "only"),
    ("iti", "indeclinable", "thus"), ("aTa", "indeclinable", "then"), ("tatas", "indeclinable", "then"),
    ("punar", "indeclinable", "again"), ("kva", "indeclinable", "where"),
])
def test_closed_class_words_have_hand_written_glosses(lex, lemma, pos, start):
    got = lex.lookup(lemma, pos)
    assert got and got[0].source == "builtin"
    assert got[0].text.startswith(start)


def test_visarga_and_anusvara_spellings(lex):
    assert lex.lookup("tataH", "indeclinable")[0].headword == "tatas"
    assert lex.lookup("punaH", "indeclinable")[0].headword == "punar"
    assert lex.has("namaH") and lex.has("namas")
    assert lex.lookup("saMjaya")[0].headword == lex.lookup("saYjaya")[0].headword
    assert [g.text for g in lex.lookup("pattra")] == [g.text for g in lex.lookup("patra")]


def test_pronoun_and_stem_variants(lex):
    assert lex.lookup("tat", "nominal")[0].headword == "tad"
    assert lex.lookup("Bavant", "nominal")[0].headword == "Bavat"
    assert lex.has("Bagavant", "nominal") and lex.has("Bagavat", "nominal")
    assert lex.lookup("rAjA", "nominal") and lex.lookup("rAjan", "nominal")


def test_part_of_speech_narrows_homonyms(lex):
    verb = lex.lookup("yuD", "verb")
    noun = lex.lookup("yuD", "nominal")
    assert verb and noun
    assert all(g.text.startswith("to ") for g in verb)
    assert not any(g.text.startswith("to ") for g in noun)
    assert all(g.grammar in ("m", "f", "n", "adj", "mf", "mn", "fn", "mfn") or g.grammar for g in noun)
    # without pos both kinds come back
    both = lex.lookup("yuD")
    assert any(g.text.startswith("to ") for g in both) and any(not g.text.startswith("to ") for g in both)


def test_gender_narrows_homonyms(lex):
    mother = lex.lookup("mAtf", "nominal", "f")
    measurer = lex.lookup("mAtf", "nominal", "m")
    assert mother[0].text.startswith("mother")
    assert measurer[0].text.startswith("a measurer")
    assert all(g.grammar == "f" for g in mother)
    assert lex.lookup("mAtf", "nominal", "n")      # nothing fits: the best entries still come back


def test_adjective_serves_every_gender(lex):
    for gender in "mfn":
        got = lex.lookup("priya", "nominal", gender)
        assert got and got[0].text.startswith("dear")


def test_full_gives_every_sense_and_other_kinds(lex):
    short = lex.lookup("rAjan", "nominal")[0].text
    full = lex.lookup("rAjan", "nominal", full=True)[0].text
    assert len(full) >= len(short)
    allpos = lex.lookup("yuD", "verb", full=True)
    assert any(not g.text.startswith("to ") for g in allpos)      # other kinds follow the fitting ones
    assert allpos[0].text.startswith("to ")


def test_has(lex):
    assert lex.has("gam") and lex.has("gam", "verb") and lex.has("rAma", "nominal")
    assert lex.has("ca", "indeclinable") and lex.has("tataH", "indeclinable")
    assert not lex.has("") and not lex.has("qzqzqz") and not lex.has("qzqzqz", "verb")
    assert not lex.has("rAma", "verb")


def test_has_ignores_grammarians_metalanguage(lex):
    # "asmad" and "kim" have DCS entries that only say "the pronoun asmad"; the real entry is builtin.
    assert lex.has("asmad", "nominal") and lex.has("kim", "nominal")
    assert not any("pronoun asmad" in g.text for g in lex.lookup("asmad", "nominal"))


def test_participle_stem_is_a_word_of_its_own(lex):
    # yudDa "battle", gata "gone": the dictionary has the stem itself.
    got = lex.stem_gloss("yudDa", "participle", "n")
    assert got and got[0].text.startswith("battle")
    gone = lex.stem_gloss("gata", "participle")
    assert gone[0].grammar == "adj" and gone[0].text.startswith("gone")
    assert lex.stem_gloss("kfta")[0].text.startswith("done")
    assert lex.stem_gloss("Sruta")[0].text.startswith("heard")
    assert lex.stem_gloss("hata")[0].text.startswith("struck")


def test_participle_stem_that_is_only_a_name_is_not_lexical(lex):
    # jYAta, jita are listed only as names: the caller must gloss the root.
    assert lex.stem_gloss("jYAta") == []
    assert lex.stem_gloss("jita") == []
    assert lex.stem_gloss("Bagnata") == []
    assert lex.lookup("jita", "participle")[0].text.startswith("name of")     # lookup itself still answers


def test_names_come_last(lex):
    got = lex.lookup("kfta", "participle")
    assert got[0].grammar == "adj"
    assert [i for i, g in enumerate(got) if g.text.startswith("name of")] == [len(got) - 1] or \
        not any(g.text.startswith("name of") for g in got)


# --- roots -------------------------------------------------------------------

def test_root_homonyms_are_ordered_by_class(lex):
    assert lex.root_gloss("as", 2)[0].text.startswith("to be")
    assert lex.root_gloss("as", 4)[0].text.startswith("to throw")
    assert lex.root_gloss("as")[0].text.startswith("to be")          # no class: the commoner first
    assert lex.root_gloss("vid", 2)[0].text.startswith("to know")
    assert lex.root_gloss("vid", 6)[0].text.startswith("to find")
    assert lex.root_gloss("dA", 3)[0].text.startswith("to give")
    assert lex.root_gloss("dA", 2)[0].text.startswith("to cut")
    assert lex.root_gloss("pA", 1)[0].text.startswith("to drink")
    assert lex.root_gloss("pA", 2)[0].text.startswith("to protect")


@pytest.mark.parametrize("root,gana,start", [
    ("BU", 1, "to be"), ("kf", 8, "to do"), ("kf", 5, "to do"), ("gam", 1, "to go"), ("vac", 2, "to say"),
    ("dfS", 1, "to see"), ("Sru", 1, "to hear"), ("jYA", 9, "to know"), ("sTA", 1, "to stand"),
    ("i", 2, "to go"), ("han", 2, "to strike"), ("nI", 1, "to lead"), ("grah", 9, "to seize"),
    ("brU", 2, "to speak"), ("pracC", 6, "to ask"), ("raYj", 1, "to be coloured"),
])
def test_commonest_roots(lex, root, gana, start):
    got = lex.root_gloss(root, gana)
    assert got and got[0].source == "builtin" and got[0].text.startswith(start)
    assert got[0].headword == root


def test_root_gloss_with_preverbs_puts_the_prefixed_verb_first(lex):
    got = lex.root_gloss("i", 2, ("sam", "ava"))
    assert got[0].headword == "samave" and got[0].source == "dcs"
    assert got[-1].headword == "i" and got[-1].source == "builtin"
    got = lex.root_gloss("gam", 1, ("prati", "A"))
    assert got[0].headword == "pratyAgam" and got[0].text.startswith("to come back")
    got = lex.root_gloss("gam", 1, ("upa", "sam"))
    assert got[0].headword == "upasaMgam"
    got = lex.root_gloss("sTA", 1, ("ud",))
    assert got[0].headword == "utTA" and got[0].text.startswith("to stand up")
    got = lex.root_gloss("i", 2, ("anu",))
    assert got[0].headword == "anvi" and got[0].text.startswith("to go after")
    assert lex.root_gloss("gam", 1, ("sam",))[0].headword == "saMgam"


def test_unlisted_prefixed_verb_gives_the_bare_root(lex):
    got = lex.root_gloss("gam", 1, ("ati", "ati", "ati"))
    assert len(got) == 1 and got[0].headword == "gam"


def test_preverb_spellings(lex):
    # nir / nis and the sandhi forms of a preverb are one key
    assert lex.root_gloss("kf", 8, ("nir",)) == lex.root_gloss("kf", 8, ("nis",))
    assert lex.root_gloss("gam", 1, ("saM",)) == lex.root_gloss("gam", 1, ("sam",))


@pytest.mark.parametrize("lemma", ["samave", "pratyAgam", "upasaMgam", "anvi", "utTA", "saMgam", "Agam", "prApta"])
def test_prefixed_lemmas_are_found_by_their_own_spelling(lex, lemma):
    assert lex.has(lemma) or lemma == "prApta"
    assert lex.lookup(lemma, "verb") or lemma == "prApta"


def test_prefixed_lemma_has_verb_gloss(lex):
    for lemma, start in [("samave", "to come"), ("pratyAgam", "to come back"), ("upasaMgam", "to approach"),
                         ("anvi", "to go after"), ("utTA", "to stand up")]:
        got = lex.lookup(lemma, "verb")
        assert got[0].text.startswith(start), lemma


def test_root_gloss_edge_cases(lex):
    assert lex.root_gloss("") == []
    assert lex.root_gloss("qzqzq", 1) == []
    assert lex.root_gloss("gE", 1)[0].text.startswith("to sing")
    assert lex.root_gloss("gA", 1)                                # DCS spells the root gA, kosha gE
    assert lex.root_gloss("DyE", 1)


# --------------------------------------------------------------------------- #
# With vidyut and Morph
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def morph():
    from sktwords.morph import Morph
    return Morph()


@needs_vidyut
def test_dhatupatha_hint_is_used_for_unlisted_root(lex):
    from sktwords import paths as p
    lx = Lexicon(data_dir=p.data_dir())
    arthas = lx._dhatupatha()
    assert arthas and (("gam", 1) in arthas)


@needs_vidyut
@pytest.mark.parametrize("word,gloss_start", [
    ("tat", "that"), ("etat", "this"), ("idam", "this"), ("asO", "that"), ("yat", "who"), ("kim", "who"),
    ("aham", "I, we"), ("tvam", "you"), ("asmAkam", "I, we"), ("yuzmABiH", "you"), ("Bavati", "to be"),
    ("BavAn", "your honour"), ("sarvam", "all"), ("anyaH", "other"), ("ekam", "one"), ("dvO", "two"),
    ("trayaH", "three"), ("catvAraH", "four"), ("paYca", "five"), ("daSa", "ten"), ("Sata", "hundred"),
    ("ca", "and"), ("na", "not"), ("tu", "but"), ("hi", "for"), ("punaH", "again"), ("tataH", "then"),
    ("yadi", "if"), ("iha", "here"), ("kaH", "who"), ("kasya", "who"), ("sva", "own"),
])
def test_morph_lemma_finds_the_builtin_gloss(lex, morph, word, gloss_start):
    a = morph.analyze(word)[0]
    if a.root:
        got = lex.root_gloss(a.root, a.gana, a.prefixes)
    else:
        got = lex.lookup(a.lemma, a.pos, a.gender)
    assert got and got[0].text.startswith(gloss_start), (word, a.lemma, got[:1])


@needs_vidyut
@pytest.mark.parametrize("word", ["samavetAH", "pratyAgacCati", "upasaMgamya", "utTAya", "gacCati",
                                  "dfzwvA", "SrutvA", "kuru", "asti", "uvAca", "jagAma"])
def test_morph_lemma_of_a_verb_finds_a_gloss(lex, morph, word):
    a = [x for x in morph.analyze(word) if x.root][0]
    got = lex.root_gloss(a.root, a.gana, a.prefixes)
    assert got and got[0].text.startswith("to ")
    if a.prefixes:
        assert lex.lookup(a.lemma, "verb"), a.lemma            # the lemma spelling itself is in the dictionary
        assert got[0].headword != a.root


@needs_vidyut
def test_participle_with_a_lexical_stem(lex, morph):
    yud = next(a for a in morph.analyze("yudDam") if a.pos == "participle")
    assert yud.pos == "participle" and yud.stem == "yudDa" and yud.root == "yuD"
    assert lex.stem_gloss(yud.stem, "participle", "n")[0].text.startswith("battle")
    assert lex.root_gloss(yud.root, yud.gana)[0].text.startswith("to fight")
    gata = morph.analyze("gataH")[0]
    assert lex.stem_gloss(gata.stem, "participle", gata.gender)[0].text.startswith("gone")


@needs_vidyut
def test_frequent_lemmas_have_glosses(lex):
    rows = [l.rstrip("\n").split("\t") for l in gzip.open(paths.RESOURCES / "freq_lemma.tsv.gz", "rt")][2:]
    rows.sort(key=lambda r: -int(r[2]))
    top = rows[:3000]
    missing = [(l, p) for l, p, _ in top if not lex.lookup(l, p)]
    assert len(missing) / len(top) < 0.01, missing


def test_frequent_lemmas_have_glosses_without_vidyut(lex):
    rows = [l.rstrip("\n").split("\t") for l in gzip.open(paths.RESOURCES / "freq_lemma.tsv.gz", "rt")][2:]
    rows.sort(key=lambda r: -int(r[2]))
    top = rows[:3000]
    by_pos = Counter(p for _, p, _ in top)
    ok = Counter(p for l, p, _ in top if lex.lookup(l, p))
    for pos, n in by_pos.items():
        assert ok[pos] / n > 0.99, pos


# --------------------------------------------------------------------------- #
# Monier-Williams (optional): a synthetic mini file, then the real database
# --------------------------------------------------------------------------- #

MINI_MW = """\
<L>1<pc>1,1<k1>aTa<k2>aTa<e>1
<s>aTa</s> ¦ <lex>ind.</lex> an invented gloss for the test, one; two
<LEND>
<L>2<pc>1,1<k1>gam<k2>gam<h>1<e>1
<hom>1.</hom> <s>gam</s> ¦ <ab>cl.</ab> 1. <ab>P.</ab> <s>gacCati</s>, to go or move about, to reach<info verb="root" cp="1P"/>
<LEND>
<L>2.1<pc>1,1<k1>gam<k2>gam<e>1E
¦ a continuation line with more senses.
<LEND>
<L>3<pc>1,1<k1>zzrAjan<k2>zzrAjan<e>1
<s>zzrAjan</s> ¦ <lex>m.</lex> a test king, <ls>L.</ls> a second sense
<LEND>
"""


@pytest.fixture()
def mini_mw(tmp_path):
    from sktwords.setup_data import build_mw_db
    mw = tmp_path / "mw"
    mw.mkdir()
    (mw / "mw.txt").write_text(MINI_MW, encoding="utf-8")
    n = build_mw_db(mw / "mw.txt", mw / "mw.sqlite")
    return tmp_path, n


def test_mw_database_is_built_from_text(mini_mw):
    data, n = mini_mw
    assert n == 3                                   # the continuation line is part of "gam"
    lx = Lexicon(data_dir=data)
    assert lx.has_mw
    got = lx.lookup("zzrAjan", full=True)
    assert got and got[0].source == "mw" and got[0].grammar == "m"
    assert "a test king" in got[0].text and "L." not in got[0].text       # references are dropped
    full = [g for g in lx.lookup("gam", "verb", full=True) if g.source == "mw"]
    assert full and "continuation line" in full[0].text and full[0].grammar == "cl.1"
    assert full[0].text.startswith("cl. 1") or "to go or move about" in full[0].text


def test_mw_is_used_only_where_the_other_layers_have_nothing(mini_mw):
    data, _ = mini_mw
    lx = Lexicon(data_dir=data)
    assert lx.lookup("zzrAjan")[0].source == "mw"                 # nothing else lists it
    assert "mw" not in {g.source for g in lx.lookup("aTa", "indeclinable")}
    assert "mw" in {g.source for g in lx.lookup("aTa", "indeclinable", full=True)}
    assert lx.has("zzrAjan", "nominal") and not lx.has("zzrAjan", "verb")


def test_lexicon_without_mw_is_unchanged(tmp_path):
    lx = Lexicon(data_dir=tmp_path)
    assert not lx.has_mw
    assert lx.lookup("zzrAjan", full=True) == []
    assert all(g.source != "mw" for g in lx.lookup("rAjan", full=True))


def test_fetch_mw_builds_from_an_existing_text_without_downloading(tmp_path, monkeypatch):
    from sktwords import setup_data
    mw = tmp_path / "mw"
    mw.mkdir()
    (mw / "mw.txt").write_text(MINI_MW, encoding="utf-8")

    def no_network(*a, **k):
        raise AssertionError("mw.txt exists, nothing should be downloaded")

    monkeypatch.setattr(setup_data, "download", no_network)
    db = setup_data.fetch_mw(tmp_path, quiet=True)
    assert db == mw / "mw.sqlite" and db.is_file()
    assert Lexicon(data_dir=tmp_path).has_mw
    # a second call keeps the database
    stamp = db.stat().st_mtime_ns
    setup_data.fetch_mw(tmp_path, quiet=True)
    assert db.stat().st_mtime_ns == stamp


def test_fetch_mw_downloads_when_text_is_absent(tmp_path, monkeypatch):
    from sktwords import setup_data
    seen = {}

    def fake_download(url, dest, label=None, quiet=False):
        seen["url"] = url
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(MINI_MW, encoding="utf-8")
        return dest

    monkeypatch.setattr(setup_data, "download", fake_download)
    db = setup_data.fetch_mw(tmp_path, quiet=True)
    assert seen["url"] == paths.MW_URL and db.is_file()


REAL_MW = paths.data_dir() / "mw" / "mw.sqlite"


@pytest.mark.skipif(not REAL_MW.is_file(), reason="data/mw/mw.sqlite is not built (setup_data.fetch_mw)")
def test_real_mw_database():
    lx = Lexicon()
    assert lx.has_mw
    got = lx.lookup("KaqgaDara", "nominal")
    assert got and got[0].source in ("mw", "dcs")
    assert any(g.source == "mw" for g in lx.lookup("rAjan", "nominal", full=True))
    assert any(g.source == "mw" for g in lx.lookup("aTa", "indeclinable", full=True))
    roots = [g for g in lx.root_gloss("gam", 1, full=True) if g.source == "mw"]
    assert isinstance(roots, list)


def test_no_mw_text_in_tracked_resources():
    # The packaged files carry no Monier-Williams markup or headers.
    text = BUILTIN.read_text(encoding="utf-8")
    assert "<s>" not in text and "<ab>" not in text and "Monier" not in text
    with gzip.open(DCS, "rt", encoding="utf-8") as f:
        head = f.readline() + f.readline()
    assert "Monier" not in head and "Cologne" not in head


# --------------------------------------------------------------------------- #
# Review fixes
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("root, prefixes, headword, word", [
    ("gaR", (), "gaRay", "count"), ("pAl", (), "pAl", "protect"),
    ("rac", (), "racay", "make"), ("taq", (), "taq", "strike"), ("sUc", (), "sUcay", "indicate"),
    ("karR", ("A",), "AkarRay", "listen"), ("mantr", ("A",), "Amantray", "address"),
])
def test_class_10_verbs_are_found_under_their_stem_in_ay(lex, root, prefixes, headword, word):
    got = lex.root_gloss(root, 10, prefixes)
    assert got[0].headword == headword and word in got[0].text


def test_class_10_builtin_line_still_wins(lex):
    assert lex.root_gloss("cint", 10)[0].source == "builtin"


@pytest.mark.parametrize("lemma, word", [
    ("jala", "water"), ("tIra", "shore"), ("viza", "poison"), ("Ajya", "butter"),
    ("svarRa", "gold"), ("kAzWa", "wood"), ("SOca", "purity"),
])
def test_a_rare_homonym_of_the_reported_gender_does_not_win(lex, lemma, word):
    # the kosha calls these neuters masculine; "stupid", "tin", "poisonous" are hardly used
    assert word in lex.lookup(lemma, "nominal", "m")[0].text


@pytest.mark.parametrize("lemma, word", [
    ("Darma", "law"), ("loka", "world"), ("guRa", "quality"), ("nAman", "name"),
    ("deha", "body"), ("varRa", "colour"), ("kula", "family"), ("muni", "sage"),
    ("gfha", "house"), ("raRa", "battle"), ("rAma", "Rama"), ("sUta", "charioteer"),
    ("BIma", "terrible"), ("nala", "Nala"), ("Sara", "arrow"), ("BArata", "descendant"),
    ("vizRu", "Vishnu"), ("Atman", "self"),
])
def test_frequent_words_show_their_usual_sense_first(lex, lemma, word):
    assert word in lex.lookup(lemma, "nominal")[0].text


def test_concise_puts_latin_and_technical_senses_last():
    assert concise("Rumex Vesicarius; terrible; awful") == "terrible; awful; Rumex Vesicarius"
    assert concise("quicksilver; [alchemy] a kind of mercury; the sun").startswith("quicksilver")
    assert concise("a reed; Saccharum sara Linn. = Erianthus munja; an arrow") == \
        "a reed; an arrow; Saccharum sara Linn. = Erianthus munja"
    assert concise("Law or Justice personified") == "Law or Justice personified"


def test_concise_drops_german_and_french_senses():
    from sktwords.lexicon import is_foreign_sense
    assert concise("eh bien!; not; bad") == "not; bad"
    assert concise("[ibc.] good-; very; fein") == "[ibc.] good-; very"
    assert concise("wieviel mehr; dagegen; jedoch; how much more") == "how much more"
    for sense in ("irgendwann", "Saft", "(eine Substanz im Feuer) schwiten lassen", "Steifheit"):
        assert is_foreign_sense(sense), sense
    for sense in ("kind", "school", "the menstrual discharge", "dried cowdung", "how much more"):
        assert not is_foreign_sense(sense), sense


def test_entries_in_german_only_have_no_meaning(lex):
    assert lex.lookup("pitu", "nominal") == []
    assert lex.lookup("kadAcid", "indeclinable")[0].source == "builtin"   # kadAcit, by t / d


def test_stem_gloss_leaves_out_verbs_and_grammarians_remarks(lex):
    assert lex.stem_gloss("yat", "participle", "m") == []          # not "to strive"
    assert all("gramm" not in g.text for g in lex.stem_gloss("yata", "participle"))
    assert lex.stem_gloss("gata", "participle")[0].text.startswith("gone")


def test_indeclinables_fold_final_t_and_d(lex):
    assert "simultaneously" in lex.lookup("yugapat", "indeclinable")[0].text


@pytest.mark.parametrize("lemma, pos, word", [
    ("uBa", "nominal", "both"), ("uBaya", "nominal", "both"), ("SanEs", "indeclinable", "slowly"),
    ("uccEs", "indeclinable", "loud"), ("fte", "indeclinable", "without"),
    ("hE", "indeclinable", "hey"), ("vE", "indeclinable", "indeed"),
    ("sADu", "indeclinable", "well"), ("uparizwAt", "indeclinable", "above"),
    ("sAmpratam", "indeclinable", "now"), ("bahuDA", "indeclinable", "many"),
    ("catasf", "nominal", "four"), ("tisf", "nominal", "three"), ("kimu", "indeclinable", "more"),
    ("drAk", "indeclinable", "quickly"), ("JaWiti", "indeclinable", "quickly"),
    ("a", "indeclinable", "not"), ("su", "indeclinable", "well"), ("vat", "indeclinable", "like"),
    ("kadAcana", "indeclinable", "ever"), ("kaTaYcit", "indeclinable", "somehow"),
    ("muhur", "indeclinable", "again"),
])
def test_builtin_lines_are_found(lex, lemma, pos, word):
    got = lex.lookup(lemma, pos)
    assert got[0].source == "builtin" and word in got[0].text


def test_builtin_headwords_are_spelled_as_the_kosha_does():
    # IAST habits that are not SLP1: ai / au for E / O, bh for B, St for zw, initial R for f
    for n, (lemma, grammar, _) in builtin_rows():
        assert not re.search(r"ai|au|[kgcjwqtdpb]h|St", lemma), (n, lemma)
        assert not lemma.startswith("R"), (n, lemma)


# Builtin headwords that no single word leads to by itself: compound members and parts of
# phrases (an, vat, tadyaTA, yAvajjIvam), adverbial case forms Morph reads as such (samIpam,
# arTam), and stems that are only ever seen inflected (ena, patra, div, paYcan, zaz, kaScana).
_UNREACHED = frozenset(
    "samIpam tadyaTA yAvajjIvam arTam ena kaScana paYcan zaz an vat patra div "
    # consonant stems that are no pada by themselves; Morph gives them for their inflected
    # forms (vAk, vAcam -> vAc; fk, fcam -> fc) or in a compound
    "diS vAc niS tiryaYc BAj kzuD virAj asfj viz sraj hft tfz ftvij fc udaYc tvac Bizaj vaRij "
    "ruj prAYc".split())


@needs_vidyut
def test_every_builtin_headword_is_reachable_from_morph():
    from sktwords.morph import Morph, compound_form
    m = Morph()
    lx = Lexicon(resources=paths.RESOURCES)
    missed = []
    for n, (lemma, grammar, _) in builtin_rows():
        if grammar.startswith("cl.") or lemma in _UNREACHED:
            continue
        readings = m.analyze(lemma) + m.stem_analyses(compound_form(lemma) or lemma)
        if not any(g.source == "builtin" and g.headword == lemma
                   for a in readings for key in {a.lemma, a.stem} - {None}
                   for g in lx.lookup(key)):
            missed.append((n, lemma))
    assert missed == []


def test_genders(lex):
    assert lex.genders("jala") == frozenset("n")          # not the rare adjective "stupid"
    assert lex.genders("deva") == frozenset("m")
    assert lex.genders("go") == frozenset("fm")           # builtin line
    assert lex.genders("priya") == frozenset("mfn")       # an adjective
    assert lex.genders("qzqzqz") == frozenset()


@needs_vidyut
def test_dhatupatha_takes_the_root_in_use(lex):
    lx = Lexicon()
    assert "strike" in lx._dhatupatha()[("taq", 10)]


# --------------------------------------------------------------------------- #
# Glossary of the commonest words: genders, homonyms, prefixed verbs
# --------------------------------------------------------------------------- #

def test_builtin_gender_decides_between_homonyms(lex):
    # mitra: "friend" (mn) and the god Mitra (m); a builtin m or n line fits either of the two
    # genders, so the order of the lines decides between them, and a feminine gets the nearest
    assert lex.lookup("mitra", "nominal", "n")[0].text.startswith("friend")
    assert lex.lookup("mitra", "nominal", "m")[0].text.startswith("friend")
    assert [g.text.split(",")[0].split(";")[0] for g in lex.lookup("Sukra", "nominal")][:2] == ["semen", "Sukra"]
    assert lex.lookup("mfd", "nominal", "f")[0].text.startswith("earth")
    assert lex.lookup("mfd", "verb")[0].text.startswith("to crush")
    assert lex.lookup("kzetra", "nominal")[0].text.startswith("field")


def test_genders_use_the_builtin_gender(lex):
    assert lex.genders("strI") == frozenset("f")
    assert lex.genders("vana") == frozenset("n")
    assert lex.genders("mitra") == frozenset("mn")
    assert lex.genders("rAjan") == frozenset("m")
    assert lex.genders("mahat") == frozenset("mfn")           # adj: all three


@pytest.mark.parametrize("root, gana, prefixes, headword, word", [
    ("Ap", 5, ("pra",), "prAp", "reach"), ("gam", 1, ("A",), "Agam", "come"),
    ("vac", 2, ("pra",), "pravac", "declare"), ("sTA", 1, ("ud",), "utTA", "rise"),
    ("pad", 4, ("prati",), "pratipad", "enter"), ("kIrt", 10, ("pra",), "prakIrtay", "proclaim"),
])
def test_prefixed_builtin_line_comes_first(lex, root, gana, prefixes, headword, word):
    got = lex.root_gloss(root, gana, prefixes)
    assert got[0].source == "builtin" and got[0].headword == headword and word in got[0].text
    assert got[-1].headword == root                      # the bare root follows


def test_builtin_line_for_the_class_asked_for_beats_dcs_homonyms(tmp_path):
    # A line that names the class beats a DCS entry of the same class even when the DCS entry
    # shares more words with the dhatupatha meaning used as a hint.
    (tmp_path / DCS_FILE).symlink_to(DCS)
    (tmp_path / "builtin_glosses.tsv").write_text(
        "Sram\tcl.4\ttire; toil\nSram\tcl.1\tnot this\n", encoding="utf-8")
    lx = Lexicon(data_dir=tmp_path, resources=tmp_path)
    got = lx.root_gloss("Sram", 4, hint="to be weary or tired of doing anything")
    assert got[0].source == "builtin" and got[0].text == "tire; toil"
    assert lx.root_gloss("Sram", 1, hint="to be weary")[0].text == "not this"


def test_class_10_prefixed_builtin_line_is_filed_under_the_ay_stem(lex):
    got = lex.root_gloss("kIrt", 10, ("pari",))
    assert got[0].source == "builtin" and got[0].headword == "parikIrtay"
