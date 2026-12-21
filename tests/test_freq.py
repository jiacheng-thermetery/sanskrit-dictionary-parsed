"""Frequency tables: key folding, smoothing arithmetic, and the packaged files."""

import gzip
import math
import time

import pytest

from sktwords import types
from sktwords.freq import (
    ALPHA,
    BOS,
    EOS,
    TAGS,
    Freq,
    canon_form,
    canon_lemma,
    coarse_tag,
    fold_spelling,
    get_freq,
    homorganic,
)
from sktwords.paths import RESOURCES

TABLES = ("freq_lemma", "freq_form", "freq_stem", "freq_tag")
PACKAGED = [RESOURCES / f"{name}.tsv.gz" for name in TABLES]

needs_tables = pytest.mark.skipif(
    not all(p.exists() for p in PACKAGED), reason="frequency tables not built"
)


# --------------------------------------------------------------------------- #
# Keys
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("word, want", [
    ("saMjaya", "saYjaya"), ("ahaMkAra", "ahaNkAra"), ("kiMnara", "kinnara"),
    ("saMmoha", "sammoha"), ("saMtAna", "santAna"), ("paMqita", "paRqita"),
    ("saMskAra", "saMskAra"), ("saMyoga", "saMyoga"), ("siMha", "siMha"),
    ("vanaM", "vanaM"), ("rAma", "rAma"),
])
def test_homorganic(word, want):
    assert homorganic(word) == want


@pytest.mark.parametrize("word, want", [
    ("gaCati", "gacCati"), ("gacCati", "gacCati"), ("CAyA", "CAyA"),
    ("pattra", "patra"), ("sattva", "satva"), ("uttama", "uttama"),
    ("saMgacCate", "saNgacCate"),
])
def test_fold_spelling(word, want):
    assert fold_spelling(word) == want


@pytest.mark.parametrize("form, want", [
    ("vanaM", "vanam"), ("tad", "tat"), ("aBavad", "aBavat"), ("vAg", "vAk"),
    ("rAmas", "rAmas"), ("punar", "punar"), ("", ""),
])
def test_canon_form(form, want):
    assert canon_form(form) == want


@pytest.mark.parametrize("lemma, want", [
    ("saMgam", "saNgam"), ("pattra", "patra"), ("Agam", "Agam"), ("tad", "tad"),
    ("mad", "mad"), ("asmad", "asmad"), ("saMDiM", "sanDim"), ("", ""),
])
def test_canon_lemma(lemma, want):
    assert canon_lemma(lemma) == want


def test_coarse_tag_covers_every_pos():
    assert coarse_tag("verb") == "V"
    assert coarse_tag("absolutive") == "ABS"
    assert coarse_tag("infinitive") == "INF"
    assert coarse_tag("stem") == "CPD"
    assert coarse_tag("indeclinable") == "IND"
    assert coarse_tag("nominal", "acc", "pl") == "acc.pl"
    assert coarse_tag("participle", "nom", "sg") == "nom.sg"
    assert coarse_tag("nominal", "loc") == "loc.sg"
    assert coarse_tag("nominal") == "IND"
    for pos in types.POS:
        for case in (None,) + types.CASE:
            for number in (None,) + types.NUMBER:
                assert coarse_tag(pos, case, number) in TAGS
    assert len(TAGS) == len(set(TAGS)) == 5 + 24 + 2


# --------------------------------------------------------------------------- #
# Smoothing, on a hand-made table
# --------------------------------------------------------------------------- #

def write_table(path, total, types_, header, rows):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(f"# total={total} types={types_}\n{header}\n")
        for row in rows:
            f.write("\t".join(str(x) for x in row) + "\n")


@pytest.fixture
def tiny(tmp_path):
    write_table(tmp_path / "freq_lemma.tsv.gz", 100, 4, "lemma\tpos\tcount", [
        ("gam", "verb", 50), ("deva", "nominal", 30), ("kim", "nominal", 15),
        ("gam", "nominal", 5),
    ])
    # Two words seen once are counted in the header but left out of the rows.
    write_table(tmp_path / "freq_form.tsv.gz", 20, 5, "form\tcount", [
        ("devas", 10), ("punar", 6), ("tat", 2),
    ])
    write_table(tmp_path / "freq_stem.tsv.gz", 10, 2, "stem\tcount", [("mahA", 7), ("deva", 3)])
    write_table(tmp_path / "freq_tag.tsv.gz", 14, 4, "tag\tnext\tcount", [
        ("nom.sg", "", 6), ("V", "", 4), (BOS, "", 4), (EOS, "", 4),
        (BOS, "nom.sg", 4), ("nom.sg", "V", 4), ("nom.sg", "nom.sg", 2), ("V", EOS, 4),
    ])
    return Freq(tmp_path)


