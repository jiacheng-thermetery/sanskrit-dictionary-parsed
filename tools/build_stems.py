#!/usr/bin/env python3
"""Build the inventory of compound-member stems from vidyut's kosha.

The inventory is a cache under ``<data>/cache/stems``; `sktwords.morph.Morph`
builds it on first use when it is missing or out of date (a new
``STEM_CACHE_VERSION``, or new tables in ``sktwords/resources``), so running
this script is only needed to rebuild it or to see its statistics. Beside the
stems it holds the corpus supplement: the words of stems the DCS uses but the
kosha lacks (``supplement/``) and the figures that rank a lexicalised
participle against its noun (``lexicalised.json``).

    python tools/build_stems.py [--data DIR] [--quiet]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sktwords.morph import Morph, build_stem_cache  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", metavar="DIR", default=None,
                        help="data directory holding vidyut/ (default: the package's own)")
    parser.add_argument("--quiet", action="store_true", help="print only the summary")
    args = parser.parse_args(argv)

    def progress(message: str) -> None:
        if not args.quiet:
            print(message, file=sys.stderr, flush=True)

    morph = Morph(args.data)
    try:
        stats = build_stem_cache(args.data, morph=morph, progress=progress)
    except FileNotFoundError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"{stats['entries']} entries under {stats['keys']} stems "
          f"({stats['underived']} underived, {stats['derived']} derived), "
          f"{stats['bytes'] / 1e6:.1f} MB, built in {stats['seconds']} s")
    print(f"supplement: {stats.get('supplement', 0)} corpus stems the kosha lacks; "
          f"{stats.get('lexicalised', 0)} stems ranked against their participles")
    print(morph.stem_cache_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
