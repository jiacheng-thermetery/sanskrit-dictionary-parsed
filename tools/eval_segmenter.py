#!/usr/bin/env python
"""Run the Segmenter over an evaluation file and print its scores.

    python tools/eval_segmenter.py [--file eval/dcs_dev.jsonl] [--limit N]
                                   [--errors N] [--genre G] [--k K]

Prints strict and lenient precision / recall / F1, lemma accuracy, the share
of lines exactly right, the same per genre, and the average and worst time
per line. evalkit does not compare the compound flags of words whose forms
match, so more figures are printed: ``cpd-flag`` is the share of strictly
matched words (aligned as evalkit aligns them) whose compound_with_next agrees
with the gold, ``flag-exact`` the share of lines that are lenient-exact
and have no such disagreement, and on the first line ``flags: F1 / exact``
the strict F1 and the share of lines exactly right when a word must also have
the gold's compound flag (``evalkit.score_line(..., flags=True)``). ``--errors N`` prints the N worst lines with gold and prediction
side by side. The first line is analysed once before timing starts
(warm-up); conventions of the scores are in eval/README.md.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sktwords.evalkit import _lcs, aggregate, iter_eval, normalize_form, score_line

# Citation prefix (as DCS writes it in the "text" field) -> genre of eval/README.md.
GENRE_PREFIXES = {
    "epic": ("MBh", "Rām"),
    "kavya": ("BCar", "SaundĀ", "Kir", "KumSaṃ", "Megh", "ṚtuS", "AmarŚ", "ŚTr", "GīG",
              "BhallŚ", "Caurap", "Āsapt", "Haṃsadūta", "KokSam", "HaṃsaS", "SūryaŚ",
              "MukMā", "Bhramar"),
    "shastra": ("ManuS", "YāSmṛ", "NāSmṛ", "ViSmṛ", "ArthaŚ", "KāSū", "YS", "SāṃKār",
                "SKBh", "TarkaS", "NyāSū", "VaiSū", "KāvĀ", "KāvyAl", "NāṭŚ", "Car",
                "Su", "AHS", "HYP", "SūrSi"),
    "narrative": ("Hit", "TAkhy", "ŚukaS", "Śusa", "VetPV", "Vet", "DKCar"),
}


def genre_of(citation: str) -> str:
    head = citation.split(",")[0].strip()
    best, blen = "other", 0
    for genre, prefixes in GENRE_PREFIXES.items():
        for p in prefixes:
            if head.startswith(p) and len(p) > blen:
                best, blen = genre, len(p)
    return best


def prediction(seg) -> list[tuple]:
    """Items for evalkit.score_line from one Segmentation."""
    out = []
    for tok in seg.tokens:
        if tok.analyses:
            a = tok.analyses[0]
            keys = tuple(k for k in (a.lemma, a.stem, a.root) if k)
        else:
            keys = ()                  # an unknown stretch has no lemma
        out.append((tok.pada, keys, tok.compound_with_next))
    return out


def flag_errors(pred: list[tuple], gold) -> tuple[int, int]:
    """(matched words, of them with a compound flag unlike the gold's)."""
    gf = [normalize_form(g.form) for g in gold]
    pf = [normalize_form(p[0]) for p in pred]
    pairs = _lcs(gf, pf)
    return len(pairs), sum(1 for i, j in pairs if bool(gold[i].cpd) != bool(pred[j][2]))


def fmt_flags(rows: list[tuple]) -> str:
    """rows: (matched, flag errors, lenient-exact) per line."""
    matched = sum(r[0] for r in rows)
    bad = sum(r[1] for r in rows)
    flag_exact = sum(1 for r in rows if r[2] and not r[1])
    return (f"cpd-flag {1 - bad / matched if matched else 0:.4f} ({bad} wrong of {matched}) | "
            f"flag-exact {flag_exact / len(rows) if rows else 0:.4f}")


def fmt(agg: dict) -> str:
    return (f"strict P {agg['precision']:.4f} R {agg['recall']:.4f} F1 {agg['f1']:.4f} | "
            f"lenient P {agg['lenient_precision']:.4f} R {agg['lenient_recall']:.4f} "
            f"F1 {agg['lenient_f1']:.4f} | lemma {agg['lemma_accuracy']:.4f} | "
            f"exact {agg['sentence_exact']:.4f} lenient-exact {agg['lenient_sentence_exact']:.4f} "
            f"| lines {agg['lines']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--file", default=str(ROOT / "eval" / "dcs_dev.jsonl"))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--errors", type=int, default=0)
    ap.add_argument("--genre", default=None, help="epic | kavya | shastra | narrative")
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--every", type=int, default=1, help="take every N-th line")
    args = ap.parse_args(argv)

    from sktwords.segment import Segmenter

    seg = Segmenter()
    lines = [ln for ln in iter_eval(args.file)
             if args.genre is None or genre_of(ln.text) == args.genre]
    lines = lines[::args.every]
    if args.limit is not None:
        lines = lines[:args.limit]
    if not lines:
        print("no lines")
        return 1
    seg.segment(lines[0].surface, k=args.k)          # warm-up

    scores, by_genre, times, records, flagged = [], defaultdict(list), [], [], []
    flags, flags_genre = [], defaultdict(list)
    for ln in lines:
        t0 = time.perf_counter()
        segs = seg.segment(ln.surface, k=args.k)
        dt = time.perf_counter() - t0
        times.append((dt, ln.id, len(ln.surface)))
        pred = prediction(segs[0]) if segs else []
        sc = score_line(pred, ln.gold)
        scores.append(sc)
        flagged.append(score_line(pred, ln.gold, flags=True))
        by_genre[genre_of(ln.text)].append(sc)
        row = (*flag_errors(pred, ln.gold), sc.exact_lenient)
        flags.append(row)
        flags_genre[genre_of(ln.text)].append(row)
        if args.errors:
            records.append((sc, ln, pred))

    fl = aggregate(flagged, flags=True)
    print("all      ", fmt(aggregate(scores)), "|", fmt_flags(flags),
          f"| flags: F1 {fl['f1']:.4f} exact {fl['sentence_exact']:.4f}")
    for g in sorted(by_genre):
        print(f"{g:9}", fmt(aggregate(by_genre[g])), "|", fmt_flags(flags_genre[g]))
    tot = sum(t for t, _, _ in times)
    worst = max(times)
    short = [t for t, _, n in times if n <= 50]
    short_avg = f"{1000 * sum(short) / len(short):.1f} ms average" if short else "none"
    print(f"time: {1000 * tot / len(times):.1f} ms/line average, worst {1000 * worst[0]:.0f} ms "
          f"({worst[1]}, {worst[2]} chars); lines <= 50 chars ({len(short)}): {short_avg}")

    if args.errors:
        records.sort(key=lambda r: (r[0].gold_ok - r[0].n_gold + r[0].pred_ok - r[0].n_pred,
                                    r[1].id))
        for sc, ln, pred in records[:args.errors]:
            if sc.exact_lenient:
                break
            print()
            print(f"{ln.id} [{ln.text}] gold_ok {sc.gold_ok}/{sc.n_gold} pred_ok {sc.pred_ok}/{sc.n_pred}")
            print("  text:", ln.surface)
            print("  gold:", " ".join(g.form + ("-" if g.cpd else "") + f"({g.lemma})"
                                      for g in ln.gold))
            print("  pred:", " ".join(p + ("-" if c else "") + f"({k[0] if k else ''})"
                                      for p, k, c in pred))
    return 0


if __name__ == "__main__":
    sys.exit(main())