def test_additive_smoothing(tiny):
    denominator = 20 + ALPHA * (5 + 1)
    assert tiny.form_logp("devas") == pytest.approx(math.log((10 + ALPHA) / denominator))
    assert tiny.form_logp("nope") == pytest.approx(math.log(ALPHA / denominator))
    assert tiny.unseen_logp("form") == tiny.form_logp("nope")
    assert tiny.form_logp("devas") > tiny.form_logp("punar") > tiny.form_logp("tat") > tiny.form_logp("nope")
    assert tiny.form_count("devas") == 10 and tiny.form_count("nope") == 0


def test_form_queries_are_folded(tiny):
    assert tiny.form_logp("tad") == tiny.form_logp("tat")
    assert tiny.form_logp("devaH") == tiny.form_logp("devas")     # visarga for s
    assert tiny.form_logp("punaH") == tiny.form_logp("punar")     # visarga for r
    assert tiny.form_count("punaH") == 6


def test_lemma_with_and_without_pos(tiny):
    by_pos = 100 + ALPHA * (4 + 1)
    any_pos = 100 + ALPHA * (3 + 1)
    assert tiny.lemma_logp("gam") == pytest.approx(math.log((55 + ALPHA) / any_pos))
    assert tiny.lemma_logp("gam", "verb") == pytest.approx(math.log((50 + ALPHA) / by_pos))
    # Participles, absolutives and infinitives are filed under the verb.
    assert tiny.lemma_logp("gam", "participle") == tiny.lemma_logp("gam", "verb")
    assert tiny.lemma_logp("gam", "stem") == tiny.lemma_logp("gam", "nominal")
    assert tiny.lemma_logp("kiM") == tiny.lemma_logp("kim")
    assert tiny.lemma_logp("deva", "verb") == pytest.approx(math.log(ALPHA / by_pos))
    assert tiny.unseen_logp("lemma") == pytest.approx(math.log(ALPHA / any_pos))
    assert tiny.lemma_count("gam") == 55 and tiny.lemma_count("gam", "nominal") == 5


def test_stem_table(tiny):
    assert tiny.stem_logp("mahA") == pytest.approx(math.log((7 + ALPHA) / (10 + ALPHA * 3)))
    assert tiny.stem_logp("mahat") == tiny.unseen_logp("stem")
    assert tiny.stem_count("deva") == 3


def test_tag_model(tiny):
    size = len(TAGS)
    # Unigrams are over words and line ends; the start-of-line mark is no outcome.
    assert tiny.tag_logp("nom.sg") == pytest.approx(math.log((6 + ALPHA) / (14 + ALPHA * size)))
    assert tiny.tag_logp("V", "nom.sg") == pytest.approx(math.log((4 + ALPHA) / (6 + ALPHA * size)))
    assert tiny.tag_logp("acc.pl", "nom.sg") == pytest.approx(math.log(ALPHA / (6 + ALPHA * size)))
    assert tiny.tag_logp("nom.sg", BOS) > tiny.tag_logp("V", BOS)
    for prev in ("nom.sg", "V", BOS, "loc.du"):
        assert sum(math.exp(tiny.tag_logp(t, prev)) for t in TAGS) == pytest.approx(1.0)
    assert sum(math.exp(tiny.tag_logp(t)) for t in TAGS) == pytest.approx(1.0)


def test_tables_load_on_first_use(tmp_path, tiny):
    lazy = Freq(tmp_path / "missing")
    with pytest.raises(FileNotFoundError, match="build_dcs_resources"):
        lazy.form_logp("devas")
    assert tiny._form is None and tiny._lemma is None and tiny._tag is None
    tiny.form_logp("devas")
    assert tiny._form is not None and tiny._lemma is None
    assert tiny.load() is tiny and tiny._lemma is not None and tiny._stem is not None


# --------------------------------------------------------------------------- #
# The packaged tables
# --------------------------------------------------------------------------- #

