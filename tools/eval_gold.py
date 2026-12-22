#!/usr/bin/env python
"""Score the engine against the two acceptance texts (tests/fixtures/*.tsv).

    python tools/eval_gold.py [--file NAME] [--verbose] [--json OUT]

For every gold line the engine is run on the printed (IAST) text exactly as a
user would paste it, and the best segmentation is scored in four ways.

1. Division.  A gold word is right when the predicted tokens that cover it
   are a division of that word at a subset of its marked member boundaries:
   each predicted token equals the sandhi-join of one or more consecutive
   members, and no token straddles a word boundary.  The alignment of tokens
   to gold words is found by dynamic programming (most words right).
2. Lemma.  For a word divided acceptably, the first reading of each predicted
   token must name an accepted lemma (lemma, stem or root compared after
   evalkit.normalize_lemma); also reported: the right lemma among any reading.
   A token covering several members accepts the lemma of the last member or
   of the whole (members joined by sandhi, as a stem).
3. Chinese cross-check (Heart Sutra): each term must be found as lemma, stem
   or root of a token, in the first reading and in any reading; terms of one
   [ ... ] run must be found at increasing token positions.  This is the
   token-level figure.  A second figure also accepts a term when one of the
   ``member`` morphemes of the token's reading (a compound the dictionary lists
   whole, shown as its members by the engine) has a lemma equal to one of the
   term's alternatives.  A match is at (token index, member index): -1 for the
   token's own lemma / stem / root, 0, 1, ... for the members, and an ordered
   run needs strictly increasing positions, so one unsplit compound can satisfy
   two terms in order.  Both figures are reported side by side.
4. Gloss coverage: tokens whose first reading has a gloss / a morpheme
   breakdown.

Nothing here tunes the engine; it measures.  ``score_line`` and
``score_terms`` take plain tokens, so they can be tested with fake results.
"""

from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from sktwords.evalkit import join_all, normalize_form, normalize_lemma  # noqa: E402
from sktwords.translit import from_slp1, to_slp1  # noqa: E402

FIXTURES = ("bg_1_1-20.tsv", "heart_sutra.tsv")


# --------------------------------------------------------------------------- #
# display helpers
# --------------------------------------------------------------------------- #

def _disp(pada: str) -> str:
    """SLP1 pada in IAST, final s/r shown as visarga."""
    p = pada
    if len(p) > 1 and p[-1] in "sr":
        p = p[:-1] + "H"
    return from_slp1(p, "iast")


def gold_padaccheda(line) -> str:
    return " ".join("-".join(_disp(m.form) for m in w.members) for w in line.words)


def pred_padaccheda(tokens) -> str:
    out = []
    for i, t in enumerate(tokens):
        out.append(_disp(t.pada))
        if i + 1 < len(tokens):
            out.append("-" if t.compound_with_next else " ")
    return "".join(out)


# --------------------------------------------------------------------------- #
# division
# --------------------------------------------------------------------------- #

def _forms_key(forms) -> frozenset:
    return frozenset(join_all(list(forms)))


def _partitions(n_members: int, n_tokens: int):
    """All ways to cut members 0..n-1 into n_tokens consecutive blocks."""
    for cuts in itertools.combinations(range(1, n_members), n_tokens - 1):
        bounds = (0, *cuts, n_members)
        yield [(bounds[i], bounds[i + 1]) for i in range(n_tokens)]


def _match_word(word, toks):
    """Blocks [(a, b)] if ``toks`` divide ``word`` acceptably, else None."""
    members = word.members
    if not 1 <= len(toks) <= len(members):
        return None
    keys = [normalize_form(t.pada) for t in toks]
    for blocks in _partitions(len(members), len(toks)):
        if all(k in _forms_key(m.form for m in members[a:b]) for k, (a, b) in zip(keys, blocks)):
            return blocks
    return None


@dataclass
class WordResult:
    gold: str                       # IAST padaccheda of the word
    ok: bool = False
    tokens: list = field(default_factory=list)    # predicted tokens covering it (when ok)
    blocks: list = field(default_factory=list)    # member ranges per token (when ok)
    flag_ok: bool = True            # compound_with_next consistent with the division


