"""Output rendering, on hand-built results (no data files needed)."""

from __future__ import annotations

import json
import re

import pytest

from sktwords.render import SCHEMA, display_width, render_json, render_text
from sktwords.types import Analysis, Gloss, Morpheme, Result, Segmentation, Token


def nominal(pada, lemma, gender, case, number, gloss, *, score=-1.0, label=None):
    return Analysis(
        pada=pada, pos="nominal", lemma=lemma, stem=lemma, gender=gender, case=case,
        number=number, lexical=True, score=score,
        label_en=label or f"{case}. {number}. {gender}.",
        label_sa="prathamā ekavacana puṃliṅga",
        glosses=[Gloss(lemma, gender, gloss, "dcs")],
        morphemes=[Morpheme(lemma, "stem", f"{lemma} (stem)", gloss),
                   Morpheme("s" if pada.endswith("s") else "", "ending", f"su ({case}. {number}.)",
                            "(subject)")])


def verb(pada, root, gana, gloss, prefixes=(), lemma=None, label="3rd sg. present active"):
    return Analysis(
        pada=pada, pos="verb", lemma=lemma or root, root=root, gana=gana, prefixes=prefixes,
        tense="lat", person="3", number="sg", voice="active", pada_type="P", lexical=True,
        label_en=label, label_sa="laṭ prathama-puruṣa ekavacana kartari parasmaipada",
        glosses=[Gloss(lemma or root, "cl.1", gloss, "builtin")],
        morphemes=[Morpheme(root, "root", f"√{root} (class {gana})", gloss),
                   Morpheme("a", "vikarana", "śap (class 1 present stem)", ""),
                   Morpheme("ti", "ending", "tip (3rd sg. parasmaipada)", "he/she/it")])


def kta(pada, stem, root, gana, *, gender="m", case="nom", number="sg"):
    return Analysis(
        pada=pada, pos="participle", lemma=root, stem=stem, root=root, gana=gana, krt="kta",
        gender=gender, case=case, number=number, lexical=True,
        label_en="nom. sg. m., past passive participle", label_sa="kta prathamā",
        glosses=[Gloss(root, "cl.1", "to protect, guard", "builtin")],
        morphemes=[Morpheme(root, "root", f"√{root} (class {gana})", "to protect, guard"),
                   Morpheme("ita", "krt", "kta (past passive participle)", "(having been) done"),
                   Morpheme("s", "ending", "su (nom. sg.)", "(subject)")])


def tok(surface, pada, start, analyses, cwn=False):
    return Token(surface, pada, start, start + len(surface), analyses, cwn)


def sentence() -> Result:
    text = "Darmo rakzati rakzitaH"
    t1 = tok("Darmo", "Darmas", 0, [nominal("Darmas", "Darma", "m", "nom", "sg",
                                             "law, duty, right conduct, merit")])
    t2 = tok("rakzati", "rakzati", 6, [verb("rakzati", "rakz", 1, "to protect, guard")])
    t3 = tok("rakzitaH", "rakzitas", 14, [kta("rakzitas", "rakzita", "rakz", 1)])
    alt = Segmentation([tok("Darmo", "Darmas", 0, [t1.analyses[0]]),
                        tok("rakzati", "rakzati", 6, [t2.analyses[0]]),
                        tok("rakzitaH", "rakzitar", 14, [t3.analyses[0]])], -9.0)
    return Result("Darmo rakzati rakzitaH", text,
                  [Segmentation([t1, t2, t3], -5.0), alt])


def compound_result() -> Result:
    rAja = Analysis(pada="rAja", pos="stem", lemma="rAjan", stem="rAjan", lexical=True,
                    label_en="compound member", glosses=[Gloss("rAjan", "m", "king", "dcs")],
                    morphemes=[Morpheme("rAja", "stem", "rāja (stem)", "king")])
    putra = nominal("putras", "putra", "m", "nom", "sg", "son")
    unknown = tok("kkk", "kkk", 14, [])
    toks = [tok("rAja", "rAja", 0, [rAja], True), tok("putraH", "putras", 4, [putra])]
    return Result("rAjaputraH kkk", "rAjaputraH kkk", [Segmentation(toks + [unknown], -3.0)])


