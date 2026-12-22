"""The JSON interface for graphical front ends (sktwords.mobile)."""

from __future__ import annotations

import json
import re

import pytest

from sktwords import __version__, cli, mobile, paths
from sktwords.render import SCHEMA, render_text

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")

LINE = "dharmakṣetre kurukṣetre samavetā yuyutsavaḥ"
LONG = ("āryāvalokiteśvaro bodhisattvo gambhīrāṃ prajñāpāramitācaryāṃ caramāṇo "
        "vyavalokayati sma")


def run(text, **options):
    out = mobile.analyze_json(text, json.dumps(options))
    assert isinstance(out, str) and out.isascii()
    return json.loads(out)


# -- no data needed ---------------------------------------------------------- #


@pytest.mark.parametrize("text", ["", "   ", "\n \t\n"])
def test_empty_input_is_a_friendly_state(text):
    d = run(text)
    assert d["ok"] and d["state"] == "empty" and d["lines"] == [] and d["message"]
    assert isinstance(d["elapsed_ms"], int)


@pytest.mark.parametrize("options", [
    "not json", "[1]", '{"scheme": "klingon"}', '{"scheme": 3}', '{"script": "runic"}',
    '{"script": ["iast"]}', '{"k": 0}', '{"k": "3"}', '{"k": true}',
])
def test_bad_options_are_an_answer_not_an_exception(options):
    d = json.loads(mobile.analyze_json("rāmaḥ", options))
    assert d["ok"] is False and d["error"].endswith(".")


def test_options_nested_too_deep_are_unreadable_options():
    d = json.loads(mobile.analyze_json("rāmaḥ", "[" * 100000))
    assert d == {"ok": False, "error": "The options of this request could not be read."}


def test_an_unexpected_failure_keeps_its_internals_out_of_the_sentence(monkeypatch):
    class Panic(BaseException):
        pass

    def broken(*_):
        raise Panic("called `Option::unwrap()` on a `None` value")

    monkeypatch.setattr(mobile, "_analyse", broken)
    monkeypatch.setattr(mobile, "_get_engine", broken)
    for d in (run("rāmaḥ"), json.loads(mobile.warm_up())):
        assert d["ok"] is False and "unwrap" in d["detail"] and "Panic" in d["detail"]
        assert "unwrap" not in d["error"] and "Panic" not in d["error"]


def test_warnings_name_only_what_was_typed():
    def f(chars, line):
        return mobile._plain_warning(
            f"could not read {chars} (read as itrans; --scheme names the input script)", line)
    assert f("'0'", "Krishna") == ("part of this could not be read as ITRANS; if it is written "
                                   "in another way, choose the input script by hand")
    assert f("'0', '%'", "rAma%").startswith("could not read '%' (read as ITRANS;")
    assert f('"\'"', "rAma'").startswith("could not read \"'\" (")
    assert mobile._plain_warning("something else", "x") == "something else"


# typed, as the analysis gets it
MARKS = [
    ("rāmo’pi gacchati", "rāmo'pi gacchati"),
    ("rāmo ʼpi", "rāmo 'pi"),
    ("so ‘ham asmi", "so 'ham asmi"),                       # a word processor's apostrophe
    ("सो ‘हम्", "सो 'हम्"),
    ("sa ‘gacchati’ ity uvāca", "sa gacchati ity uvāca"),
    ("‘rāmo ’pi’ iti", "rāmo 'pi iti"),
    ("‘so ‘ham’ iti", "so 'ham iti"),
    ("vane ‘gacchati’", "vane gacchati"),
    ("'rāmaḥ' iti", "rāmaḥ iti"),
    ("uvāca ‘rāmaḥ", "uvāca rāmaḥ"),                        # closed on a later line
    ("‘‘rāmaḥ’’", "rāmaḥ"),
    ("“ahiṃsā paramo dharmaḥ”", " ahiṃsā paramo dharmaḥ "),
    ("«rāmaḥ» „vanam“", " rāmaḥ   vanam "),
    ("vane – gacchati — sma…", "vane   gacchati   sma "),
    ("rāma‑lakṣmaṇau", "rāma-lakṣmaṇau"),
    ("dharma\u00adkṣe\u200btre", "dharmakṣetre"),
    ("\u202erāmaḥ\u202c", "rāmaḥ"),
    ("rāmaḥ ‖ vanam", "rāmaḥ || vanam"),
    ("rāmaḥ\ufffdvanam", "rāmaḥ vanam"),
    ("क्\u200dष", "क्ष"),
]