def align(words, tokens):
    """Best alignment of predicted tokens to gold words.

    Returns (matches, n_right) with matches[i] = (j, n, blocks) or None.
    """
    W, T = len(words), len(tokens)
    cache: dict = {}

    def m(i, j, n):
        k = (i, j, n)
        if k not in cache:
            cache[k] = _match_word(words[i], tokens[j:j + n])
        return cache[k]

    best = [[0] * (T + 1) for _ in range(W + 1)]
    choice = [[None] * (T + 1) for _ in range(W + 1)]
    for i in range(W - 1, -1, -1):
        for j in range(T, -1, -1):
            opts = [(best[i + 1][j], 0, ("skipw",))]
            if j < T:
                opts.append((best[i][j + 1], -1, ("skipt",)))
                for n in range(1, min(len(words[i].members), T - j) + 1):
                    b = m(i, j, n)
                    if b is not None:
                        opts.append((best[i + 1][j + n] + 1, 1, ("match", n, b)))
            # most words right; on ties prefer matching, then skipping a word
            sc, _, ch = max(opts, key=lambda o: (o[0], o[1]))
            best[i][j], choice[i][j] = sc, ch
    matches = [None] * W
    i = j = 0
    while i < W:
        ch = choice[i][j]
        if ch[0] == "skipw":
            i += 1
        elif ch[0] == "skipt":
            j += 1
        else:
            matches[i] = (j, ch[1], ch[2])
            i += 1
            j += ch[1]
    return matches, best[0][0]


# --------------------------------------------------------------------------- #
# lemma
# --------------------------------------------------------------------------- #

def _variants(s: str):
    yield s
    if s.endswith("H"):
        yield s[:-1] + "s"
        yield s[:-1] + "r"


def _accepted_lemmas(members, a, b) -> set:
    """Normalized lemma keys accepted for a token covering members[a:b]."""
    keys = {normalize_lemma(x) for x in members[b - 1].lemmas}
    if b - a > 1:
        combos = itertools.islice(itertools.product(*[m.lemmas for m in members[a:b]]), 24)
        for combo in combos:
            for j in join_all(list(combo)):
                keys.update(normalize_lemma(v) for v in _variants(j))
    return {k for k in keys if k}


def _reading_keys(a) -> set:
    return {normalize_lemma(x) for x in (a.lemma, a.stem, a.root) if x}


@dataclass
class TokenLemma:
    surface: str
    pada: str
    accepted: set
    first_ok: bool
    any_ok: bool
    first_keys: set
    n_analyses: int


def lemma_results(word, tokens, blocks) -> list[TokenLemma]:
    out = []
    for t, (a, b) in zip(tokens, blocks):
        acc = _accepted_lemmas(word.members, a, b)
        first = _reading_keys(t.analyses[0]) if t.analyses else set()
        anyk = set().union(*[_reading_keys(x) for x in t.analyses]) if t.analyses else set()
        out.append(TokenLemma(t.surface, t.pada, acc, bool(first & acc), bool(anyk & acc),
                              first, len(t.analyses)))
    return out


# --------------------------------------------------------------------------- #
# whole line
# --------------------------------------------------------------------------- #

@dataclass
class LineScore:
    id: str
    gold: str
    pred: str
    words: list = field(default_factory=list)       # WordResult
    lemmas: list = field(default_factory=list)      # TokenLemma, for tokens of right words
    n_tokens: int = 0
    gloss_tokens: int = 0
    morph_tokens: int = 0
    flag_errors: int = 0
    exact: bool = False   # every word right and every token used

    @property
    def n_words(self):
        return len(self.words)

    @property
    def n_right(self):
        return sum(w.ok for w in self.words)



def score_line(line, tokens) -> LineScore:
    """Score one gold line (goldfmt.GoldLine) against a list of predicted tokens."""
    matches, _ = align(line.words, tokens)
    ls = LineScore(line.id, gold_padaccheda(line), pred_padaccheda(tokens), n_tokens=len(tokens))
    for w, mt in zip(line.words, matches):
        wr = WordResult("-".join(_disp(m.form) for m in w.members))
        if mt is not None:
            j, n, blocks = mt
            toks = tokens[j:j + n]
            wr.ok, wr.tokens, wr.blocks = True, toks, blocks
            wr.flag_ok = all(t.compound_with_next == (k + 1 < n) for k, t in enumerate(toks))
            ls.flag_errors += not wr.flag_ok
            ls.lemmas.extend(lemma_results(w, toks, blocks))
        ls.words.append(wr)
    # an unmatched gold word is also wrong when extra tokens remain, which the
    # exact flag accounts for: every predicted token must be used by a right word
    used = sum(len(w.tokens) for w in ls.words)
    ls.exact = ls.n_right == ls.n_words and used == len(tokens)
    for t in tokens:
        a = t.analyses[0] if t.analyses else None
        ls.gloss_tokens += bool(a and a.glosses)
        ls.morph_tokens += bool(a and a.morphemes)
    return ls


