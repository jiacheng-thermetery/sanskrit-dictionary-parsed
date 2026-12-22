"""Command line interface, called through `main(argv)`."""

from __future__ import annotations

import io
import json
import re

import pytest

from sktwords import __version__, cli, paths, setup_data
from sktwords.engine import Engine, SimpleSegmenter

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")

_ENGINE = {}


def _engine(data_dir=None):
    """One shared engine over the simple segmenter, so these tests do not need segment.py."""
    if "e" not in _ENGINE:
        e = Engine(data_dir)
        e._segmenter = SimpleSegmenter(e.morph)
        e.segmenter_name = "SimpleSegmenter"
        _ENGINE["e"] = e
    return _ENGINE["e"]


@pytest.fixture
def with_engine(monkeypatch):
    monkeypatch.setattr(cli, "_make_engine", _engine)


@pytest.fixture
def with_real_engine(monkeypatch):
    """The real segmenter (needed for compounds and sandhi)."""
    if "real" not in _ENGINE:
        _ENGINE["real"] = Engine()
    monkeypatch.setattr(cli, "_make_engine", lambda data_dir=None: _ENGINE["real"])


class TTY(io.StringIO):
    def isatty(self):
        return True


def stdin(monkeypatch, text, tty=False):
    s = TTY(text) if tty else io.StringIO(text)
    monkeypatch.setattr("sys.stdin", s)


# --- no data needed ---------------------------------------------------------- #


def test_version(capsys):
    assert cli.main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"skt {__version__}"


def test_missing_data_message_and_status(tmp_path, capsys):
    code = cli.main(["--data", str(tmp_path), "rAmaH"])
    err = capsys.readouterr().err
    assert code == 2
    assert "skt --setup" in err and str(tmp_path) in err
    assert "Traceback" not in err


def test_missing_data_with_piped_stdin(tmp_path, capsys, monkeypatch):
    stdin(monkeypatch, "rAmaH\n")
    assert cli.main(["--data", str(tmp_path)]) == 2
    assert "skt --setup" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["-k", "0", "x"], ["--width", "5", "x"], ["--script", "klingon"],
                                  ["--scheme", "nope"], ["--nonsense"]])
def test_usage_errors_are_status_2(argv, capsys):
    assert cli.main(argv) == 2
    assert capsys.readouterr().err


def test_setup_and_fetch_mw_call_setup_data(monkeypatch, tmp_path, capsys):
    calls = []
    monkeypatch.setattr(setup_data, "ensure_vidyut_data",
                        lambda d=None, **kw: calls.append(("vidyut", d)) or tmp_path / "vidyut")
    monkeypatch.setattr(setup_data, "fetch_mw",
                        lambda d=None, **kw: calls.append(("mw", d)) or tmp_path / "mw.sqlite")
    assert cli.main(["--setup", "--data", str(tmp_path)]) == 0
    assert cli.main(["--fetch-mw", "--data", str(tmp_path)]) == 0
    assert calls == [("vidyut", str(tmp_path)), ("mw", str(tmp_path))]
    out = capsys.readouterr().out
    assert "vidyut" in out and "mw.sqlite" in out


def test_setup_failure_is_reported_not_raised(monkeypatch, capsys):
    def boom(*a, **k):
        raise OSError("network is down")
    monkeypatch.setattr(setup_data, "ensure_vidyut_data", boom)
    assert cli.main(["--setup"]) == 1
    err = capsys.readouterr().err
    assert "network is down" in err and "Traceback" not in err


# --- with data --------------------------------------------------------------- #


@needs_data
def test_text_from_arguments(with_engine, capsys):
    assert cli.main(["rAmo", "gacCati"]) == 0
    cap = capsys.readouterr()
    lines = cap.out.splitlines()
    assert lines[0] == "rAmo gacCati" and lines[1] == "= rāmaḥ | gacchati"
    assert any(ln.startswith("gacchati") and "√gam 1P" in ln for ln in lines)
    assert "\x1b[" not in cap.out
    assert cap.err.count("warning") == 1        # the simple segmenter is announced once