@pytest.mark.parametrize("typed, read", MARKS)
def test_typographic_marks(typed, read):
    clean, origin = mobile._clean(typed)
    assert clean == read and len(origin) == len(clean) and origin == sorted(origin)


@pytest.mark.parametrize("text", [
    "so 'ham rAmo'pi '", "tathA ''tmA", 'devaH "siva .rSi~n', "रामोऽपि । २ ॥ ॐ ॰", "ka^i_M~N@#%&*",
    "r̥ṣi ḻ ē ō ṁ", "sa' ca"])
def test_text_without_such_marks_is_left_alone(text):
    assert mobile._clean(text) == (text, list(range(len(text))))


def test_bad_text_is_an_answer_not_an_exception():
    assert json.loads(mobile.analyze_json(None))["ok"] is False


def test_too_long_input_is_refused_in_words():
    assert "too long" in run("rāmaḥ " * mobile.MAX_CHARS)["error"]
    assert "too long" in run("rāmaḥ\n" * (mobile.MAX_LINES + 1))["error"]


def test_missing_data_is_an_answer(monkeypatch, tmp_path):
    monkeypatch.setenv("SKTWORDS_DATA", str(tmp_path))
    monkeypatch.setattr(mobile, "_engine", None)
    monkeypatch.setattr(mobile, "_cache", type(mobile._cache)())
    assert "data" in run("rāmaḥ")["error"]
    assert json.loads(mobile.warm_up())["ok"] is False
    info = json.loads(mobile.info_json())
    assert info["ok"] and info["data_present"] is False and info["monier_williams"] is False


def test_info():
    d = json.loads(mobile.info_json())
    assert d["ok"] and d["version"] == __version__
    assert [s["id"] for s in d["schemes"]] == list(cli.SCHEMES)
    assert [s["id"] for s in d["scripts"]] == ["iast", "devanagari"]
    assert isinstance(d["monier_williams"], bool)


def test_abbreviations_are_spelled_out():
    f = mobile._spell_out
    assert f("nom./acc. sg.") == "nominative/accusative singular"
    assert f("3rd sg. present active") == "third person singular present active"
    assert f("agent noun or adjective in -a of √ji 1") == "agent noun or adjective in -a of √ji 1"


# -- with the data ----------------------------------------------------------- #


@needs_data
def test_warm_up():
    d = json.loads(mobile.warm_up())
    assert d["ok"] and d["version"] == __version__ and d["load_ms"] >= 0


@needs_data
def test_a_line():
    d = run(LINE)
    assert d["ok"] and d["state"] == "ok" and d["message"] == "" and d["input"] == LINE
    (line,) = d["lines"]
    assert line["schema"] == SCHEMA and line["source_line"] == 0
    seg = line["segmentations"][0]
    assert seg["padaccheda"]["text"] == "dharma-kṣetre | kurukṣetre | samavetāḥ | yuyutsavaḥ"
    words = seg["view"]["words"]
    assert len(words) == len(seg["words"])
    assert " | ".join(w["label"] for w in words) == seg["padaccheda"]["text"]
    assert all("-".join(w["parts"]) == w["label"] for w in words)
    assert words[0]["compound"] and words[0]["members"][0]["label"] == "dharma"
    assert words[0]["printed"] == "dharmakṣetre"
    third = words[2]
    assert third["printed"] == "samavetā" and third["label"] == "samavetāḥ"
    best = third["last"]["readings"][0]
    assert best["lemma"] == "samaveta" and "√i" in best["parse"] and best["meaning"]["text"]
    assert [r["form"] for r in best["rows"]][:3] == ["sam", "ava", "i"]


