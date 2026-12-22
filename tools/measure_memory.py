#!/usr/bin/env python
"""Resident memory of the engine after each loading step.

    python tools/measure_memory.py [--data DIR] [--heap] [--json]

Loads the parts of the engine one after the other in this process and prints,
after each, the resident memory (VmRSS), how much of it is anonymous (heap: the
system cannot drop it) and how much is backed by files (mapped pages it can
drop and read again), and the seconds the step took. Then it analyses one line
and twenty varied lines. The last line is the peak (VmHWM).

``--heap`` runs the same steps under tracemalloc, in a second process because
tracing itself takes memory, and prints how much of the Python heap each module
holds at the end. What tracemalloc does not see is memory of vidyut (Rust) and
of the C libraries. ``--json`` prints one JSON object instead of tables.

Reads /proc, so it runs on Linux and Android only.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Epic verse, prose, philosophy, long compounds, sandhi of every kind (SLP1).
LINES = (
    "Darmakzetre kurukzetre samavetA yuyutsavaH",
    "mAmakAH pARqavAScEva kimakurvata saMjaya",
    "dfzwvA tu pARqavAnIkaM vyUQaM duryoDanastadA",
    "AcAryamupasaMgamya rAjA vacanamabravIt",
    "karmaRyevADikAraste mA Palezu kadAcana",
    "vAsAMsi jIrRAni yaTA vihAya navAni gfhRAti naro 'parARi",
    "yogaScittavfttiniroDaH",
    "tadA drazwuH svarUpe 'vasTAnam",
    "AryAvalokiteSvaro boDisattvo gamBIrAM prajYApAramitAcaryAM caramARo vyavalokayati sma",
    "rUpaM SUnyatA SUnyatEva rUpam",
    "asti godAvarItIre viSAlaH SAlmalItaruH",
    "tatra nAnAdigdeSAdAgatya rAtrO pakziRo nivasanti",
    "vAgarTAviva saMpfktO vAgarTapratipattaye",
    "jagataH pitarO vande pArvatIparameSvarO",
    "kaScitkAntAvirahaguruRA svADikArAtpramattaH",
    "vidyA dadAti vinayaM vinayAdyAti pAtratAm",
    "tapaHsvADyAyanirataM tapasvI vAgvidAM varam",
    "nAradaM paripapracCa vAlmIkirmunipuMgavam",
    "sa hovAca na vA are patyuH kAmAya patiH priyo Bavati",
    "uttizWata jAgrata prApya varAnniboData",
)


def status() -> dict[str, float]:
    """Figures of /proc/self/status in MB (2**20 bytes)."""
    out = {}
    for line in Path("/proc/self/status").read_text().splitlines():
        name, _, value = line.partition(":")
        if name in ("VmRSS", "VmHWM", "RssAnon", "RssFile"):
            out[name] = int(value.split()[0]) / 1024
    return out


def measure(data=None, heap: bool = False) -> dict:
    """Load the engine step by step in this process; returns the figures."""
    if heap:
        import tracemalloc
        tracemalloc.start()
    steps = []

    def step(name: str, action) -> None:
        start = time.perf_counter()
        action()
        seconds = time.perf_counter() - start
        now = status()
        steps.append({"step": name, "rss": round(now["VmRSS"], 1),
                      "anon": round(now["RssAnon"], 1), "file": round(now["RssFile"], 1),
                      "seconds": round(seconds, 3)})

    state = {}

    def imports():
        from sktwords import freq, lexicon, morph, render, segment  # noqa: F401
        from sktwords.engine import Engine
        state["engine"] = Engine(data)

    def lexicon_tables():
        lexicon = state["engine"].lexicon
        lexicon.lookup("ca")
        lexicon.root_gloss("gam", 1, ("A",))

    def stem_cache():
        morph = state["engine"].morph
        morph.supplement
        morph.lexicalised

    def lines(some):
        for line in some:
            state["engine"].analyze(line, scheme="slp1")

    step("python", lambda: None)
    step("import", imports)
    step("Kosha", lambda: state["engine"].morph.kosha)
    step("stem cache", stem_cache)
    step("Lexicon tables", lexicon_tables)
    step("Freq tables", lambda: state["engine"].freq.load())
    step("reading table", lambda: state["engine"].freq.reading_counts("te"))
    step("first analysis", lambda: lines(LINES[:1]))
    step("twenty analyses", lambda: lines(LINES))
    result = {"steps": steps, "peak": round(status()["VmHWM"], 1),
              "load_seconds": round(sum(s["seconds"] for s in steps[:-1]), 3)}
    if heap:
        by_file: dict[str, int] = {}
        for stat in tracemalloc.take_snapshot().statistics("filename"):
            name = stat.traceback[0].filename
            for base in (str(ROOT) + "/", sys.prefix + "/", sys.base_prefix + "/"):
                name = name.removeprefix(base)
            by_file[name] = by_file.get(name, 0) + stat.size
        result["heap"] = {k: round(v / 2 ** 20, 1) for k, v in
                          sorted(by_file.items(), key=lambda kv: -kv[1]) if v >= 100_000}
        result["heap_total"] = round(tracemalloc.get_traced_memory()[0] / 2 ** 20, 1)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", help="data directory (default: as skt finds it)")
    parser.add_argument("--heap", action="store_true", help="also the Python heap per module")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--traced", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    result = measure(args.data, heap=args.traced)
    if args.heap and not args.traced:
        command = [sys.executable, str(Path(__file__).resolve()), "--traced", "--json"]
        if args.data:
            command += ["--data", args.data]
        done = subprocess.run(command, check=True, capture_output=True, text=True)
        traced = json.loads(done.stdout)
        result["heap"], result["heap_total"] = traced["heap"], traced["heap_total"]
    if args.json:
        print(json.dumps(result))
        return 0
    print(f"{'step':<18}{'RSS MB':>9}{'change':>9}{'heap MB':>9}{'files MB':>10}{'seconds':>9}")
    before = 0.0
    for s in result["steps"]:
        print(f"{s['step']:<18}{s['rss']:>9.1f}{s['rss'] - before:>+9.1f}{s['anon']:>9.1f}"
              f"{s['file']:>10.1f}{s['seconds']:>9.3f}")
        before = s["rss"]
    print(f"peak {result['peak']:.1f} MB; everything up to the first analysis "
          f"{result['load_seconds']:.2f} s")
    if "heap" in result:
        print(f"\nPython heap after the last step: {result['heap_total']:.1f} MB")
        for name, size in result["heap"].items():
            print(f"{size:>9.1f}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
