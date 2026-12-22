"""Command line: ``skt [options] [TEXT ...]``.

Text comes from the arguments, else from standard input when it is piped (one
line = one analysis, blank lines skipped), else from an interactive prompt.
``main(argv)`` returns the exit status:

    0  done
    1  nothing to analyse, or a runtime failure (network, bad data)
    2  usage error, or the vidyut data is missing (the message says what to run)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Optional, Sequence

from . import __version__, paths, setup_data, translit

SCRIPTS = ("iast", "deva", "slp1", "hk")
SCHEMES = ("auto", "iast", "deva", "slp1", "hk", "iso", "itrans", "velthuis", "wx")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="skt",
        description="Analyse a line of classical Sanskrit: undo sandhi, find the dictionary "
                    "form and parse of every word, and give English meanings morpheme by morpheme.",
        epilog="Examples:  skt 'dharmo rakṣati rakṣitaḥ'    echo 'rāmaḥ vanaṃ gacchati' | skt --brief",
    )
    p.add_argument("text", nargs="*", metavar="TEXT", help="Sanskrit text (any common script)")
    p.add_argument("--scheme", default="auto", choices=SCHEMES,
                   help="input script (default: auto-detect)")
    p.add_argument("--script", default="iast", choices=SCRIPTS,
                   help="script for Sanskrit in the output (default: iast)")
    p.add_argument("-k", type=int, default=3, metavar="N",
                   help="number of sandhi divisions to consider (default 3)")
    p.add_argument("--brief", action="store_true", help="one line per word")
    p.add_argument("--all", action="store_true",
                   help="show every reading of every word, also the unlikely ones")
    p.add_argument("--sanskrit-labels", action="store_true",
                   help="name the grammatical forms in Sanskrit terms (laṭ prathama-puruṣa ...)")
    p.add_argument("--json", action="store_true", help="print the analysis as JSON")
    p.add_argument("--no-color", action="store_true", help="never use ANSI colours")
    p.add_argument("--width", type=int, default=None, metavar="N",
                   help="wrap meanings at N columns (default: no wrapping)")
    p.add_argument("--data", default=None, metavar="DIR", help="data directory")
    p.add_argument("--setup", action="store_true", help="download the vidyut data and exit")
    p.add_argument("--fetch-mw", action="store_true",
                   help="build the optional Monier-Williams database and exit")
    p.add_argument("--version", action="version", version=f"skt {__version__}")
    return p


def _err(msg: str) -> None:
    sys.stderr.write(f"skt: {msg}\n")


def _broken_pipe() -> int:
    """The reader of our output went away (``skt ... | head``): stop quietly."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except OSError:
        pass
    return 0


def _make_engine(data_dir):
    from .engine import Engine
    return Engine(data_dir)


def _lines_from_stdin() -> list[str]:
    return [ln.strip() for ln in sys.stdin.read().splitlines() if ln.strip()]


QUIT_WORDS = ("exit", "quit", ":q", "q")


def _interactive():
    """Yield lines typed at the prompt until end of input or a quit word."""
    sys.stderr.write("skt: type Sanskrit, one line at a time (Ctrl-D, exit or quit to quit)\n")
    while True:
        try:
            line = input("skt> ")
        except (EOFError, KeyboardInterrupt):
            sys.stderr.write("\n")
            return
        if line.strip().lower() in QUIT_WORDS:
            return
        if line.strip():
            yield line.strip()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:  # argparse: --version (0) or usage error (2)
        return exc.code if isinstance(exc.code, int) else 2
    if args.k < 1:
        _err("-k must be at least 1")
        return 2
    if args.width is not None and args.width < 20:
        _err("--width must be at least 20")
        return 2
    data = args.data

    if args.setup or args.fetch_mw:
        try:
            if args.setup:
                path = setup_data.ensure_vidyut_data(data)
                print(f"vidyut data is in {path}")
            if args.fetch_mw:
                path = setup_data.fetch_mw(data)
                print(f"Monier-Williams database is {path}")
        except Exception as exc:
            _err(f"download failed: {exc}")
            return 1
        return 0

    if not setup_data.vidyut_data_present(data):
        where = data or paths.data_dir()
        _err(f"the vidyut data is not installed (looked in {os.path.join(str(where), 'vidyut')}).\n"
             f"Run:  skt --setup" + (f" --data {data}" if data else ""))
        return 2

    if args.text:
        inputs = [" ".join(args.text)]
    elif not sys.stdin.isatty():
        inputs = _lines_from_stdin()
    else:
        inputs = _interactive()

    try:
        scheme = None if args.scheme == "auto" else args.scheme
        if scheme:
            translit.scheme_of(scheme)
    except ValueError as exc:
        _err(str(exc))
        return 2

    from .mobile import _clean, _detect
    from .render import render_json, render_text

    color = (not args.no_color and not args.json and sys.stdout.isatty()
             and "NO_COLOR" not in os.environ)
    engine = _make_engine(data)
    max_readings = 99 if args.all else 3
    payload, printed, warned = [], 0, False
    try:
        for line in inputs:
            # typographic apostrophes, quotation marks and dashes (rāmo’pi, “…”) hide the
            # script from the detector; they are replaced first, as the phone app does
            plain = _clean(line)[0]
            if plain != line:
                results = engine.analyze(plain, scheme=scheme or _detect(plain), k=args.k)
            else:
                results = engine.analyze(line, scheme=scheme, k=args.k)
            for w in getattr(engine, "warnings", ()):
                _err("warning: " + w)
            if not warned and results and engine.segmenter_name == "SimpleSegmenter":
                _err("warning: the sandhi splitter is not available; words are not split "
                     "inside a printed chunk.")
                warned = True
            for res in results:
                if args.json:
                    payload.append(render_json(res, script=args.script))
                else:
                    if printed:
                        print()
                    print(render_text(res, script=args.script, brief=args.brief,
                                      max_readings=max_readings, show_all=args.all, color=color,
                                      width=args.width, sanskrit_labels=args.sanskrit_labels),
                          end="")
                printed += 1
                if not args.json and sys.stdout.isatty():
                    sys.stdout.flush()
    except ValueError as exc:
        _err(str(exc))
        return 2
    except BrokenPipeError:
        return _broken_pipe()
    except Exception as exc:
        if os.environ.get("SKT_DEBUG"):
            raise
        _err(f"error: {type(exc).__name__}: {exc}")
        return 1
    if args.json:
        try:
            json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
            print()
        except BrokenPipeError:
            return _broken_pipe()
    if not printed:
        _err("no Sanskrit text to analyse")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
