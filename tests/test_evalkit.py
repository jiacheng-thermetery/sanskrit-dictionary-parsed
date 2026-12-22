"""Scoring against the DCS evaluation sets: normalization, sandhi, metrics, files."""

import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from sktwords.evalkit import (
    EvalLine,
    GoldWord,
    aggregate,
    evaluate,
    iter_eval,
    join_all,
    normalize_form,
    normalize_lemma,
    sandhi_join,
    score_line,
)
from sktwords.paths import data_dir, vidyut_dir

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "eval"
EVAL_FILES = [EVAL_DIR / "dcs_dev.jsonl", EVAL_DIR / "dcs_test.jsonl"]
TOOL = ROOT / "tools" / "build_dcs_resources.py"

needs_eval = pytest.mark.skipif(
    not all(p.exists() for p in EVAL_FILES), reason="evaluation files not built"
)


def load_tool():
    spec = importlib.util.spec_from_file_location("build_dcs_resources", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dcs_conllu():
    """The DCS CoNLL-U directory, or None when the corpus is not downloaded."""
    for base in (data_dir() / "dcs", data_dir() / "dcs-probe" / "repo"):
        path = base / "dcs" / "data" / "conllu"
        if (path / "files").is_dir():
            return path
    return None


# --------------------------------------------------------------------------- #
# Normalization
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("a, b", [
    ("rAmaH", "rAmas"),            # visarga = s
    ("punaH", "punar"),            # visarga = r
    ("rAmaM", "rAmam"),            # final anusvara = m
    ("saMjaya", "saYjaya"),        # homorganic nasal before a stop
    ("kiMnara", "kinnara"),        # ... and before a nasal
    ("ahaMkAra", "ahaNkAra"),
    ("tad", "tat"),                # final voiced stop
    ("'pi", "api"),                # avagraha
    ("gaCati", "gacCati"),         # C after a vowel
    ("pattram", "patram"),         # ttr = tr
    ("sattvam", "satvam"),         # ttv = tv
])
def test_normalize_form_equates_conventions(a, b):
    assert normalize_form(a) == normalize_form(b)


@pytest.mark.parametrize("a, b", [
    ("rAmas", "rAmam"),
    ("rAmas", "rAmAs"),
    ("saMskAra", "sanskAra"),      # anusvara before a sibilant is not a nasal stop
    ("tat", "tam"),
    ("nara", "nAra"),
])
def test_normalize_form_keeps_real_differences(a, b):
    assert normalize_form(a) != normalize_form(b)


def test_normalize_form_values():
    assert normalize_form("rAmas") == "rAmaH"
    assert normalize_form("aBavad") == "aBavat"
    assert normalize_form("saMsAraM") == "saMsAram"
    assert normalize_form("") == ""


@pytest.mark.parametrize("a, b", [
    ("mad", "asmad"),
    ("tvad", "yuzmad"),
    ("ka", "kim"),
    ("saMgam", "saNgam"),
    ("senA", "sena"),              # feminine stem in -A against the masculine stem
    ("tad", "tat"),
    ("pattra", "patra"),
])
def test_normalize_lemma_equates_conventions(a, b):
    assert normalize_lemma(a) == normalize_lemma(b)


def test_normalize_lemma_keeps_final_s_and_r():
    assert normalize_lemma("manas") != normalize_lemma("manar")
    assert normalize_lemma("pitf") == "pitf"


# --------------------------------------------------------------------------- #
# Sandhi
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("left, right, joined", [
    ("rAmas", "api", "rAmo'pi"),
    ("rAmas", "gacCati", "rAmogacCati"),
    ("rAmas", "iti", "rAmaiti"),
    ("rAmAs", "gacCanti", "rAmAgacCanti"),
    ("agnis", "atra", "agniratra"),
    ("punar", "api", "punarapi"),
    ("punar", "ramate", "punAramate"),
    ("rAmas", "ca", "rAmaSca"),
    ("rAmas", "tatra", "rAmastatra"),
    ("tat", "ca", "tacca"),
    ("tat", "Srutva", "tacCrutva"),
    ("tat", "hi", "tadDi"),
    ("tat", "jalam", "tajjalam"),
    ("tat", "na", "tanna"),
    ("tat", "lokam", "tallokam"),
    ("vAk", "ISa", "vAgISa"),
    ("tAn", "ca", "tAMSca"),
    ("tAn", "tu", "tAMstu"),
    ("gacCan", "iti", "gacCanniti"),
    ("aham", "ca", "ahaMca"),
    ("na", "asti", "nAsti"),
    ("ca", "iti", "ceti"),
    ("mahA", "fzi", "maharzi"),
    ("iti", "uvAca", "ityuvAca"),
    ("sADu", "uktam", "sADUktam"),
    ("te", "api", "te'pi"),
    ("vane", "iha", "vanaiha"),
    ("tO", "eva", "tAveva"),
    ("sas", "gacCati", "sagacCati"),
    ("ca", "CAyA", "cacCAyA"),
])
def test_sandhi_join_regular_outcomes(left, right, joined):
    assert joined in {a + b for a, b in sandhi_join(left, right)}


@pytest.mark.parametrize("left, right", [("rAmas", "api"), ("tat", "ca"), ("na", "asti"), ("ca", "na")])
def test_sandhi_join_ends_with_hiatus(left, right):
    out = sandhi_join(left, right)
    assert out[-1] == (left, right)
    assert len(out) == len(set(out))


@pytest.mark.parametrize("words, joined", [
    (["hita", "upadeSas"], "hitopadeSaH"),
    (["kas", "cit"], "kaScit"),
    (["kim", "cit"], "kiYcit"),
    (["kAn", "cit"], "kAMScit"),
    (["vAc", "ISa"], "vAgISa"),            # stem-final c inside a compound
    (["zaz", "muKa"], "zaRmuKa"),
    (["manas", "raTa"], "manoraTa"),
    (["namas", "kAra"], "namaskAra"),
    (["tad", "hita"], "tadDita"),
    (["diS", "gaja"], "diggaja"),
    (["mahA", "rAja", "indra"], "mahArAjendra"),
])
def test_join_all(words, joined):
    assert normalize_form(joined) in join_all(words)


def test_join_all_is_normalized_and_bounded():
    out = join_all(["rAmas"])
    assert out == {"rAmaH"}
    assert join_all([]) == set()
    assert len(join_all(["a"] * 12, limit=16)) <= 16


@pytest.mark.skipif(
    not (vidyut_dir() / "sandhi" / "rules.csv").exists(), reason="vidyut data not downloaded"
)
def test_sandhi_join_covers_vidyut_rules():
    """Every rule of vidyut's sandhi table is one of the outcomes of `sandhi_join`."""
    vowels = "aAiIuUfFxXeEoO"
    # Rows of the table that are not reproduced: the nasalized l (written ``~l``
    # there, ``l`` or ``Ml`` here) and two rows that give n the outcomes of t.
    known = {("n", "l", "~l l"), ("n", "S", "c C"), ("n", "h", "d D")}
    missing = []
    with open(vidyut_dir() / "sandhi" / "rules.csv", encoding="utf-8") as f:
        rows = [tuple(r) for r in csv.reader(f)][1:]
    assert len(rows) > 1000
    for first, second, result in rows:
        if not first or not second or (first, second, result) in known:
            continue
        pre = "k" if first[0] in vowels else "ka"
        post = "" if second[-1] in vowels else "a"
        want = pre + result.replace(" ", "") + post
        got = {(a + b).replace("'", "") for a, b in sandhi_join(pre + first, second + post)}
        if want.replace("'", "") not in got:
            missing.append((first, second, result))
    assert not missing


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

def g(form, lemma, cpd=False, alt=()):
    return GoldWord(form=form, lemma=lemma, cpd=cpd, lemma_alt=tuple(alt))


GOLD = [g("rAmas", "rAma"), g("vanam", "vana"), g("gacCati", "gam")]


def test_exact_prediction():
    s = score_line([("rAmas", "rAma"), ("vanam", "vana"), ("gacCati", "gam")], GOLD)
    assert (s.n_gold, s.n_pred, s.matched) == (3, 3, 3)
    assert s.precision == s.recall == s.f1 == 1.0
    assert s.exact and s.exact_lenient
    assert (s.lemma_total, s.lemma_ok) == (3, 3)


def test_convention_differences_cost_nothing():
    s = score_line([("rAmaH", "rAma"), ("vanaM", "vana"), ("gaCati", "gam")], GOLD)
    assert s.matched == 3 and s.exact


def test_wrong_split_lowers_precision_and_recall():
    s = score_line([("rAma", "rAma"), ("savanam", "savana"), ("gacCati", "gam")], GOLD)
    assert s.matched == 1
    assert s.precision == pytest.approx(1 / 3)
    assert s.recall == pytest.approx(1 / 3)
    assert not s.exact and not s.exact_lenient


def test_extra_and_missing_words():
    s = score_line([("rAmas", "rAma"), ("gacCati", "gam")], GOLD)
    assert (s.matched, s.n_pred, s.n_gold) == (2, 2, 3)
    assert s.precision == 1.0 and s.recall == pytest.approx(2 / 3)
    s = score_line([("rAmas", "rAma"), ("ca", "ca"), ("vanam", "vana"), ("gacCati", "gam")], GOLD)
    assert s.precision == pytest.approx(3 / 4) and s.recall == 1.0


def test_lemma_accuracy_counts_only_matched_words():
    s = score_line([("rAmas", "rAma"), ("vanam", "vAna"), ("gacCanti", "gam")], GOLD)
    assert (s.matched, s.lemma_total, s.lemma_ok) == (2, 2, 1)


def test_lemma_may_be_several_keys_and_gold_has_alternates():
    gold = [g("AgacCati", "Agam", alt=["gam"]), g("kArayati", "kAray", alt=["kAri", "kf"])]
    s = score_line([("AgacCati", "gam"), ("kArayati", ("kArayati", "kf"))], gold)
    assert (s.lemma_total, s.lemma_ok) == (2, 2)
    s = score_line([("AgacCati", "Agam"), ("kArayati", None)], gold)
    assert (s.lemma_total, s.lemma_ok) == (2, 1)


def test_words_without_a_gold_lemma_are_not_scored_for_lemma():
    s = score_line([("rAmas", "rAma"), ("ca", "ca")], [g("rAmas", ""), g("ca", "ca")])
    assert (s.matched, s.lemma_total, s.lemma_ok) == (2, 1, 1)


def test_pronoun_lemmas_are_equated():
    gold = [g("mama", "asmad"), g("kas", "kim")]
    s = score_line([("mama", "mad"), ("kas", "ka")], gold)
    assert s.lemma_ok == 2


COMPOUND = [g("jAhnavI", "jAhnavI", cpd=True), g("Pena", "Pena", cpd=True),
            g("leKA", "leKA"), g("iva", "iva")]


def test_unsplit_compound_is_forgiven_only_leniently():
    s = score_line([("jAhnavIPenaleKA", "jAhnavIPenaleKA"), ("iva", "iva")], COMPOUND)
    assert s.matched == 1 and not s.exact
    assert (s.gold_ok, s.pred_ok) == (4, 2)
    assert s.exact_lenient


def test_partly_split_compound():
    s = score_line([("jAhnavI", "jAhnavI", True), ("PenaleKA", "x"), ("iva", "iva")], COMPOUND)
    assert s.matched == 2
    assert (s.gold_ok, s.pred_ok) == (4, 3)


def test_merging_across_a_word_boundary_is_not_forgiven():
    s = score_line([("jAhnavI", "x"), ("Pena", "x"), ("leKeva", "x")], COMPOUND)
    assert (s.gold_ok, s.pred_ok) == (2, 2)
    assert not s.exact_lenient


def test_gold_word_split_by_the_prediction():
    gold = [g("kaScit", "kaScit", alt=["kim"]), g("narapatis", "narapati")]
    s = score_line([("kas", "kim"), ("cit", "cit"), ("nara", "nara", True), ("patis", "pati")], gold)
    assert s.matched == 0
    assert (s.gold_ok, s.pred_ok) == (2, 4)
    assert s.exact_lenient


def test_two_separate_words_do_not_stand_for_one_gold_word():
    gold = [g("narapatis", "narapati")]
    s = score_line([("nara", "nara", False), ("patis", "pati")], gold)
    assert (s.gold_ok, s.pred_ok) == (0, 0)


def test_gold_may_be_plain_dicts_and_inputs_may_be_empty():
    s = score_line([("ca", "ca")], [{"form": "ca", "lemma": "ca"}])
    assert s.exact
    s = score_line([], GOLD)
    assert (s.matched, s.precision, s.recall, s.f1) == (0, 0.0, 0.0, 0.0)
    s = score_line([("ca", "ca")], [])
    assert (s.n_gold, s.recall) == (0, 0.0)


def test_aggregate_is_micro_averaged():
    a = score_line([("rAmas", "rAma"), ("vanam", "vana"), ("gacCati", "gam")], GOLD)
    b = score_line([("x", "x")], [g("ca", "ca")])
    out = aggregate([a, b])
    assert out["lines"] == 2
    assert out["gold_words"] == 4 and out["pred_words"] == 4
    assert out["precision"] == out["recall"] == out["f1"] == pytest.approx(3 / 4)
    assert out["sentence_exact"] == 0.5
    assert out["lemma_accuracy"] == 1.0 and out["lemma_scored_words"] == 3
    assert aggregate([])["f1"] == 0.0


def test_aggregate_lenient_numbers():
    s = score_line([("jAhnavIPenaleKA", "x"), ("iva", "iva")], COMPOUND)
    out = aggregate([s])
    assert out["recall"] == pytest.approx(1 / 4) and out["precision"] == pytest.approx(1 / 2)
    assert out["lenient_precision"] == out["lenient_recall"] == out["lenient_f1"] == 1.0
    assert out["sentence_exact"] == 0.0 and out["lenient_sentence_exact"] == 1.0


# --------------------------------------------------------------------------- #
# Evaluation files
# --------------------------------------------------------------------------- #

def test_iter_eval_and_evaluate(tmp_path):
    rows = [
        {"id": "t-1", "text": "T, 1", "surface": "rAmo vanaM gacCati", "gold": [
            {"form": "rAmas", "lemma": "rAma", "upos": "NOUN",
             "feats": {"pos": "nominal", "case": "nom", "number": "sg", "gender": "m"}},
            {"form": "vanam", "lemma": "vana", "upos": "NOUN", "feats": {"pos": "nominal"}},
            {"form": "gacCati", "lemma": "gam", "upos": "VERB", "feats": {"pos": "verb"}},
        ]},
        {"id": "t-2", "text": "T, 1", "surface": "rAjapuruzaH", "gold": [
            {"form": "rAja", "lemma": "rAjan", "upos": "NOUN", "feats": {"pos": "stem"}, "cpd": True},
            {"form": "puruzas", "lemma": "puruza", "upos": "NOUN", "feats": {"pos": "nominal"},
             "lemma_alt": ["pUruza"]},
        ]},
    ]
    path = tmp_path / "mini.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    lines = list(iter_eval(path))
    assert [type(x) for x in lines] == [EvalLine, EvalLine]
    assert lines[0].surface == "rAmo vanaM gacCati"
    assert lines[0].gold[0].feats["case"] == "nom" and not lines[0].gold[0].cpd
    assert lines[1].gold[0].cpd and lines[1].gold[1].lemma_alt == ("pUruza",)

    oracle = {x.surface: [(w.form, w.lemma) for w in x.gold] for x in lines}
    out = evaluate(path, oracle.__getitem__)
    assert out["lines"] == 2 and out["f1"] == 1.0 and out["sentence_exact"] == 1.0
    assert out["lemma_accuracy"] == 1.0

    whole = evaluate(path, lambda surface: [(w, w) for w in surface.split()])
    assert whole["sentence_exact"] == 0.0
    assert whole["lenient_recall"] > whole["recall"]
    assert evaluate(path, oracle.__getitem__, limit=1)["lines"] == 1


@needs_eval
@pytest.mark.parametrize("path", EVAL_FILES, ids=lambda p: p.name)
def test_eval_file_is_well_formed(path):
    assert path.stat().st_size < 3_000_000
    slp1 = set("aAiIuUfFxXeEoOMHkKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzsh'")
    pos_values = {"verb", "nominal", "participle", "absolutive", "infinitive", "indeclinable", "stem"}
    ids = set()
    n = 0
    for line in iter_eval(path):
        n += 1
        assert line.id.startswith("dcs-") and line.id not in ids
        ids.add(line.id)
        assert line.text
        assert 3 <= len(line.gold) <= 40
        assert set(line.surface) <= slp1 | {" "}, line.id
        assert not line.gold[-1].cpd, line.id
        for w in line.gold:
            # Kosha conventions: no avagraha, no final anusvara or visarga.
            assert w.form and set(w.form) <= slp1 - {"'"}, (line.id, w.form)
            assert w.form[-1] not in "MH", (line.id, w.form)
            assert w.lemma and set(w.lemma) <= slp1 and w.upos, (line.id, w.form)
            assert w.feats.get("pos") in pos_values
            assert (w.feats["pos"] == "stem") == w.cpd
    assert 2500 <= n <= 3500


@needs_eval
def test_dev_and_test_do_not_overlap():
    dev, test = (list(iter_eval(p)) for p in EVAL_FILES)
    assert not {x.id for x in dev} & {x.id for x in test}
    assert not {x.text for x in dev} & {x.text for x in test}
    # Only stock phrases ("Bavanti cAtra") occur on both sides.
    assert len({x.surface for x in dev} & {x.surface for x in test}) < 10


@needs_eval
def test_gold_scores_perfectly_against_itself():
    for line in list(iter_eval(EVAL_FILES[0]))[:300]:
        s = score_line([(w.form, w.lemma, w.cpd) for w in line.gold], line.gold)
        assert s.exact and s.lemma_ok == s.n_gold, line.id


def printed_shapes(prev, word, nxt):
    """Normalized shapes a word can take between two neighbours (None at a line edge)."""
    heads = {word}
    if prev is not None:
        heads |= {b for _, b in sandhi_join(prev, word)}
    out = set(heads)
    for head in heads:
        followers = [nxt] if nxt is not None else list("aikgcjwqtdnpbmyrlvSzsh")
        for follower in followers:
            out |= {a for a, _ in sandhi_join(head, follower)}
    return {normalize_form(x) for x in out}


@needs_eval
def test_gold_forms_rejoin_into_the_surface():
    """Where a line has one printed chunk per word, each chunk is its word after sandhi."""
    checked = bad = 0
    for line in iter_eval(EVAL_FILES[0]):
        chunks = line.surface.split()
        if len(chunks) != len(line.gold):
            continue                           # some words are fused in print
        forms = [w.form for w in line.gold]
        for chunk, prev, word, nxt in zip(chunks, [None] + forms, forms, forms[1:] + [None]):
            checked += 1
            # n and R are compared alike: the print retroflexes across compounds.
            shapes = {x.replace("R", "n") for x in printed_shapes(prev, word, nxt)}
            bad += normalize_form(chunk).replace("R", "n") not in shapes
    assert checked > 1000
    assert bad / checked < 0.005


@needs_eval
@pytest.mark.skipif(not (vidyut_dir() / "kosha").exists(), reason="vidyut data not downloaded")
def test_gold_forms_are_in_kosha_conventions():
    from vidyut.kosha import Kosha

    kosha = Kosha(str(vidyut_dir() / "kosha"))
    total = found = 0
    for line in list(iter_eval(EVAL_FILES[0]))[:500]:
        for w in line.gold:
            if w.cpd:
                continue
            total += 1
            found += bool(kosha.get(w.form))
    assert found / total > 0.93


# --------------------------------------------------------------------------- #
# The builder
# --------------------------------------------------------------------------- #

def test_split_is_a_function_of_names_and_sizes():
    tool = load_tool()
    sizes = {
        "Meghadūta": {"Meghadūta-0000-Megh, 1-1.conllu": 120},
        "Mahābhārata": {f"Mahābhārata-{i:04d}-MBh, 1, {i}-{i}.conllu": 60 + i % 7 for i in range(400)},
        "Hitopadeśa": {f"Hitopadeśa-{i:04d}-Hitop, {i}-{i}.conllu": 300 for i in range(5)},
    }
    first = tool.assign_split(sizes)
    shuffled = {k: dict(reversed(list(v.items()))) for k, v in reversed(list(sizes.items()))}
    assert first == tool.assign_split(shuffled)
    assert set(first.values()) <= {"dev", "test"}
    for side in ("dev", "test"):
        epic = sum(n for name, n in sizes["Mahābhārata"].items()
                   if first.get(f"Mahābhārata/{name}") == side)
        assert tool.GENRE_QUOTA * 0.8 <= epic <= tool.GENRE_QUOTA * tool.QUOTA_SLACK
    # A short text is one unit; a long one is split by chapter.
    assert first["Meghadūta"] in ("dev", "test")
    assert not any(k.startswith("Meghadūta/") for k in first)
    assert "Hitopadeśa" not in first and any(k.startswith("Hitopadeśa/") for k in first)
    # The side of a unit is the parity of the SHA-1 of its name.
    assert tool.unit_hash("Meghadūta") == int(hashlib.sha1("Meghadūta".encode()).hexdigest(), 16)
    assert first["Meghadūta"] == ("dev" if tool.unit_hash("Meghadūta") % 2 == 0 else "test")


def test_vedic_and_eval_lists_do_not_overlap():
    tool = load_tool()
    eval_texts = [t for texts in tool.EVAL_GENRES.values() for t in texts]
    assert len(eval_texts) == len(set(eval_texts))
    assert not set(eval_texts) & tool.VEDIC_TEXTS
    assert {"Ṛgveda", "Śatapathabrāhmaṇa", "Bṛhadāraṇyakopaniṣad", "Āpastambaśrautasūtra"} <= tool.VEDIC_TEXTS


@pytest.mark.parametrize("uns, lemma, upos, feats, want", [
    ("rāmaḥ", "rāma", "NOUN", {"Case": "Nom", "Number": "Sing"}, "rAmas"),
    ("punaḥ", "punar", "ADV", {}, "punar"),
    ("pitaḥ", "pitṛ", "NOUN", {"Case": "Voc", "Number": "Sing"}, "pitar"),
    ("pituḥ", "pitṛ", "NOUN", {"Case": "Gen", "Number": "Sing"}, "pitur"),
    ("vanaṃ", "vana", "NOUN", {"Case": "Acc", "Number": "Sing"}, "vanam"),
    ("saṃcayam", "saṃcaya", "NOUN", {"Case": "Acc", "Number": "Sing"}, "saYcayam"),
    ("tad", "tad", "PRON", {"Case": "Nom", "Number": "Sing"}, "tat"),
    ("gachati", "gam", "VERB", {"Tense": "Pres"}, "gacCati"),
])
def test_kosha_form(uns, lemma, upos, feats, want):
    tool = load_tool()
    assert tool.kosha_form(uns, lemma, upos, feats, False) == want


def test_kosha_form_keeps_stem_finals_of_compound_members():
    tool = load_tool()
    assert tool.kosha_form("tad", "tad", "PRON", {"Case": "Cpd"}, True) == "tad"
    assert tool.kosha_form("manaḥ", "manas", "NOUN", {"Case": "Cpd"}, True) == "manas"
    # DCS writes vocalic l and long vocalic r with two stray code points.
    assert tool.kosha_form("k\uffb1ptam", "k\uffb1p", "VERB", {}, False) == "kxptam"
    assert tool.kosha_lemma("prak\uffde", "VERB") == "prakF"
    assert tool.kosha_form("r\u00e4ma", "x", "NOUN", {}, False) is None


@pytest.mark.parametrize("lemma, upos, want", [
    ("mad", "PRON", "asmad"), ("tvad", "PRON", "yuzmad"), ("ka", "PRON", "kim"),
    ("mad", "VERB", "mad"), ("ka", "NOUN", "ka"),
    ("bhagavant", "NOUN", "Bagavat"), ("saṃgam", "VERB", "saNgam"), ("āgam", "VERB", "Agam"),
    ("kāray", "VERB", "kAray"), ("dhanaṃjaya", "NOUN", "DanaYjaya"),
])
def test_kosha_lemma(lemma, upos, want):
    assert load_tool().kosha_lemma(lemma, upos) == want


@pytest.mark.parametrize("feats, want", [
    ({"Tense": "Pres", "Mood": "Ind"}, "lat"),
    ({"Tense": "Pres", "Mood": "Opt"}, "vidhilin"),
    ({"Tense": "Pres", "Mood": "Imp"}, "lot"),
    ({"Tense": "Impf", "Mood": "Ind"}, "lan"),
    ({"Tense": "Fut", "Mood": "Ind"}, "lrt"),
    ({"Tense": "Fut", "Mood": "Ind", "Formation": "peri"}, "lut"),
    ({"Tense": "Past", "Mood": "Ind"}, "lit"),
    ({"Tense": "Past", "Mood": "Ind", "Formation": "s"}, "lun"),
    ({"Tense": "Past", "Mood": "Jus"}, "lun"),
    ({"Tense": "Fut", "Mood": "Cond"}, "lrn"),
    ({"Mood": "Prec"}, "ashirlin"),
])
def test_lakara(feats, want):
    assert load_tool().lakara(feats) == want


def test_canon_feats_uses_the_shared_vocabulary():
    from sktwords import types

    tool = load_tool()
    noun = tool.canon_feats("NOUN", {"Case": "Ins", "Number": "Plur", "Gender": "Fem"})
    assert noun == {"pos": "nominal", "case": "ins", "number": "pl", "gender": "f"}
    verb = tool.canon_feats("VERB", {"Tense": "Pres", "Mood": "Ind", "Person": "3", "Number": "Sing"})
    assert verb == {"pos": "verb", "number": "sg", "person": "3", "tense": "lat"}
    part = tool.canon_feats("VERB", {"VerbForm": "Part", "Case": "Nom", "Number": "Sing", "Gender": "Masc"})
    assert part["pos"] == "participle" and part["participle"] == "past"
    assert tool.canon_feats("VERB", {"VerbForm": "Conv"}) == {"pos": "absolutive"}
    assert tool.canon_feats("NOUN", {"Case": "Cpd"}) == {"pos": "stem"}
    assert tool.canon_feats("PART", {}) == {"pos": "indeclinable"}
    for feats in (noun, verb, part):
        assert feats["pos"] in types.POS
        assert feats.get("case", "nom") in types.CASE
        assert feats.get("number", "sg") in types.NUMBER
        assert feats.get("tense", "lat") in types.TENSE


def make_line(tool, text, chunks):
    """A `Line` from chunks, each a list of (lemma, upos, feats, un-sandhied form)."""
    line = tool.Line("1", text)
    for surface, words in zip(text.split(), chunks):
        first = len(line.toks) + 1
        if len(words) > 1:
            line.chunks.append((str(first), str(first + len(words) - 1), surface))
        for i, (lemma, upos, feats, uns) in enumerate(words):
            line.toks.append(tool.Tok(surface if len(words) == 1 else uns, lemma, upos, feats, uns, True))
            line.chunks.append((str(first + i), str(first + i), None))
    tool._resolve_chunks(line)
    tool._mark_indeclinable_members(line)
    return line


def test_checker_repairs_reconstructed_forms():
    """The faults of DCS's reconstructed forms that the builder puts right."""
    tool = load_tool()
    voc = {"Case": "Voc", "Number": "Sing", "Gender": "Masc"}
    ins = {"Case": "Ins", "Number": "Sing", "Gender": "Masc"}
    gen = {"Case": "Gen", "Number": "Sing"}
    nom_f = {"Case": "Nom", "Number": "Sing", "Gender": "Fem"}
    imp = {"Tense": "Pres", "Mood": "Imp", "Person": "2", "Number": "Sing"}
    example = make_line(tool, "śṛṇu rājan me vāg rasena mahārāja", [
        [("śru", "VERB", imp, "śṛṇu")],
        [("rājan", "NOUN", voc, "rājñ")],              # bare weak stem
        [("mad", "PRON", gen, "mama")],                # the other genitive
        [("vāc", "NOUN", nom_f, "vāc")],               # stem for the nominative
        [("rasa", "NOUN", ins, "raseṇa")],             # wrong retroflexion
        [("mahat", "ADJ", {"Case": "Cpd"}, "mahā"),
         ("rāja", "NOUN", voc, "rājaiḥ")],              # instrumental plural for the vocative
    ])
    assert example.complete and tool.Checker().check(example)
    assert [t.form for t in example.toks] == ["SfRu", "rAjan", "me", "vAk", "rasena", "mahA", "rAja"]
    assert all(t.verified for t in example.toks)
    assert [t.cpd for t in example.toks] == [False] * 5 + [True, False]


def test_checker_keeps_the_s_of_a_regular_ending():
    """Printed -A before a voiced sound: -As in the genitive, -A in a nominative singular."""
    tool = load_tool()
    pres = {"Tense": "Pres", "Mood": "Ind", "Person": "3", "Number": "Sing"}
    part = {"VerbForm": "Part", "Tense": "Pres", "Gender": "Fem"}
    line = make_line(tool, "gacchantyā vadhvā gṛhaṃ sakhā gacchati", [
        [("gam", "VERB", {"Case": "Gen", "Number": "Sing", **part}, "gacchatyāḥ")],
        [("vadhū", "NOUN", {"Case": "Gen", "Number": "Sing", "Gender": "Fem"}, "vadhvaḥ")],
        [("gṛha", "NOUN", {"Case": "Acc", "Number": "Sing", "Gender": "Neut"}, "gṛham")],
        [("sakhi", "NOUN", {"Case": "Nom", "Number": "Sing", "Gender": "Masc"}, "sakhiḥ")],
        [("gam", "VERB", pres, "gacchati")],
    ])
    assert tool.Checker().check(line)
    assert [t.form for t in line.toks] == ["gacCantyAs", "vaDvAs", "gfham", "saKA", "gacCati"]


def test_checker_rejects_forms_that_do_not_give_the_print():
    tool = load_tool()
    nom = {"Case": "Nom", "Number": "Sing", "Gender": "Masc"}
    wrong = make_line(tool, "rāmo gacchati", [
        [("rāma", "NOUN", nom, "sītā")],
        [("gam", "VERB", {"Tense": "Pres", "Mood": "Ind", "Person": "3", "Number": "Sing"}, "gacchati")],
    ])
    assert not tool.Checker().check(wrong)
    assert [t.verified for t in wrong.toks] == [False, True]
    # A vowel is never lost across the space between two printed words.
    fused = make_line(tool, "me 'sti", [
        [("mad", "PRON", {"Case": "Gen", "Number": "Sing"}, "mea")],
        [("as", "VERB", {"Tense": "Pres", "Mood": "Ind", "Person": "3", "Number": "Sing"}, "asti")],
    ])
    tool.Checker().check(fused)
    assert fused.toks[0].form == "me"


def test_indeclinable_first_members_are_compound_members():
    tool = load_tool()
    acc = {"Case": "Acc", "Number": "Sing", "Gender": "Masc"}
    line = make_line(tool, "aprāptaṃ sukṛtaṃ caiva natu", [
        [("a", "PART", {}, "a"), ("prāp", "VERB", {"VerbForm": "Part", **acc}, "prāptam")],
        [("su", "ADV", {}, "su"), ("kṛ", "VERB", {"VerbForm": "Part", **acc}, "kṛtam")],
        [("ca", "CONJ", {}, "ca"), ("eva", "PART", {}, "eva")],        # two words fused by sandhi
        [("na", "PART", {}, "na"), ("tu", "PART", {}, "tu")],          # two words printed solid
    ])
    assert [t.cpd for t in line.toks] == [True, False, True, False, False, False, False, False]
    assert tool.canon_feats(line.toks[0].upos, line.toks[0].feats) == {"pos": "stem"}
    assert tool.coarse_tag(line.toks[2].upos, line.toks[2].feats) == "CPD"
    assert tool.Checker().check(line)


def test_lemma_alternates_name_the_bare_root(tmp_path):
    tool = load_tool()
    verbs = [
        ("gam", ""), ("āgam", "ā"), ("saṃgam", "sam"),
        ("nam", ""), ("praṇam", "pra"),                      # the preverb retroflexes n
        ("sad", ""), ("niṣad", "ni"),                        # ... and s
        ("sthā", ""), ("adhiṣṭhā", "adhi"), ("utthā", "ut"),
        ("stṛ", ""), ("tṛ", ""), ("uttṛ", "ut"),             # only sTA and stamB drop their s
        ("i", ""), ("ī", ""), ("upe", "upa"),                # upa + i and upa + I both give upe
        ("nī", ""), ("nī", "ni"),                            # a root, and ni + i
        ("kram", ""), ("niṣkram", "niḥ"),
        ("śvas", ""), ("ucchvas", "ut"),
        ("cint", ""), ("cintay", ""),
    ]
    dictionary = tmp_path / "dictionary.csv"
    with open(dictionary, "w", encoding="utf-8") as f:
        f.write("id\tword\tgrammar\tpreverbs\tmeanings\n")
        f.write("0\tdeva\tm\t\ta god\n")
        for n, (word, preverbs) in enumerate(verbs, 1):
            f.write(f"{n}\t{word}\t1. P.\t{preverbs}\t\n")
    alternates = tool.LemmaAlternates(dictionary)
    got = {(word, pre): alternates.get(tool.kosha_lemma(word, "VERB"), str(n))
           for n, (word, pre) in enumerate(verbs, 1)}
    assert got[("āgam", "ā")] == ("gam",)
    assert got[("saṃgam", "sam")] == ("gam",)
    assert got[("praṇam", "pra")] == ("nam",)
    assert got[("niṣad", "ni")] == ("sad",)
    assert got[("adhiṣṭhā", "adhi")] == ("sTA",)
    assert got[("utthā", "ut")] == ("sTA",)
    assert got[("uttṛ", "ut")] == ("tf",)
    assert got[("upe", "upa")] == ("I", "i")
    assert got[("nī", "")] == ()
    assert got[("nī", "ni")] == ("I", "i")
    assert got[("niṣkram", "niḥ")] == ("kram",)
    assert got[("ucchvas", "ut")] == ("Svas",)
    assert got[("cintay", "")] == ("cinti", "cint")
    assert got[("gam", "")] == ()
    assert alternates.get("Agam") == ()                      # without the lemma id nothing is known


@needs_eval
@pytest.mark.skipif(
    dcs_conllu() is None or not (vidyut_dir() / "kosha").exists(),
    reason="DCS corpus or vidyut data not downloaded",
)
def test_eval_files_are_what_the_builder_writes(tmp_path):
    tool = load_tool()
    assert tool.main(["--eval-only", "--dcs", str(dcs_conllu()), "--eval", str(tmp_path),
                      "--resources", str(tmp_path / "res")]) == 0
    for path in EVAL_FILES:
        assert (tmp_path / path.name).read_bytes() == path.read_bytes(), path.name


# --------------------------------------------------------------------------- #
# sa / sas, and the compound flag in the strict score
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("a, b", [("sa", "sas"), ("eza", "ezas"), ("Bo", "Bos"), ("sa", "saH")])
def test_gold_visarga_pairs_are_one_word(a, b):
    assert normalize_form(a) == normalize_form(b)
    s = score_line([(a, "tad")], [g(b, "tad")])
    assert s.matched == 1 and s.exact


@pytest.mark.parametrize("word", ["sama", "ezA", "Boga", "tasya", "s", "so"])
def test_visarga_pairs_are_only_those_words(word):
    assert normalize_form(word) == word


def test_compound_member_sa_is_not_sas():
    assert normalize_form("sa", member=True) != normalize_form("sas")
    gold = [g("sa", "sa", cpd=True), g("kAma", "kAma")]
    assert score_line([("sas", "tad"), ("kAma", "kAma")], gold).matched == 1
    assert score_line([("sa", "sa", True), ("kAma", "kAma", False)], gold).matched == 2


FLAGGED = [g("rAja", "rAja", cpd=True), g("putra", "putra"), g("gacCati", "gam")]


def test_flags_default_changes_nothing():
    pred = [("rAja", "rAja"), ("putra", "putra"), ("gacCati", "gam")]
    assert score_line(pred, FLAGGED) == score_line(pred, FLAGGED, flags=False)
    wrong = [("rAja", "rAja", False), ("putra", "putra", True), ("gacCati", "gam", False)]
    plain = score_line(wrong, FLAGGED)
    assert plain.matched == 3 and plain.exact and not plain.flagged


def test_flags_require_the_compound_flag_in_strict_and_exact():
    good = [("rAja", "rAja", True), ("putra", "putra", False), ("gacCati", "gam", False)]
    s = score_line(good, FLAGGED, flags=True)
    assert s.matched == 3 and s.exact and s.flagged
    wrong = [("rAja", "rAja", False), ("putra", "putra", True), ("gacCati", "gam", False)]
    s = score_line(wrong, FLAGGED, flags=True)
    assert s.matched == 1 and not s.exact
    assert (s.gold_ok, s.pred_ok) == (3, 3)               # lenient numbers do not move
    assert s.lemma_total == 3
    # a missing flag counts as False
    s = score_line([("rAja", "rAja"), ("putra", "putra"), ("gacCati", "gam")], FLAGGED, flags=True)
    assert s.matched == 2 and not s.exact


def test_flags_in_aggregate_and_evaluate(tmp_path):
    wrong = [("rAja", "rAja", False), ("putra", "putra", False), ("gacCati", "gam", False)]
    plain = aggregate([score_line(wrong, FLAGGED)])
    assert "flags" not in plain
    flagged = aggregate([score_line(wrong, FLAGGED, flags=True)], flags=True)
    assert flagged["flags"] is True
    assert flagged["recall"] == pytest.approx(2 / 3) and plain["recall"] == 1.0
    assert flagged["lenient_f1"] == plain["lenient_f1"]
    with pytest.raises(ValueError):
        aggregate([score_line(wrong, FLAGGED)], flags=True)
    path = tmp_path / "e.jsonl"
    path.write_text(json.dumps({"id": "1", "surface": "rAjaputro gacCati", "gold": [
        {"form": "rAja", "lemma": "rAja", "cpd": True}, {"form": "putra", "lemma": "putra"},
        {"form": "gacCati", "lemma": "gam"}]}) + "\n")
    assert evaluate(path, lambda _: wrong)["f1"] == 1.0
    assert evaluate(path, lambda _: wrong, flags=True)["recall"] == pytest.approx(2 / 3)


# --------------------------------------------------------------------------- #
# Builder: the reading table
# --------------------------------------------------------------------------- #

def test_ambiguous_forms():
    tool = load_tool()
    from collections import Counter
    two_lemmas = Counter({("a", "nom.sg"): 150, ("b", "nom.sg"): 60})
    two_tags = Counter({("a", "nom.sg"): 150, ("a", "acc.sg"): 60})
    one_main = Counter({("a", "nom.sg"): 190, ("b", "nom.sg"): 5, ("a", "acc.sg"): 5})
    rare = Counter({("a", "nom.sg"): 100, ("b", "nom.sg"): 90})
    assert tool.ambiguous(two_lemmas) and tool.ambiguous(two_tags)
    assert not tool.ambiguous(one_main)          # 5 of 200 is under 5 %... 2.5 %
    assert not tool.ambiguous(rare)              # fewer than 200 in all


def test_reading_rows():
    tool = load_tool()
    from collections import Counter
    reading = Counter({("te", "yuzmad", "dat.sg"): 150, ("te", "tad", "nom.pl"): 80,
                       ("rAmas", "rAma", "nom.sg"): 300, ("rare", "x", "V"): 2,
                       ("few", "x", "V"): 3})
    before = Counter({("te", "yuzmad", "dat.sg", "V"): 150, ("te", "tad", "nom.pl", "<s>"): 80,
                      ("rAmas", "rAma", "nom.sg", "V"): 300})
    after = Counter({("te", "yuzmad", "dat.sg", "</s>"): 150})
    rows, context = tool.reading_rows(reading, before, after)
    assert context == ["te"]
    forms = {r[0] for r in rows}
    assert forms == {"te", "rAmas", "few"}                  # "rare" has 2 < 3
    assert ("te", "p", "tad", "nom.pl", "<s>", 80) in rows
    assert ("te", "n", "yuzmad", "dat.sg", "</s>", 150) in rows
    assert not [r for r in rows if r[0] == "rAmas" and r[1] != "r"]   # not ambiguous
    assert rows == sorted(rows, key=lambda r: (r[0], "rpn".index(r[1]), -r[5], r[2], r[3], r[4]))