# --------------------------------------------------------------------------- #
# Chinese cross-check
# --------------------------------------------------------------------------- #

@dataclass
class TermResult:
    zh: str
    lemmas: tuple
    group: int | None
    first_pos: int | None     # token index of the first match, first reading
    any_pos: int | None
    m_first: tuple | None = None   # (token index, member index), members counted, first reading
    m_any: tuple | None = None


@dataclass
class TermScore:
    terms: list
    groups_first_ok: dict     # group -> bool (all found at increasing positions)
    groups_any_ok: dict
    groups_m_first_ok: dict = field(default_factory=dict)   # the same with member morphemes
    groups_m_any_ok: dict = field(default_factory=dict)


def _find(tokens, wanted, start, first_only):
    for k in range(start, len(tokens)):
        t = tokens[k]
        reads = t.analyses[:1] if first_only else t.analyses
        for a in reads:
            if _reading_keys(a) & wanted:
                return k
    return None


def member_keys(a) -> list:
    """Normalized lemma of each ``member`` morpheme of a reading, in order (None for a
    member whose label is not a plain dictionary form)."""
    out = []
    for m in a.morphemes:
        if m.kind != "member":
            continue
        lab = (m.label or "").strip()
        out.append(normalize_lemma(to_slp1(lab, "iast")) if lab and " " not in lab else None)
    return out


def _find_pos(tokens, wanted, after, first_only):
    """Smallest position (token index, member index) greater than ``after`` where a reading
    has a lemma / stem / root in ``wanted`` (member -1) or a member morpheme with a lemma in it."""
    best = None
    for k, t in enumerate(tokens):
        if after is not None and k < after[0]:
            continue
        reads = t.analyses[:1] if first_only else t.analyses
        for a in reads:
            cands = []
            if _reading_keys(a) & wanted:
                cands.append((k, -1))
            cands += [(k, i) for i, key in enumerate(member_keys(a)) if key in wanted]
            for pos in cands:
                if (after is None or pos > after) and (best is None or pos < best):
                    best = pos
        if best is not None and best[0] == k:
            break
    return best


def score_terms(terms, tokens) -> TermScore:
    res = []
    for term in terms:
        wanted = {normalize_lemma(x) for x in term.lemmas}
        res.append(TermResult(term.zh, term.lemmas, term.group,
                              _find(tokens, wanted, 0, True), _find(tokens, wanted, 0, False),
                              _find_pos(tokens, wanted, None, True),
                              _find_pos(tokens, wanted, None, False)))
    # Order is judged among the terms that were found at all (missing terms
    # are reported separately): they must be matched at increasing positions.
    gf, ga, gmf, gma = {}, {}, {}, {}
    for g in sorted({t.group for t in terms if t.group is not None}):
        for first_only, members, dest in ((True, False, gf), (False, False, ga),
                                          (True, True, gmf), (False, True, gma)):
            pos, ok = (None if members else -1), True
            for term, r in zip(terms, res):
                if term.group != g:
                    continue
                seen = (r.m_first if first_only else r.m_any) if members else \
                    (r.first_pos if first_only else r.any_pos)
                if seen is None:
                    continue
                wanted = {normalize_lemma(x) for x in term.lemmas}
                if members:
                    k = _find_pos(tokens, wanted, pos, first_only)
                else:
                    k = _find(tokens, wanted, pos + 1, first_only)
                if k is None:
                    ok = False
                    break
                pos = k
            dest[g] = ok
    return TermScore(res, gf, ga, gmf, gma)


# --------------------------------------------------------------------------- #
# running
# --------------------------------------------------------------------------- #

def best_tokens(results):
    toks = []
    for r in results:
        if r.segmentations:
            toks.extend(r.segmentations[0].tokens)
    return toks


def run_file(name, engine, verbose=False, out=print):
    import goldfmt
    from sktwords.render import render_text

    lines = goldfmt.load(name)
    rows = []
    for line in lines:
        results = engine.analyze(line.text)
        toks = best_tokens(results)
        ls = score_line(line, toks)
        ts = score_terms(line.terms, toks) if line.terms else None
        rows.append((line, ls, ts, results))
    return rows