# --------------------------------------------------------------------------- #


def test_structure_of_a_simple_sentence():
    lines = render_text(sentence()).splitlines()
    assert lines[0] == "Darmo rakzati rakzitaH"            # as typed
    assert lines[1] == "= dharmaḥ | rakṣati | rakṣitaḥ"     # padaccheda, IAST, visarga restored
    heads = [ln for ln in lines if ln and not ln.startswith((" ", "=", "other", "Darmo"))]
    assert [h.split()[0] for h in heads] == ["dharmaḥ", "rakṣati", "rakṣitaḥ"]
    assert any(re.match(r"dharmaḥ\s+dharma m\.\s+nom\. sg\.", ln) for ln in lines)
    assert any(re.match(r"rakṣati\s+√rakṣ 1P\s+3rd sg\. present active", ln) for ln in lines)
    assert any(re.match(r"rakṣitaḥ\s+rakṣita\s+past passive participle of √rakṣ 1, m\. nom\. sg\.",
                        ln) for ln in lines)


def test_morpheme_lines_are_indented_and_aligned():
    out = render_text(sentence()).splitlines()
    i = next(n for n, ln in enumerate(out) if ln.startswith("rakṣati"))
    block = out[i + 1:i + 4]
    assert all(ln.startswith("  ") for ln in block)
    forms = [ln.strip().split()[0] for ln in block]
    assert forms == ["rakṣ", "a", "ti"]
    # the kind column starts at the same place on every line
    cols = {ln.index(kind) for ln, kind in zip(block, ["root", "vikarana", "ending"])}
    assert len(cols) == 1
    assert "to protect, guard" in block[0]


def test_zero_ending_is_a_dash():
    a = nominal("tat", "tad", "n", "nom", "sg", "that")
    a.morphemes[1] = Morpheme("", "ending", "su (nom. sg.)", "(subject)")
    res = Result("tat", "tat", [Segmentation([tok("tat", "tat", 0, [a])], -1.0)])
    text = render_text(res)
    assert re.search(r"^\s+-\s+ending", text, re.M)


def test_alternative_division_line():
    res = sentence()
    res.segmentations[1].tokens[0] = tok("Darmo", "Darma", 0, [nominal("Darma", "Darma", "n", "nom", "sg", "x")])
    text = render_text(res)
    last = text.rstrip().splitlines()[-1]
    assert last.startswith("other division: dharma | rakṣati")
    assert "other division" not in render_text(res, show_alternatives=False)


def test_identical_second_division_is_not_shown():
    res = sentence()
    # the second segmentation differs only in the pada's un-sandhied r/s spelling of the last word,
    # which displays the same way
    assert "other division" not in render_text(res)


def test_unknown_stretch():
    text = render_text(compound_result())
    line = next(ln for ln in text.splitlines() if ln.startswith("kkk"))
    assert re.match(r"kkk\s+no analysis$", line)
    assert not any("kkk" in ln and "√" in ln for ln in text.splitlines())   # nothing invented


def test_compound_block():
    lines = render_text(compound_result()).splitlines()
    assert lines[1] == "= rāja-putraḥ | kkk"
    head = next(ln for ln in lines if ln.startswith("rāja-putraḥ"))
    assert head.split()[-1] == "compound"
    i = lines.index(head)
    member = lines[i + 1]
    assert member.startswith("  ") and re.match(r"\s+rāja-\s+\(rājan\)\s+king$", member)
    final = lines[i + 2]
    assert re.match(r"\s+putraḥ\s+putra m\.\s+nom\. sg\.", final)
    # final member carries the full parse, indented under it
    assert re.match(r"\s{4,}putra\s+stem\s+son", lines[i + 3])
    # the compound is one block: the next top-level line is the unknown word
    assert lines[i + 5].startswith("kkk")


