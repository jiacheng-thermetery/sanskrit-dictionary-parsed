"""The engine's memory, and the disk tables that keep it low."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sktwords import paths
from sktwords.freq import DiskTable, Freq, open_table

ROOT = Path(__file__).resolve().parent.parent
needs_data = pytest.mark.skipif(not (paths.vidyut_dir() / "kosha" / "padas.fst").is_file(),
                                reason="vidyut data not installed")
needs_proc = pytest.mark.skipif(not Path("/proc/self/status").is_file(), reason="needs /proc")

# Measured: 313 MB, of which vidyut's kosha is 241. The ceiling is a quarter above.
CEILING_MB = 390


@needs_data
@needs_proc
def test_resident_memory_after_twenty_lines():
    from sktwords.engine import build_caches
    build_caches()              # what is measured is a normal run, not the first one
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "measure_memory.py"), "--json"],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    steps = json.loads(done.stdout)["steps"]
    assert steps[-1]["step"] == "twenty analyses"
    assert steps[-1]["rss"] < CEILING_MB, "\n".join(f"{s['step']}: {s['rss']} MB" for s in steps)


# --------------------------------------------------------------------------- #
# DiskTable
# --------------------------------------------------------------------------- #

ITEMS = {"ca": "1", "": "empty key", "rAma": "a\tb\nc", "ā": "ū", "none": "", **{
    f"k{i}": str(i) for i in range(500)}}


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.tsv"
    path.write_text("one", encoding="utf-8")
    return path


def test_table_answers_like_the_dict(tmp_path):
    data = DiskTable.pack(ITEMS, "sig", {"total": 3})
    (tmp_path / "t.tab").write_bytes(data)
    for table in (DiskTable(data, "sig"), DiskTable.open(tmp_path / "t.tab", "sig")):
        assert {k: table.get(k) for k in ITEMS} == ITEMS
        assert sorted(table) == sorted(ITEMS) and len(table) == len(ITEMS)
        assert table.meta == {"total": 3}
        for absent in ("c", "k", "k5000", "\ud800"):
            assert table.get(absent) is None and absent not in table
        assert table.get("k5000", "x") == "x" and "none" in table


def test_table_refuses_what_it_cannot_store():
    for items in ({"a\x01": "b"}, {"a": "\x00"}):
        with pytest.raises(ValueError):
            DiskTable.pack(items, "sig")


def test_table_is_rebuilt_when_missing_stale_or_damaged(tmp_path, source):
    built = []

    def build():
        built.append(source.read_text(encoding="utf-8"))
        return {"word": built[-1]}, {}

    def word():
        return open_table(tmp_path / "tables", "t", source, build).get("word")

    path = tmp_path / "tables" / "t.tab"
    assert word() == "one" and word() == "one"
    assert built == ["one"]                                 # the second time from the file
    good = path.read_bytes()
    for damaged in (b"", good[:20], good[:-1], b"x" + good[1:], good + b"x"):
        path.write_bytes(damaged)
        assert word() == "one" and path.read_bytes() == good
    assert len(built) == 6
    source.write_text("other", encoding="utf-8")
    assert word() == "other" and len(built) == 7
    path.unlink()
    assert word() == "other" and len(built) == 8
    assert [f.name for f in path.parent.iterdir()] == ["t.tab"]     # nothing left behind


def test_table_stays_in_memory_where_it_cannot_be_written(tmp_path, source):
    (tmp_path / "tables").write_text("a file, not a directory")
    table = open_table(tmp_path / "tables", "t", source, lambda: ({"a": "b"}, {}))
    assert table.in_memory and table.get("a") == "b"
    assert open_table(None, "t", source, lambda: ({"a": "b"}, {})).in_memory


def test_no_data_directory_is_created(tmp_path):
    freq = Freq(data_dir=tmp_path / "absent")
    assert freq.form_count("ca") > 1000
    assert not (tmp_path / "absent").exists()


def test_packaged_counts_are_those_of_the_source():
    import gzip
    freq = Freq()
    with gzip.open(paths.RESOURCES / "freq_form.tsv.gz", "rt", encoding="utf-8") as f:
        rows = [line.rstrip("\n").split("\t") for line in f][2:]
    counts = freq._forms().counts
    assert len(counts) == len(rows)
    assert all(counts.get(form) == int(n) for form, n in rows)


# --------------------------------------------------------------------------- #
# Caches
# --------------------------------------------------------------------------- #

@needs_data
def test_answers_do_not_depend_on_what_the_caches_hold(monkeypatch):
    from sktwords.engine import Engine
    from sktwords.render import render_json
    from sktwords.segment import Segmenter
    lines = ("Darmakzetre kurukzetre samavetA yuyutsavaH", "vAgarTAviva saMpfktO",
             "AryAvalokiteSvaro boDisattvaH", "Darmakzetre kurukzetre samavetA yuyutsavaH")

    def answers():
        engine = Engine()
        return [[render_json(r) for r in engine.analyze(x, scheme="slp1")] for x in lines]

    want = answers()
    monkeypatch.setattr(Segmenter, "CACHE_WORDS", 0)
    monkeypatch.setattr(Engine, "FILLED", 0)
    assert answers() == want


@needs_data
def test_stem_index_covers_every_kind_of_entry():
    from sktwords.morph import Morph
    morph = Morph()
    stems = morph.stems
    assert "mahA" in stems and "gata" in stems and "zzz" not in stems and "#1" not in stems
    assert stems.get("zzz") == [] and stems.get("#1") == []
    feminine = [e.pratipadika for e in stems.get("mahA") if hasattr(e, "pratipadika")]
    assert any(p.is_nyap for p in feminine)
    # a root entry read back is the entry the kosha gives
    entry = next(e for e in stems.get("gacCat") if hasattr(e, "dhatu_entry"))
    kosha = [e.pratipadika_entry.dhatu_entry for e in morph.kosha.get("gacCan")
             if hasattr(e, "pratipadika_entry") and hasattr(e.pratipadika_entry, "dhatu_entry")]
    assert entry.dhatu_entry in kosha