@needs_data
@pytest.mark.parametrize("text", [LINE, LONG, "sarve śūrā maheṣvāsāḥ", "gacchati", "hello"])
def test_the_view_has_what_render_text_prints(text):
    """Every head line, morpheme, meaning, "or" line and other division of the text is there."""
    d = run(text)
    results, _ = mobile._analyse_line(text, mobile._line_scheme(text, "iast"), 3)
    for line, res in zip(d["lines"], results):
        out = render_text(res)
        flat = re.sub(r"\s+", " ", out)
        view = line["segmentations"][0]["view"]
        ors = []
        for w in view["words"]:
            head = w["last"]
            if not head["analysed"]:
                assert f"{head['label']} no analysis" in flat
                continue
            for i, r in enumerate(head["readings"]):
                shown = " ".join(x for x in (r["lemma"], r["tag"], r["parse"]) if x)
                if i and r["shown"]:
                    ors.append("or " + shown)
                elif i == 0 and r["parse"] != "indeclinable":
                    assert shown in flat
            for row in head["readings"][0]["rows"]:
                if row["kind"] == "derivation":
                    assert row["text"] in out
                elif row["form"] and len(head["readings"][0]["rows"]) > 1:
                    assert row["form"] in out and row["label"] in out
            for m in w["members"]:
                assert m["label"] + "-" in out and all(n in out for n in m["notes"])
                assert m["gloss"][:40] in out
        assert ors == [re.sub(r"\s+", " ", x).strip() for x in out.splitlines()
                       if x.strip().startswith("or ")]
        others = [s["padaccheda"]["text"] for s in line["segmentations"][1:]
                  if s["view"]["plausible"]]
        if "other division: " in out:
            assert out.split("other division: ")[1].strip() == others[0]


@needs_data
def test_all_readings_are_there():
    head = run("yukte")["lines"][0]["segmentations"][0]["view"]["words"][0]["last"]
    shown = [r["shown"] for r in head["readings"]]
    assert shown[0] and shown.count(True) <= 3 and False in shown
    assert shown == sorted(shown, reverse=True)
    keys = [(r["lemma"], r["tag"], r["parse"]) for r in head["readings"]]
    assert len(keys) == len(set(keys))


@needs_data
def test_a_word_inside_a_printed_group():
    words = run("caiva saṃjaya")["lines"][0]["segmentations"][0]["view"]["words"]
    assert [w["label"] for w in words[:2]] == ["ca", "eva"]
    assert [w["within"] for w in words[:2]] == ["caiva", "caiva"]
    assert words[2]["printed"] == "saṃjaya" and words[2]["within"] == ""


@needs_data
def test_script_of_the_output():
    d = run("dharmakSetre", script="devanagari")
    line = d["lines"][0]
    assert d["script"] == "devanagari"
    assert line["segmentations"][0]["padaccheda"]["text"] == "धर्म-क्षेत्रे"
    assert line["segmentations"][0]["view"]["words"][0]["parts"] == ["धर्म", "क्षेत्रे"]
    same = run("धर्मक्षेत्रे", script="iast")["lines"][0]["segmentations"][0]
    assert same["padaccheda"]["text"] == "dharma-kṣetre"


@needs_data
def test_several_lines_and_dandas():
    d = run("saṃjaya uvāca\r\n\ntat tvam asi । rāmaḥ gacchati ॥ 2 ॥")
    assert [x["source_line"] for x in d["lines"]] == [0, 2, 2]


@needs_data
def test_a_plain_line_is_read_like_its_passage():
    d = run("Atha rāmaḥ\nAtha vane")
    assert [x["slp1"]["slp1"].split()[0] for x in d["lines"]] == ["aTa", "aTa"]