@needs_data
def test_iast_and_devanagari_input_and_scheme(with_engine, capsys):
    assert cli.main(["rāmo", "gacchati"]) == 0
    first = capsys.readouterr().out.splitlines()
    assert first[0] == "rāmo gacchati" and first[1] == "= rāmaḥ | gacchati"
    assert cli.main(["रामो गच्छति", "--script", "deva"]) == 0
    assert capsys.readouterr().out.splitlines()[1] == "= रामः | गच्छति"
    assert cli.main(["--scheme", "slp1", "--script", "slp1", "rAmo gacCati"]) == 0
    assert capsys.readouterr().out.splitlines()[1] == "= rAmaH | gacCati"
    assert cli.main(["--scheme", "hk", "--script", "hk", "rAmo gacchati"]) == 0
    assert capsys.readouterr().out.splitlines()[1] == "= rAmaH | gacchati"


@needs_data
def test_stdin_lines(with_engine, capsys, monkeypatch):
    stdin(monkeypatch, "rAmo gacCati\n\n  tat satyam  \n")
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    assert "= rāmaḥ | gacchati" in out and "= tat | satyam" in out
    assert out.count("\n= ") == 2               # one analysis per non-blank line


@needs_data
def test_interactive_prompt(with_engine, capsys, monkeypatch):
    stdin(monkeypatch, "", tty=True)
    feed = iter(["tat satyam", "  "])

    def fake_input(prompt=""):
        try:
            return next(feed)
        except StopIteration:
            raise EOFError
    monkeypatch.setattr("builtins.input", fake_input)
    assert cli.main([]) == 0
    assert "= tat | satyam" in capsys.readouterr().out


@needs_data
def test_empty_input_is_status_1(with_engine, capsys, monkeypatch):
    stdin(monkeypatch, "\n\n")
    assert cli.main([]) == 1
    assert "no Sanskrit" in capsys.readouterr().err
    assert cli.main(["12 34 ."]) == 1