def totals(rows) -> dict:
    t = dict(lines=len(rows), exact=0, words=0, right=0, tokens=0, gloss=0, morph=0,
             lem_n=0, lem_first=0, lem_any=0, flag_errors=0,
             terms=0, t_first=0, t_any=0, groups=0, g_first=0, g_any=0,
             tm_first=0, tm_any=0, gm_first=0, gm_any=0)
    for line, ls, ts, _ in rows:
        t["exact"] += ls.exact
        t["words"] += ls.n_words
        t["right"] += ls.n_right
        t["tokens"] += ls.n_tokens
        t["gloss"] += ls.gloss_tokens
        t["morph"] += ls.morph_tokens
        t["flag_errors"] += ls.flag_errors
        t["lem_n"] += len(ls.lemmas)
        t["lem_first"] += sum(x.first_ok for x in ls.lemmas)
        t["lem_any"] += sum(x.any_ok for x in ls.lemmas)
        if ts:
            t["terms"] += len(ts.terms)
            t["t_first"] += sum(x.first_pos is not None for x in ts.terms)
            t["t_any"] += sum(x.any_pos is not None for x in ts.terms)
            t["groups"] += len(ts.groups_first_ok)
            t["g_first"] += sum(ts.groups_first_ok.values())
            t["g_any"] += sum(ts.groups_any_ok.values())
            t["tm_first"] += sum(x.m_first is not None for x in ts.terms)
            t["tm_any"] += sum(x.m_any is not None for x in ts.terms)
            t["gm_first"] += sum(ts.groups_m_first_ok.values())
            t["gm_any"] += sum(ts.groups_m_any_ok.values())
    return t


def _pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "n/a"


def format_report(name, rows, verbose=False) -> str:
    from sktwords.render import render_text

    L = [f"=== {name} ==="]
    for line, ls, ts, results in rows:
        mark = "OK " if ls.exact else "BAD"
        L.append(f"{line.id}  [{mark}] words {ls.n_right}/{ls.n_words}")
        L.append(f"    gold: {ls.gold}")
        L.append(f"    pred: {ls.pred}")
        wrong = [w.gold for w in ls.words if not w.ok]
        if wrong:
            L.append(f"    wrong words: {' | '.join(wrong)}")
        bad = [x for x in ls.lemmas if not x.first_ok]
        for x in bad:
            acc = ",".join(sorted(x.accepted))
            L.append(f"    lemma: {_disp(x.pada)}  first={','.join(sorted(x.first_keys)) or '-'}"
                     f"  gold={acc}  any-reading={'yes' if x.any_ok else 'NO'}")
        for w in ls.words:
            if w.ok and not w.flag_ok:
                L.append(f"    compound flag inconsistent: {w.gold}")
        if ts:
            miss1 = [x.zh for x in ts.terms if x.first_pos is None]
            missA = [x.zh for x in ts.terms if x.any_pos is None]
            ordbad = [g for g, ok in ts.groups_first_ok.items() if not ok]
            ordbadA = [g for g, ok in ts.groups_any_ok.items() if not ok]
            L.append(f"    terms (tokens): {sum(x.first_pos is not None for x in ts.terms)}/{len(ts.terms)}"
                     f" first, {sum(x.any_pos is not None for x in ts.terms)}/{len(ts.terms)} any;"
                     f" missing(first)={' '.join(miss1) or '-'}; missing(any)={' '.join(missA) or '-'};"
                     f" ordered runs: {len(ts.groups_first_ok)}, out of order (found terms): "
                     f"first={ordbad or '-'} any={ordbadA or '-'}")
            mm1 = [x.zh for x in ts.terms if x.m_first is None]
            L.append(f"    terms (+members): {sum(x.m_first is not None for x in ts.terms)}/{len(ts.terms)}"
                     f" first, {sum(x.m_any is not None for x in ts.terms)}/{len(ts.terms)} any;"
                     f" missing(first)={' '.join(mm1) or '-'};"
                     f" out of order: first={[g for g, ok in ts.groups_m_first_ok.items() if not ok] or '-'}"
                     f" any={[g for g, ok in ts.groups_m_any_ok.items() if not ok] or '-'}")
        if verbose:
            for r in results:
                L.append("")
                L.append(render_text(r))
            L.append("")
    t = totals(rows)
    L += [
        f"--- totals {name} ---",
        f"1. division: words right {t['right']}/{t['words']} ({_pct(t['right'], t['words'])}); "
        f"lines entirely right {t['exact']}/{t['lines']} ({_pct(t['exact'], t['lines'])}); "
        f"compound-flag inconsistencies in right words {t['flag_errors']}",
        f"2. lemma (tokens of right words): first reading {t['lem_first']}/{t['lem_n']} "
        f"({_pct(t['lem_first'], t['lem_n'])}); any reading {t['lem_any']}/{t['lem_n']} "
        f"({_pct(t['lem_any'], t['lem_n'])})",
    ]
    if t["terms"]:
        L.append(f"3. chinese terms, token level: first reading {t['t_first']}/{t['terms']} "
                 f"({_pct(t['t_first'], t['terms'])}); any reading {t['t_any']}/{t['terms']} "
                 f"({_pct(t['t_any'], t['terms'])}); ordered runs in order: first {t['g_first']}/{t['groups']}, "
                 f"any {t['g_any']}/{t['groups']}")
        L.append(f"3b. chinese terms, with member morphemes: first reading {t['tm_first']}/{t['terms']} "
                 f"({_pct(t['tm_first'], t['terms'])}); any reading {t['tm_any']}/{t['terms']} "
                 f"({_pct(t['tm_any'], t['terms'])}); ordered runs in order: first {t['gm_first']}/{t['groups']}, "
                 f"any {t['gm_any']}/{t['groups']}")
    L.append(f"4. gloss coverage (first reading): glossed {t['gloss']}/{t['tokens']} "
             f"({_pct(t['gloss'], t['tokens'])}); morpheme breakdown {t['morph']}/{t['tokens']} "
             f"({_pct(t['morph'], t['tokens'])})")
    return "\n".join(L)