def read_table(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        lines = f.read().splitlines()
    meta = dict(kv.split("=") for kv in lines[0].lstrip("# ").split())
    return int(meta["total"]), int(meta["types"]), lines[1], [x.split("\t") for x in lines[2:]]


@needs_tables
def test_packaged_tables_are_small():
    assert sum(p.stat().st_size for p in PACKAGED) < 8_000_000


@needs_tables
@pytest.mark.parametrize("name, header, minimum", [
    ("freq_lemma", "lemma\tpos\tcount", 1),
    ("freq_form", "form\tcount", 2),
    ("freq_stem", "stem\tcount", 1),
])
def test_packaged_table_format(name, header, minimum):
    total, n_types, head, rows = read_table(RESOURCES / f"{name}.tsv.gz")
    assert head == header
    counts = [int(r[-1]) for r in rows]
    assert counts == sorted(counts, reverse=True)
    assert min(counts) >= minimum
    assert len({tuple(r[:-1]) for r in rows}) == len(rows) <= n_types
    assert sum(counts) <= total
    if minimum == 1:
        assert sum(counts) == total and len(rows) == n_types
    slp1 = set("aAiIuUfFxXeEoOMHkKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzsh")
    assert all(set(r[0]) <= slp1 for r in rows[:5000])
    if name == "freq_lemma":
        assert {r[1] for r in rows} == {"verb", "nominal", "indeclinable"}
    else:
        # Keys are stored the way queries are folded.
        assert all(canon_form(r[0]) == r[0] for r in rows[:5000])


@needs_tables
def test_packaged_tag_table():
    _, _, head, rows = read_table(RESOURCES / "freq_tag.tsv.gz")
    assert head == "tag\tnext\tcount"
    assert {r[0] for r in rows} | {r[1] for r in rows if r[1]} <= set(TAGS)
    unigram = {r[0]: int(r[2]) for r in rows if not r[1]}
    assert unigram[BOS] == unigram[EOS] > 100_000
    assert {"V", "ABS", "INF", "IND", "CPD", "nom.sg", "acc.pl", "loc.du", "voc.sg"} <= set(unigram)


@needs_tables
def test_loading_is_fast():
    best = math.inf
    for _ in range(3):
        start = time.perf_counter()
        Freq().load()
        best = min(best, time.perf_counter() - start)
    assert best < 0.5


@needs_tables
def test_packaged_numbers_make_sense():
    f = get_freq()
    assert get_freq() is f
    unseen = f.unseen_logp("form")
    assert -25 < unseen < -10
    for word in ("ca", "na", "tu", "iti", "Bavati", "tasya", "rAjA", "uvAca", "me", "tava"):
        assert f.form_count(word) > 100, word
        assert unseen < f.form_logp(word) < 0
    assert f.form_logp("ca") > f.form_logp("Bavati") > f.form_logp("aTarvARas")
    assert f.form_logp("zzz") == unseen

    assert f.lemma_logp("BU") > f.lemma_logp("pac") > f.unseen_logp("lemma")
    assert f.lemma_logp("BU", "verb") > f.lemma_logp("BU", "nominal")
    assert f.lemma_logp("deva", "nominal") > f.lemma_logp("deva", "verb")
    # The pronoun is filed under the kosha's stem; mad is the verbal root
    # (and a couple of tokens DCS tags as a noun).
    assert f.lemma_count("asmad", "nominal") > 10_000 > f.lemma_count("mad", "verb") > 100
    assert f.lemma_count("mad", "nominal") < 10
    assert f.lemma_count("Agam") > 1000                      # preverb fused with the root

    assert f.stem_logp("mahA") > f.stem_logp("mahat")        # the compound form of mahat
    assert f.stem_count("rAja") > f.stem_count("rAjan")
    assert f.stem_logp("zzz") == f.unseen_logp("stem")

    # Verbs end lines, nominatives start them, compound members precede words.
    assert f.tag_logp(EOS, "V") > f.tag_logp(EOS, "CPD")
    assert f.tag_logp("nom.sg", BOS) > f.tag_logp("V", BOS) or f.tag_logp("IND", BOS) > f.tag_logp("V", BOS)
    assert f.tag_logp("nom.sg", "CPD") > f.tag_logp("V", "CPD")
    for prev in (BOS, "CPD", "V", "gen.pl"):
        assert sum(math.exp(f.tag_logp(t, prev)) for t in TAGS) == pytest.approx(1.0)


@needs_tables
def test_probabilities_sum_to_at_most_one():
    f = Freq()
    table = f._forms()
    seen = sum(math.exp(table.logp(k)) for k in table.counts)
    assert seen < 1.0
    # What is left belongs to the unlisted words: those seen once and the unseen.
    unlisted = table.types - len(table.counts) + 1
    assert seen + unlisted * math.exp(f.unseen_logp("form")) < 1.0