def test_readings_collapse_and_limit():
    rA = [nominal("tat", "tad", "n", "nom", "sg", "that", score=-1),
          nominal("tat", "tad", "n", "acc", "sg", "that", score=-1.1),
          nominal("tat", "tad", "m", "nom", "sg", "that", score=-1.2),
          nominal("tat", "tad", "m", "acc", "sg", "that", score=-1.3)]
    res = Result("tat", "tat", [Segmentation([tok("tat", "tat", 0, rA)], -1.0)])
    text = render_text(res)
    ors = [ln for ln in text.splitlines() if ln.startswith("or")]
    # the first reading is nom. sg. n.; the other three fold: acc. sg. n. | m. nom./acc. sg.
    assert len(ors) == 2
    assert any("tad m. " in ln or "m." in ln for ln in ors)
    assert any("nom./acc. sg." in ln for ln in ors)
    assert len(render_text(res, max_readings=2).split("\nor")) == 2     # one 'or' line
    assert "\nor" not in render_text(res, max_readings=1)


def test_readings_never_merge_unrelated_case_gender_pairs():
    rA = [nominal("x", "tad", "n", "nom", "sg", "that"),
          nominal("x", "tad", "n", "acc", "sg", "that"),
          nominal("x", "tad", "m", "nom", "sg", "that")]
    res = Result("x", "x", [Segmentation([tok("x", "x", 0, rA)], -1.0)])
    ors = [ln for ln in render_text(res, max_readings=9).splitlines() if ln.startswith("or")]
    # (n., acc.) and (m., nom.) must stay separate lines
    assert len(ors) == 2
    assert not any("nom./acc." in ln and "m./n." in ln for ln in ors)


def test_prefixed_verb_shows_dictionary_meaning_with_source():
    a = verb("samavaiti", "i", 2, "to go", prefixes=("sam", "ava"), lemma="samave")
    a.glosses = [Gloss("samave", "2.P.", "to come together; to unite", "dcs"),
                 Gloss("i", "cl.2", "to go", "builtin")]
    res = Result("samavaiti", "samavaiti", [Segmentation([tok("samavaiti", "samavaiti", 0, [a])], 0)])
    text = render_text(res)
    assert re.search(r"sam-ava-√i 2P \(samave\)", text)
    assert re.search(r"means\s+to come together; to unite \[dcs\]", text)
    # a plain verb has no extra meaning line
    assert "means" not in render_text(sentence())


def test_sanskrit_labels_option():
    text = render_text(sentence(), sanskrit_labels=True)
    assert "laṭ prathama-puruṣa ekavacana" in text
    assert "3rd sg. present active" not in text


def test_brief_mode_one_line_per_word():
    out = render_text(sentence(), brief=True).splitlines()
    assert out[:2] == ["Darmo rakzati rakzitaH", "= dharmaḥ | rakṣati | rakṣitaḥ"]
    body = [ln for ln in out[3:] if ln and not ln.startswith("other")]
    assert len(body) == 3
    assert re.match(r"rakṣati\s+√rakṣ 1P\s+3rd sg\. present active\s+to protect, guard$", body[1])
    # at most two senses
    a = nominal("x", "x", "m", "nom", "sg", "a; b; c; d")
    res = Result("x", "x", [Segmentation([tok("x", "x", 0, [a])], 0)])
    assert render_text(res, brief=True).rstrip().endswith("a; b")


@pytest.mark.parametrize("script", ["iast", "deva", "slp1", "hk"])
def test_columns_align_in_every_script(script):
    text = render_text(sentence(), script=script)
    lines = text.splitlines()
    heads = [ln for ln in lines[3:] if ln and not ln.startswith((" ", "other", "or"))]
    # the lemma column starts at the same display column on every head line
    starts = set()
    for h in heads:
        first = h.split("  ")[0]
        starts.add(display_width(first) + (len(h) - len(h.lstrip(" "))) +
                   len(h[len(first):]) - len(h[len(first):].lstrip(" ")))
    assert len(starts) == 1, (script, heads)


def test_devanagari_output_and_width_of_combining_marks():
    text = render_text(sentence(), script="deva")
    assert "= धर्मः | रक्षति | रक्षितः" in text
    assert display_width("rāmaḥ") == 5          # combining marks do not count
    assert display_width("a\u0301") == 1
    assert display_width("क्ष") == 1             # a conjunct is one cell
    assert display_width("का") == 1