def to_json(name, rows) -> dict:
    out = {"file": name, "totals": totals(rows), "lines": []}
    for line, ls, ts, _ in rows:
        d = {
            "id": line.id, "text": line.text, "gold": ls.gold, "pred": ls.pred, "exact": ls.exact,
            "words": [{"gold": w.gold, "ok": w.ok} for w in ls.words],
            "lemmas": [{"pada": x.pada, "first_ok": x.first_ok, "any_ok": x.any_ok,
                        "first": sorted(x.first_keys), "accepted": sorted(x.accepted)}
                       for x in ls.lemmas],
            "gloss_tokens": ls.gloss_tokens, "morph_tokens": ls.morph_tokens, "tokens": ls.n_tokens,
        }
        if ts:
            d["terms"] = [{"zh": x.zh, "first_pos": x.first_pos, "any_pos": x.any_pos,
                           "member_first_pos": x.m_first, "member_any_pos": x.m_any,
                           "group": x.group} for x in ts.terms]
            d["groups_member_first_ok"] = {str(k): v for k, v in ts.groups_m_first_ok.items()}
            d["groups_member_any_ok"] = {str(k): v for k, v in ts.groups_m_any_ok.items()}
            d["groups_first_ok"] = {str(k): v for k, v in ts.groups_first_ok.items()}
            d["groups_any_ok"] = {str(k): v for k, v in ts.groups_any_ok.items()}
        out["lines"].append(d)
    return out


def segmenter_summary() -> str:
    """Run tools/eval_segmenter.py on the dev set and return its summary lines."""
    dev = ROOT / "eval" / "dcs_dev.jsonl"
    if not dev.exists():
        return "(eval/dcs_dev.jsonl not found)"
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "eval_segmenter.py"),
                        "--file", str(dev)], capture_output=True, text=True)
    return (p.stdout + p.stderr).strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--file", help="fixture name (default: both)")
    ap.add_argument("--verbose", action="store_true", help="print render_text for every line")
    ap.add_argument("--json", metavar="OUT", help="write everything machine-readably")
    ap.add_argument("--dev", action="store_true", help="also run tools/eval_segmenter.py on the dev set")
    a = ap.parse_args(argv)

    from sktwords.engine import Engine
    engine = Engine()
    names = [a.file] if a.file else list(FIXTURES)
    allj = []
    for name in names:
        rows = run_file(name, engine)
        print(format_report(name, rows, a.verbose))
        print()
        allj.append(to_json(name, rows))
    if a.dev:
        print("=== DCS dev summary ===")
        print(segmenter_summary())
    if a.json:
        Path(a.json).write_text(json.dumps(allj, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