@needs_data
@pytest.mark.parametrize("text", ["123 ...", "?!", "你好"])
def test_no_sanskrit_letters(text):
    d = run(text)
    assert d["ok"] and d["state"] == "no_sanskrit" and d["message"] and not d["lines"]
    assert not any("--" in w for w in d["warnings"])


@needs_data
def test_not_sanskrit():
    d = run("hello computer")
    assert d["ok"] and d["state"] == "no_analysis" and d["message"]


@needs_data
@pytest.mark.parametrize("text", ["\ud800 rāmaḥ", "rāmaḥ\x00", "<img src=x> rāmaḥ", "'", "\u2028"])
def test_odd_characters(text):
    assert run(text)["ok"]


def divided(text, **options):
    return [x["segmentations"][0]["padaccheda"]["text"] for x in run(text, **options)["lines"]]


@needs_data
@pytest.mark.parametrize("typed, words", [
    ("rāmo’pi gacchati", "rāmaḥ | api | gacchati"),
    ("“ahiṃsā paramo dharmaḥ”", "ahiṃsā | paramaḥ | dharmaḥ"),
    ("dharmakṣetre – kurukṣetre", "dharma-kṣetre | kurukṣetre"),
    ("• dharmakṣetre — kurukṣetre…", "dharma-kṣetre | kurukṣetre"),
    ("so’ham asmi", "saḥ | aham | asmi"),
    ("dharma\u00adkṣetre", "dharma-kṣetre"),
    ("\u202erāmaḥ gacchati", "rāmaḥ | gacchati"),
    ("rāmaḥ β gacchati", "rāmaḥ | gacchati"),
])
def test_marks_do_not_hide_the_script(typed, words):
    assert divided(typed) == [words]


@needs_data
def test_the_typed_text_is_shown():
    text = "“rāmo’pi – vanaṃ” । ‘dharma\u00adkṣetre’ ॥ 2 ॥"
    d = run(text)
    assert d["input"] == text
    assert [x["input"] for x in d["lines"]] == ["“rāmo’pi – vanaṃ”", "‘dharma\u00adkṣetre’"]


@needs_data
def test_a_damaged_character_is_told():
    d = run("rāmaḥ \ud800 gacchati")
    assert d["warnings"] == ["a damaged character in this text was left out"]
    assert d["lines"][0]["scheme"] == "iast"


@needs_data
def test_a_request_cannot_block_the_analyser(monkeypatch):
    monkeypatch.setattr(mobile, "_cache", type(mobile._cache)())
    monkeypatch.setattr(mobile, "MAX_WORK", 20_000)
    d = run("a" * 300)
    assert d["ok"] is False and "too long" in d["error"] and "detail" not in d
    assert divided("rāmo'pi gacchati") == ["rāmaḥ | api | gacchati"]     # and it goes on


@needs_data
def test_the_scheme_of_a_line_is_told():
    def told(text, **options):
        return [(x["scheme"], x["guessed"]) for x in run(text, **options)["lines"]]
    assert told("The word dharma means law and karma is action") == [("slp1", True)]
    assert told("dharmakSetre") == [("hk", True)]
    assert told("dharmakSetre", scheme="hk") == [("hk", False)]
    assert told("rāmaḥ") == [("iast", False)] and told("रामः") == [("deva", False)]
    assert told("gacchati")[0][1] is False       # the same word in every romanisation


@needs_data
def test_no_warning_about_a_character_nobody_typed():
    (warning,) = run("Krishna")["warnings"]
    assert "0" not in warning and "ITRANS" in warning


@needs_data
def test_threads_take_turns():
    from concurrent.futures import ThreadPoolExecutor
    texts = ["rāmaḥ", "vanam", "gacchati", "tat tvam asi"] * 3
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(run, texts))
    assert [d["input"] for d in got] == texts and all(d["state"] == "ok" for d in got)