def test_wrapping_with_hanging_indent():
    long = "; ".join(["sense number %d of a very long definition" % i for i in range(8)])
    a = nominal("x", "x", "m", "nom", "sg", long)
    res = Result("x", "x", [Segmentation([tok("x", "x", 0, [a])], 0)])
    lines = render_text(res, width=60).splitlines()
    assert all(display_width(ln) <= 60 for ln in lines)
    # the gloss column would be too narrow: the meaning hangs under the form
    assert any(ln.strip().startswith("sense number 0") for ln in lines)
    lines = render_text(res, width=70).splitlines()
    assert all(display_width(ln) <= 70 for ln in lines)
    stem = next(i for i, ln in enumerate(lines) if "stem" in ln and "sense number 0" in ln)
    col = lines[stem].index("sense number 0")
    assert lines[stem + 1].startswith(" " * col) and lines[stem + 1].strip() != ""


def test_color_only_when_asked():
    assert "\x1b[" not in render_text(sentence())
    assert "\x1b[" in render_text(sentence(), color=True)
    plain = re.sub(r"\x1b\[[0-9;]*m", "", render_text(sentence(), color=True))
    assert plain == render_text(sentence())


def test_empty_result_and_bad_script():
    assert render_text(Result("", "", [])) == "\n"
    with pytest.raises(ValueError):
        render_text(sentence(), script="klingon")


# --------------------------------------------------------------------------- #
# JSON
# --------------------------------------------------------------------------- #


def test_json_schema_and_roundtrip():
    d = render_json(sentence())
    d2 = json.loads(json.dumps(d, ensure_ascii=False))
    assert d2 == d
    assert d["schema"] == SCHEMA and d["script"] == "iast" and d["n_segmentations"] == 2
    assert d["input"] == "Darmo rakzati rakzitaH"
    assert d["slp1"] == {"slp1": "Darmo rakzati rakzitaH", "text": "dharmo rakṣati rakṣitaḥ"}
    seg = d["segmentations"][0]
    assert seg["padaccheda"] == {"slp1": "Darmas | rakzati | rakzitas",
                                 "text": "dharmaḥ | rakṣati | rakṣitaḥ"}
    assert seg["words"] == [[0], [1], [2]]
    t = seg["tokens"][2]
    assert t["pada"] == {"slp1": "rakzitas", "text": "rakṣitaḥ"}
    assert (t["start"], t["end"], t["word"], t["compound_with_next"]) == (14, 22, 2, False)
    a = t["analyses"][0]
    assert a["pos"] == "participle" and a["krt"] == "kta" and a["root"]["text"] == "rakṣ"
    assert a["morphemes"][1] == {"form": {"slp1": "ita", "text": "ita"}, "kind": "krt",
                                 "label": "kta (past passive participle)",
                                 "gloss": "(having been) done"}
    assert a["glosses"][0]["headword"]["slp1"] == "rakz"
    assert set(a) >= {"pos", "lemma", "stem", "root", "gana", "prefixes", "secondary", "krt",
                      "tense", "person", "number", "voice", "pada_type", "gender", "case",
                      "lexical", "score", "label_en", "label_sa", "glosses", "morphemes"}


def test_json_compound_words_and_script():
    d = render_json(compound_result(), script="deva")
    seg = d["segmentations"][0]
    assert seg["words"] == [[0, 1], [2]]
    assert [t["word"] for t in seg["tokens"]] == [0, 0, 1]
    assert seg["tokens"][0]["compound_with_next"] is True
    assert seg["tokens"][1]["pada"]["text"] == "पुत्रः"
    assert seg["tokens"][2]["analyses"] == []
    assert seg["padaccheda"]["slp1"] == "rAja-putras | kkk"
    assert render_json(compound_result())["script"] == "iast"


# --------------------------------------------------------------------------- #
# round two: hidden readings, capped glosses, members, compact indeclinables
# --------------------------------------------------------------------------- #

from sktwords.render import GLOSS_MAX, HIDE_MARGIN, cap_gloss  # noqa: E402