@needs_data
def test_json_output(with_engine, capsys):
    assert cli.main(["--json", "rAmo gacCati", "--script", "deva"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert isinstance(data, list) and len(data) == 1
    d = data[0]
    assert d["schema"] == "sktwords.result/1" and d["script"] == "deva"
    toks = d["segmentations"][0]["tokens"]
    assert [t["pada"]["slp1"] for t in toks] == ["rAmas", "gacCati"]
    assert toks[0]["pada"]["text"] == "रामः"
    assert toks[1]["analyses"][0]["glosses"]


@needs_data
def test_json_two_sentences(with_engine, capsys):
    assert cli.main(["--json", "rAmo gacCati | tat satyam |"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [d["input"] for d in data] == ["rAmo gacCati", "tat satyam"]


@needs_data
def test_brief_all_and_sanskrit_labels(with_engine, capsys):
    assert cli.main(["--brief", "rAmo gacCati"]) == 0
    brief = capsys.readouterr().out.splitlines()
    body = [ln for ln in brief[3:] if ln]
    assert len(body) == 2 and body[1].startswith("gacchati")
    assert cli.main(["--sanskrit-labels", "gacCati"]) == 0
    assert "prathama-puruṣa" in capsys.readouterr().out
    assert cli.main(["gacCati"]) == 0
    short = capsys.readouterr().out
    assert cli.main(["--all", "gacCati"]) == 0
    full = capsys.readouterr().out
    assert short.count("\nor ") <= 2 and full.count("\nor ") >= short.count("\nor ")


@needs_data
def test_width_wraps(with_engine, capsys):
    assert cli.main(["rAmo gacCati"]) == 0
    plain = capsys.readouterr().out.splitlines()
    assert cli.main(["--width", "50", "rAmo gacCati"]) == 0
    wrapped = capsys.readouterr().out.splitlines()
    assert len(wrapped) > len(plain)
    assert max(len(ln) for ln in wrapped) < max(len(ln) for ln in plain)
    assert all(ln == ln.rstrip() for ln in wrapped)


@needs_data
def test_color_only_on_a_terminal_and_never_with_no_color(with_engine, capsys, monkeypatch):
    out = TTY()
    monkeypatch.setattr("sys.stdout", out)
    assert cli.main(["tat satyam"]) == 0
    assert "\x1b[" in out.getvalue()
    out2 = TTY()
    monkeypatch.setattr("sys.stdout", out2)
    assert cli.main(["--no-color", "tat satyam"]) == 0
    assert "\x1b[" not in out2.getvalue()
    out3 = TTY()
    monkeypatch.setattr("sys.stdout", out3)
    monkeypatch.setenv("NO_COLOR", "1")
    assert cli.main(["tat satyam"]) == 0
    assert "\x1b[" not in out3.getvalue()


@needs_data
def test_runtime_failure_is_a_message(monkeypatch, capsys):
    class Broken:
        segmenter_name = "x"

        def analyze(self, *a, **k):
            raise RuntimeError("boom")
    monkeypatch.setattr(cli, "_make_engine", lambda d: Broken())
    assert cli.main(["rAmaH"]) == 1
    err = capsys.readouterr().err
    assert "boom" in err and "Traceback" not in err


@needs_data
def test_all_shows_readings_the_default_hides(with_real_engine, capsys):
    line = "karmaṇy evādhikāras te mā"
    assert cli.main([line]) == 0
    short = capsys.readouterr().out
    assert cli.main(["--all", line]) == 0
    full = capsys.readouterr().out
    assert "less likely reading" in short and "--all shows them" in short
    assert "less likely reading" not in full
    assert full.count("\nor ") > short.count("\nor ")
    # the JSON keeps every reading either way
    assert cli.main(["--json", line]) == 0
    data = json.loads(capsys.readouterr().out)
    assert max(len(t["analyses"]) for t in data[0]["segmentations"][0]["tokens"]) > 3


@needs_data
def test_lexicalised_compound_members_in_the_output(with_real_engine, capsys):
    assert cli.main(["--no-color", "avalokiteśvaro bodhisattvaḥ"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"avalokita\s+member\s+look at", out)
    assert '<- ava-√lok "look at" + -ita (past passive participle)' in out
    assert re.search(r"īśvara\s+member\s+lord", out)
    assert "means  name of a Bodhisattva" in out


# --- README ------------------------------------------------------------------ #


def _readme():
    from pathlib import Path
    return (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")


def test_readme_documents_every_option_and_scheme():
    text = _readme()
    for action in cli._parser()._actions:
        for flag in action.option_strings:
            if flag.startswith("--") and flag != "--help":
                assert f"`{flag}" in text, flag
    for scheme in cli.SCHEMES:
        assert f"`{scheme}`" in text, scheme
    for script in cli.SCRIPTS:
        assert f"`{script}`" in text


def test_readme_sections_and_the_held_out_figures():
    text = _readme()
    for heading in ("## Sample output", "## Install", "## Usage", "## How it works",
                    "## Accuracy", "### Held-out test", "## Limitations",
                    "## Data sources and licences", "## Development"):
        assert heading in text, heading
    after = text.split("### Held-out test", 1)[1].split("\n## ", 1)[0]
    assert "measured once" in after and "strict word F1" in after
    assert "pip install -e ." in text and "skt --setup" in text and "skt --fetch-mw" in text
    assert "THIRD_PARTY.md" in text and "Hellwig" in text
    assert "dharmo rakṣati rakṣitaḥ" in text


def test_readme_has_no_emoji():
    assert all(ord(ch) < 0x2600 for ch in _readme())


@pytest.mark.parametrize("typed, divided", [
    ("rāmo’pi vanaṃ gacchati", "= rāmaḥ | api | vanam | gacchati"),
    ("“ahiṃsā paramo dharmaḥ”", "= ahiṃsā | paramaḥ | dharmaḥ"),
    ("dharmakṣetre – kurukṣetre", "= dharma-kṣetre | kurukṣetre"),
    ("so’ham asmi", "= saḥ | aham | asmi"),
])
def test_typographic_marks_do_not_hide_the_script(with_real_engine, capsys, typed, divided):
    # a curly apostrophe is an avagraha; quotation marks and dashes are no letters
    assert cli.main(["--brief", typed]) == 0
    assert capsys.readouterr().out.splitlines()[1] == divided


def test_plain_input_reaches_the_engine_untouched(with_engine, capsys, monkeypatch):
    seen = []
    engine = cli._make_engine(None)
    analyze = engine.analyze
    monkeypatch.setattr(engine, "analyze", lambda text, **kw: seen.append((text, kw)) or analyze(text, **kw))
    monkeypatch.setattr(cli, "_make_engine", lambda data=None: engine)
    assert cli.main(["so 'ham", "rAmo gacCati"]) == 0
    assert seen == [("so 'ham rAmo gacCati", {"scheme": None, "k": seen[0][1]["k"]})]