def _tat_readings():
    return [nominal("tat", "tad", "n", "nom", "sg", "that", score=-1.0),
            nominal("tat", "kim", "n", "nom", "sg", "what", score=-1.0 - HIDE_MARGIN + 1),
            nominal("tat", "idam", "n", "nom", "sg", "this", score=-1.0 - HIDE_MARGIN - 1)]


def test_far_below_best_readings_are_hidden_unless_all():
    res = Result("tat", "tat", [Segmentation([tok("tat", "tat", 0, _tat_readings())], -1.0)])
    text = render_text(res, max_readings=9)
    ors = [ln for ln in text.splitlines() if ln.startswith("or")]
    assert len(ors) == 1 and "kim" in ors[0]
    assert "1 less likely reading not shown (--all shows them)" in text
    full = render_text(res, max_readings=9, show_all=True)
    assert len([ln for ln in full.splitlines() if ln.startswith("or")]) == 2
    assert "less likely" not in full


def test_hidden_count_includes_readings_cut_by_max_readings():
    res = Result("tat", "tat", [Segmentation([tok("tat", "tat", 0, _tat_readings())], -1.0)])
    assert "2 less likely readings not shown" in render_text(res, max_readings=1)


def test_derivation_alternative_of_the_same_noun_is_hidden():
    best = nominal("bhUtis", "bhUti", "f", "nom", "sg", "well-being", score=-1.0)
    alt = Analysis(pada="bhUtis", pos="nominal", lemma="bhU", stem="bhUti", krt="ktin",
                   root="bhU", gana=1, gender="f", case="nom", number="sg", score=-2.0,
                   label_en="nom. sg. f.")
    res = Result("x", "x", [Segmentation([tok("bhUtiH", "bhUtis", 0, [best, alt])], -1.0)])
    assert "\nor" not in render_text(res, max_readings=9)
    assert "\nor" in render_text(res, max_readings=9, show_all=True)


def test_cap_gloss():
    short = "law, duty, right conduct"
    assert cap_gloss(short) == short
    senses = "; ".join(f"sense {i} of the word" for i in range(12))
    out = cap_gloss(senses)
    assert display_width(out) <= GLOSS_MAX and out.endswith("\u2026")
    assert out.rstrip("\u2026").split("; ")[-1].startswith("sense")     # cut at a sense boundary
    one = "word " * 40
    out = cap_gloss(one)
    assert display_width(out) <= GLOSS_MAX and out.endswith("\u2026") and "  " not in out
    assert display_width(cap_gloss("क्ष " * 60)) <= GLOSS_MAX            # display columns, not characters


def test_long_gloss_is_capped_in_the_table_and_complete_on_the_means_line():
    long = "; ".join(f"meaning number {i} of a long entry" for i in range(10))
    a = nominal("x", "x", "m", "nom", "sg", long)
    res = Result("x", "x", [Segmentation([tok("x", "x", 0, [a])], 0)])
    lines = render_text(res).splitlines()
    stem = next(ln for ln in lines if " stem " in ln)
    assert stem.endswith("\u2026") and long not in stem
    means = next(ln for ln in lines if ln.strip().startswith("means"))
    assert long in means and means.endswith("[dcs]")


def test_short_gloss_has_no_means_line():
    a = nominal("x", "x", "m", "nom", "sg", "king")
    res = Result("x", "x", [Segmentation([tok("x", "x", 0, [a])], 0)])
    assert "means" not in render_text(res)


def _compound_word():
    a = nominal("avalokiteSvaras", "avalokiteSvara", "m", "nom", "sg", "name of a Bodhisattva")
    a.morphemes = [
        Morpheme("avalokita", "member", "avalokita", "look at"),
        Morpheme("avalokita", "derivation",
                 '<- ava-√lok "look at" + -ita (past passive participle)', ""),
        Morpheme("ISvara", "member", "īśvara", "lord, master"),
        Morpheme("mahA", "member", "mahat", "great"),
        Morpheme("s", "ending", "su (nom. sg.)", "(subject)")]
    return Result("x", "x", [Segmentation([tok("avalokiteSvaraH", "avalokiteSvaras", 0, [a])], 0)])


def test_members_and_derivation_line():
    lines = render_text(_compound_word()).splitlines()
    i = next(n for n, ln in enumerate(lines) if ln.strip().startswith("avalokita  member"))
    # the label equals the form: not repeated; the derivation hangs under its member
    assert re.match(r"\s+avalokita\s+member\s+look at$", lines[i])
    assert lines[i + 1].strip() == '<- ava-√lok "look at" + -ita (past passive participle)'
    assert len(lines[i + 1]) - len(lines[i + 1].lstrip()) > len(lines[i]) - len(lines[i].lstrip())
    assert re.match(r"\s+īśvara\s+member\s+lord, master$", lines[i + 2])      # form ISvara -> īśvara
    assert re.search(r"mahā\s+member\s+mahat\s+great$", lines[i + 3])          # label differs: shown
    assert "means  name of a Bodhisattva [dcs]" in render_text(_compound_word())


def test_member_label_in_devanagari():
    text = render_text(_compound_word(), script="deva")
    assert "महत्" in text and "mahat" not in text


def test_derivation_line_in_compound_member_block():
    mem = Analysis(pada="avalokita", pos="stem", lemma="avalok", stem="avalokita", krt="kta",
                   root="lok", lexical=True, label_en="compound member",
                   glosses=[Gloss("avalok", "v", "to look at", "dcs")],
                   morphemes=[Morpheme("lok", "root", "√lok (class 1)", "to look at"),
                              Morpheme("avalokita", "derivation",
                                       '<- ava-√lok "look at" + -ita (past passive participle)',
                                       "")])
    putra = nominal("putras", "putra", "m", "nom", "sg", "son")
    res = Result("x", "x", [Segmentation([tok("avalokita", "avalokita", 0, [mem], True),
                                           tok("putraH", "putras", 9, [putra])], -1.0)])
    lines = render_text(res).splitlines()
    i = next(n for n, ln in enumerate(lines) if ln.strip().startswith("avalokita-  "))
    assert lines[i].rstrip().endswith("to look at")
    assert lines[i + 1].strip().startswith('<- ava-√lok "look at"')


def test_derivation_is_in_json():
    d = render_json(_compound_word())
    kinds = [m["kind"] for m in d["segmentations"][0]["tokens"][0]["analyses"][0]["morphemes"]]
    assert kinds == ["member", "derivation", "member", "member", "ending"]


def test_indeclinable_is_one_line():
    a = Analysis(pada="eva", pos="indeclinable", lemma="eva", stem="eva", lexical=True,
                 label_en="indeclinable", glosses=[Gloss("eva", "ind", "only, just", "builtin")],
                 morphemes=[Morpheme("eva", "stem", "avyaya (indeclinable)", "only, just")])
    res = Result("eva", "eva", [Segmentation([tok("eva", "eva", 0, [a])], 0)])
    lines = render_text(res).splitlines()
    assert lines[3:] == ["eva  indeclinable  only, just"]
    assert "means" not in "\n".join(lines) and not any(ln.startswith(" ") for ln in lines)
    # the lemma is shown when it differs from the pada
    a2 = Analysis(pada="kutas", pos="indeclinable", lemma="kuta", stem="kuta", lexical=True,
                  label_en="indeclinable", morphemes=[Morpheme("kuta", "stem", "x", "whence?")])
    res = Result("kutaH", "kutaH", [Segmentation([tok("kutaH", "kutas", 0, [a2])], 0)])
    assert "kutaḥ  kuta  indeclinable  whence?" in render_text(res)


def test_secondary_label_is_not_repeated():
    a = verb("x", "lok", 1, "to see", label="3rd sg. present active, causative")
    a.secondary = ("causative",)
    res = Result("x", "x", [Segmentation([tok("x", "x", 0, [a])], 0)])
    head = render_text(res).splitlines()[3]
    assert head.count("causative") == 1


def test_narrow_width_hangs_the_gloss_under_the_form():
    a = verb("x", "lok", 1, "to see, look at, behold, observe")
    res = Result("x", "x", [Segmentation([tok("x", "x", 0, [a])], 0)])
    lines = render_text(res, width=50).splitlines()
    assert all(display_width(ln) <= 50 for ln in lines)
    assert any(ln.strip() == "to see, look at, behold, observe" for ln in lines)
