"""Corpus statistics for ranking: how common a lemma, a form, a stem or a tag is.

The tables under ``sktwords/resources/freq_*.tsv.gz`` are counted from the
classical-Sanskrit training portion of the Digital Corpus of Sanskrit (Oliver
Hellwig, CC BY 4.0) by ``tools/build_dcs_resources.py``:

``freq_lemma``  lemma, part of speech (``verb`` | ``nominal`` | ``indeclinable``), count
``freq_form``   un-sandhied inflected word, count (words seen at least twice)
``freq_stem``   non-final compound member, count
``freq_tag``    coarse tag, following tag (empty for a unigram row), count
``freq_reading`` form, kind, lemma, coarse tag, context tag, count: which readings an
                un-sandhied form has in the corpus (see below)

The form table counts a word only where DCS gives its un-sandhied form by hand
or where the form DCS reconstructs reproduces the printed text (see
``eval/README.md``); about 1 % of the training words are left out for that.

Every method returns a natural-log probability with additive smoothing::

    P(x) = (count(x) + ALPHA) / (N + ALPHA * (V + 1))

where ``N`` is the number of training tokens behind the table and ``V`` the
number of distinct items seen in training (both are stored in the first line
of each file, so the words dropped from ``freq_form`` for being seen only once
still count in ``N`` and ``V``). The extra 1 is a single slot shared by every
unseen item, so anything not in a table scores the *unseen penalty*
``log(ALPHA / (N + ALPHA * (V + 1)))``; `Freq.unseen_logp` returns it.

Keys are SLP1 in kosha conventions; queries are folded the same way as the
keys were (`canon_form`, `canon_lemma`), so ``tad``/``tat``, ``saMgam``/
``saNgam`` and ``pattra``/``patra`` find the same row.

Readings of one form
--------------------
``freq_reading`` answers "given this form, how likely is this lemma with this
tag?". A *reading* is a ``(lemma, tag)`` pair, the lemma normalised as
``sktwords.evalkit.normalize_lemma`` does (``mad`` = ``asmad``, ``tvad`` =
``yuzmad``, final ``A`` -> ``a``), the tag from `coarse_tag`. Forms seen fewer
than three times in all are not in the table (`Freq.reading_logp` returns
None for them). Rows of kind ``r`` are the readings of a form; for a form that
is frequent (200 or more) and ambiguous (two lemmas or two tags with 5 % each)
there are also rows of kind ``p`` and ``n``: counts of the reading per tag of
the previous / the next word (`BOS` / `EOS` at the edges of a line).

Let ``N`` be the count of the form, ``K`` the number of its readings, ``c(r)``
the count of reading ``r``, ``T = len(TAGS)``. Without context::

    P(r | f) = (c(r) + ALPHA) / (N + ALPHA * (K + 1))

the ``+ 1`` being one slot shared by every reading not seen with the form, so
the probabilities of the seen readings and of that slot sum to 1. With a
context tag the score of a reading is the naive-Bayes product::

    s(r) = P(r | f) * P(prev | r, f) * P(next | r, f)
    P(prev | r, f) = (c(r, prev) + ALPHA) / (c(r, any prev) + ALPHA * T)

(the factor of a side that is not asked for is left out) and the result is
``s(r) / (sum of s over the seen readings + s(unseen))``; the unseen slot has
``c = 0`` everywhere, so every context factor of it is ``1 / T``. A form
without context rows ignores the context tags.

Tables on disk
--------------
The tables are not held in memory. The first query turns a table into a file
under ``<data>/cache/tables`` (`DiskTable`: a hash index, of which one short
stretch is read per question) and later runs open that file. It is rebuilt when
it is missing, of the wrong length or made from other resource files. Nothing is
read before the first query that needs it. Without a data directory to write to,
or with resources other than the packaged ones, the same bytes are kept in
memory instead. `sktwords.engine.build_caches` makes every such file ahead of time.
"""

from __future__ import annotations

import gzip
import json
import math
import os
from functools import lru_cache, partial
from pathlib import Path
from struct import Struct
from typing import Callable, Iterator, Optional
from zlib import crc32

from . import paths
from .paths import RESOURCES

__all__ = [
    "Freq", "get_freq", "coarse_tag", "canon_form", "canon_lemma",
    "homorganic", "fold_spelling", "BOS", "EOS", "TAGS",
]

ALPHA = 0.5
NOUN_ONLY_SHARE = 0.9   # a form filed under a kṛdanta stem this often is that noun (analysis_logp)

BOS, EOS = "<s>", "</s>"
_CASES = ("nom", "acc", "ins", "dat", "abl", "gen", "loc", "voc")
_NUMBERS = ("sg", "du", "pl")
# Closed tag set of the transition model.
TAGS = (
    ("V", "ABS", "INF", "IND", "CPD")
    + tuple(f"{c}.{n}" for c in _CASES for n in _NUMBERS)
    + (BOS, EOS)
)

_VOWELS = frozenset("aAiIuUfFxXeEoO")
_HOMORGANIC = {
    **dict.fromkeys("kKgGN", "N"),
    **dict.fromkeys("cCjJY", "Y"),
    **dict.fromkeys("wWqQR", "R"),
    **dict.fromkeys("tTdDn", "n"),
    **dict.fromkeys("pPbBm", "m"),
}
_DEVOICE = {"g": "k", "q": "w", "d": "t", "b": "p"}
_LEMMA_POS = {
    "verb": "verb", "participle": "verb", "absolutive": "verb", "infinitive": "verb",
    "nominal": "nominal", "stem": "nominal",
    "indeclinable": "indeclinable",
}


def homorganic(word: str) -> str:
    """Anusvara before a stop or a nasal becomes the nasal of that class.

    ``saMjaya`` -> ``saYjaya``, ``kiMnara`` -> ``kinnara``. Anusvara before a
    semivowel, a sibilant or ``h``, and at the end of the word, is kept.
    """
    if "M" not in word:
        return word
    out = []
    last = len(word) - 1
    for i, ch in enumerate(word):
        if ch == "M" and i < last and word[i + 1] in _HOMORGANIC:
            out.append(_HOMORGANIC[word[i + 1]])
        else:
            out.append(ch)
    return "".join(out)


def fold_spelling(word: str) -> str:
    """Fold spellings that never tell two words apart.

    Homorganic nasal for anusvara, ``cC`` for ``C`` after a vowel
    (``gaCati`` = ``gacCati``), ``tr``/``tv`` for ``ttr``/``ttv``
    (``pattra`` = ``patra``, ``sattva`` = ``satva``).
    """
    word = homorganic(word)
    if "C" in word:
        out = []
        for i, ch in enumerate(word):
            if ch == "C" and i and word[i - 1] in _VOWELS:
                out.append("c")
            out.append(ch)
        word = "".join(out)
    if "tt" in word:
        word = word.replace("ttr", "tr").replace("ttv", "tv")
    return word


def canon_form(form: str) -> str:
    """Key of an un-sandhied word or compound member in the form and stem tables.

    Final anusvara becomes ``m``, a final voiced stop is devoiced, and the
    spelling is folded. A final visarga is left alone: `Freq.form_logp` tries
    both ``s`` and ``r`` for it.
    """
    if not form:
        return form
    last = form[-1]
    if last == "M":
        form = form[:-1] + "m"
    elif last in _DEVOICE:
        form = form[:-1] + _DEVOICE[last]
    return fold_spelling(form)


def canon_lemma(lemma: str) -> str:
    """Key of a lemma in the lemma table: the lemma with its spelling folded.

    Pronouns are filed under the stems the kosha uses (``asmad``, ``yuzmad``,
    ``kim``, ``tad``); ``mad`` is the verbal root only.
    """
    if not lemma:
        return lemma
    if lemma[-1] == "M":
        lemma = lemma[:-1] + "m"
    return fold_spelling(lemma)


def coarse_tag(pos: str, case: Optional[str] = None, number: Optional[str] = None) -> str:
    """Tag of the transition model for a reading.

    ``pos`` is one of ``sktwords.types.POS``. A finite verb is ``V``, an
    absolutive ``ABS``, an infinitive ``INF``, a non-final compound member
    ``CPD``; anything declined (nouns, adjectives, pronouns, participles) is
    ``<case>.<number>`` such as ``nom.sg``; the rest is ``IND``.
    """
    if pos == "verb":
        return "V"
    if pos == "absolutive":
        return "ABS"
    if pos == "infinitive":
        return "INF"
    if pos == "stem":
        return "CPD"
    if pos in ("nominal", "participle") and case in _CASES:
        return f"{case}.{number if number in _NUMBERS else 'sg'}"
    return "IND"


# --------------------------------------------------------------------------- #
# Tables on disk
# --------------------------------------------------------------------------- #

TABLE_VERSION = 1           # raise it when the layout or the content of a table changes
_MAGIC = b"sktwords table\n"
_PAIR = Struct("<II")
_HEAD = 4096                # more than the first two lines ever take


class DiskTable:
    """A read-only ``dict[str, str]`` in one block of bytes, usually a file that stays open.

    Layout, the same on every machine: a magic line; one line of JSON (number
    of keys and of buckets, length of the data, signature of the source, any
    ``meta`` the maker wants to keep); zero bytes up to a multiple of 4; for
    each bucket the offset of its data as a little-endian 32-bit number, and
    one more for the end; the data. A key is in bucket ``crc32(key) % buckets``.
    A bucket is a run of ``\\0 key \\1 value`` closed by ``\\0``, so keys and values
    may hold anything but those two characters.

    The offsets (two bytes per key) are held in memory. The data is read with
    ``pread`` and not mapped: mapped pages would count as memory of the process.
    """

    __slots__ = ("_read", "_file", "_buckets", "_index", "_data", "_length", "_count", "meta")

    def __init__(self, source, signature: str):
        """``source`` is an open file or the bytes; ValueError if it is no whole table
        with this signature."""
        if isinstance(source, bytes):
            self._file, size = None, len(source)
            self._read = lambda n, at: source[at:at + n]
        else:
            self._file, size = source, os.fstat(source.fileno()).st_size
            self._read = partial(os.pread, source.fileno())
        head = self._read(_HEAD, 0)
        end = head.find(b"\n", len(_MAGIC))
        if not head.startswith(_MAGIC) or end < 0:
            raise ValueError("not a table")
        info = json.loads(head[len(_MAGIC):end].decode("utf-8"))
        if info["signature"] != signature:
            raise ValueError("made from another source")
        self._buckets = info["buckets"]
        start = (end + 4) // 4 * 4
        self._data = start + 4 * (self._buckets + 1)
        self._length = info["length"]
        if size != self._data + self._length:
            raise ValueError("wrong length")
        self._index = self._read(self._data - start, start)
        self._count = info["count"]
        self.meta = info["meta"]

    @staticmethod
    def pack(items: dict[str, str], signature: str, meta: Optional[dict] = None) -> bytes:
        """The bytes of a table that holds ``items``."""
        buckets = len(items) // 2 + 1
        parts: list[list[bytes]] = [[] for _ in range(buckets)]
        for key, value in items.items():
            k, v = key.encode("utf-8"), value.encode("utf-8")
            if b"\0" in k or b"\1" in k or b"\0" in v or b"\1" in v:
                raise ValueError(f"key or value of {key!r} cannot be stored")
            parts[crc32(k) % buckets].append(b"\0" + k + b"\1" + v)
        blobs = [b"".join(p) + b"\0" if p else b"" for p in parts]
        offsets, at = bytearray(), 0
        for blob in blobs:
            offsets += at.to_bytes(4, "little")
            at += len(blob)
        offsets += at.to_bytes(4, "little")
        info = {"buckets": buckets, "count": len(items), "length": at, "meta": meta or {},
                "signature": signature}
        head = _MAGIC + json.dumps(info, sort_keys=True).encode("ascii") + b"\n"
        if len(head) > _HEAD:
            raise ValueError("too much meta")
        head += bytes(-len(head) % 4)
        return head + bytes(offsets) + b"".join(blobs)

    @property
    def in_memory(self) -> bool:
        return self._file is None

    @classmethod
    def open(cls, path: Path, signature: str) -> "DiskTable":
        """The table in the file ``path``; OSError or ValueError when it is missing or stale."""
        if not hasattr(os, "pread"):            # Windows
            return cls(Path(path).read_bytes(), signature)
        source = open(path, "rb", buffering=0)
        try:
            return cls(source, signature)
        except BaseException:
            source.close()
            raise

    def close(self) -> None:
        """Close the file, for one who only wanted to know whether the table is whole."""
        if self._file is not None:
            self._file.close()

    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        k = key.encode("utf-8", "surrogatepass")
        start, end = _PAIR.unpack_from(self._index, 4 * (crc32(k) % self._buckets))
        if start == end:
            return default
        blob = self._read(end - start, self._data + start)
        k = b"\0" + k + b"\1"
        at = blob.find(k)
        if at < 0:
            return default
        at += len(k)
        return blob[at:blob.index(b"\0", at)].decode("utf-8")

    def __bool__(self) -> bool:
        return True

    def __contains__(self, key: str) -> bool:
        return self.get(key) is not None

    def __len__(self) -> int:
        return self._count

    def __iter__(self) -> Iterator[str]:
        for i in range(self._buckets):
            start, end = _PAIR.unpack_from(self._index, 4 * i)
            for record in self._read(end - start, self._data + start).split(b"\0"):
                if record:
                    yield record.partition(b"\1")[0].decode("utf-8")


@lru_cache(maxsize=64)
def _digest(path: str, size: int, mtime_ns: int) -> str:
    from hashlib import sha1
    return sha1(Path(path).read_bytes()).hexdigest()[:12]


def file_signature(path: Path) -> str:
    """Name, size and digest of a file; raises FileNotFoundError when it is not there."""
    stat = os.stat(path)
    return f"{path.name}:{stat.st_size}:{_digest(str(path), stat.st_size, stat.st_mtime_ns)}"


def table_dir(data_dir: Optional[os.PathLike | str], resources: Path) -> Optional[Path]:
    """Where the tables made from ``resources`` are kept; None when they stay in memory.

    Only tables of the packaged resources are written, and only into a data
    directory that exists already.
    """
    base = Path(data_dir) if data_dir else paths.data_dir()
    if Path(resources) != RESOURCES or not base.is_dir():
        return None
    return base / "cache" / "tables"


def open_table(directory: Optional[Path], name: str, source: Path,
               build: Callable[[], tuple[dict[str, str], dict]]) -> DiskTable:
    """The table ``name`` made from the file ``source``, built when missing or stale.

    ``build`` returns the items and the meta fields. The file is written under
    another name and renamed, so a reader never sees half a table.
    """
    signature = f"{TABLE_VERSION} {name} {file_signature(source)}"
    path = directory / f"{name}.tab" if directory else None

    if path is not None:
        try:
            return DiskTable.open(path, signature)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    items, meta = build()
    data = DiskTable.pack(items, signature, meta)
    if path is not None:
        part = path.with_name(f"{path.name}.tmp-{os.getpid()}")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(data)
            os.replace(part, path)
            return DiskTable.open(path, signature)
        except (OSError, ValueError):       # read-only or full: do without the file
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass
    return DiskTable(data, signature)


class _Counts:
    """Key -> count over a `DiskTable`; ``get`` gives 0 for a key it lacks."""

    __slots__ = ("table", "get")

    def __init__(self, table: DiskTable):
        self.table = table
        self.get = lru_cache(maxsize=8192)(self._get)

    def _get(self, key: str) -> int:
        n = self.table.get(key)
        return 0 if n is None else int(n)

    def __len__(self) -> int:
        return len(self.table)

    def __iter__(self) -> Iterator[str]:
        return iter(self.table)


class _Table:
    """One count table with its smoothing constants."""

    __slots__ = ("counts", "total", "types", "denominator")

    def __init__(self, counts: _Counts, total: int, types: int):
        self.counts = counts
        self.total = total
        self.types = types
        self.denominator = total + ALPHA * (types + 1)

    def logp(self, key) -> float:
        return math.log((self.counts.get(key) + ALPHA) / self.denominator)


def _read(path: Path) -> tuple[dict[str, str], list[str]]:
    """Meta fields of the first line and the data lines of a table file."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            lines = f.read().split("\n")
    except FileNotFoundError:
        raise FileNotFoundError(
            f"{path} is missing; rebuild it with tools/build_dcs_resources.py"
        ) from None
    meta = dict(kv.split("=", 1) for kv in lines[0].lstrip("# ").split())
    if lines and not lines[-1]:
        lines.pop()
    return meta, lines[2:]          # line 0 is meta, line 1 the column header


class _Entry:
    """The readings of one form: counts, total, and the context counts if any."""

    __slots__ = ("readings", "total", "prev", "next")

    def __init__(self):
        self.readings: dict[tuple[str, str], int] = {}
        self.total = 0
        # reading -> {neighbouring tag: count}; None for a form without context rows
        self.prev: Optional[dict[tuple[str, str], dict[str, int]]] = None
        self.next: Optional[dict[tuple[str, str], dict[str, int]]] = None


def _lemma_key(lemma: str) -> str:
    from .evalkit import normalize_lemma      # evalkit imports this module

    return normalize_lemma(lemma)


def _logsumexp(values: list[float]) -> float:
    top = max(values)
    return top + math.log(sum(math.exp(v - top) for v in values))


class Freq:
    """Frequency tables, each opened on first use (see "Tables on disk" above).

    ``data_dir`` is the directory whose ``cache/tables`` holds the files; by
    default `paths.data_dir()`.
    """

    def __init__(self, resources: Optional[Path] = None,
                 data_dir: Optional[os.PathLike | str] = None):
        self._dir = Path(resources) if resources else RESOURCES
        self._data_dir = data_dir
        self._lemma: Optional[_Table] = None
        self._lemma_any: Optional[_Table] = None
        self._form: Optional[_Table] = None
        self._stem: Optional[_Table] = None
        self._tag: Optional[dict[str, int]] = None
        self._bigram: dict[tuple[str, str], int] = {}
        self._followed: dict[str, int] = {}
        self._tag_total = 0
        self._reading: Optional[DiskTable] = None
        self._reading_entry = lru_cache(maxsize=4096)(self._reading_entry_uncached)

    # -- loading ----------------------------------------------------------- #

    def load(self) -> "Freq":
        """Open every table but the reading table now."""
        self._lemmas()
        self._forms()
        self._stems()
        self._tags()
        return self

    def tables(self) -> list[DiskTable]:
        """The disk tables opened so far."""
        counts = (self._lemma, self._lemma_any, self._form, self._stem)
        return [t.counts.table for t in counts if t] + ([self._reading] if self._reading else [])

    def _open(self, name: str, source: str, build) -> DiskTable:
        path = self._dir / source
        try:
            return open_table(table_dir(self._data_dir, self._dir), name, path, build)
        except FileNotFoundError:
            raise FileNotFoundError(
                f"{path} is missing; rebuild it with tools/build_dcs_resources.py"
            ) from None

    def _simple(self, name: str) -> _Table:
        def build():
            meta, lines = _read(self._dir / f"{name}.tsv.gz")
            counts = {}
            for line in lines:
                key, _, n = line.partition("\t")
                counts[key] = str(int(n))
            return counts, {"total": int(meta["total"]), "types": int(meta["types"])}

        table = self._open(name, f"{name}.tsv.gz", build)
        return _Table(_Counts(table), table.meta["total"], table.meta["types"])

    def _lemmas(self) -> _Table:
        """Counts per ``lemma TAB part of speech``; those per lemma go to ``_lemma_any``."""
        if self._lemma is None:
            def read(any_pos: bool):
                meta, lines = _read(self._dir / "freq_lemma.tsv.gz")
                counts: dict[str, int] = {}
                for line in lines:
                    lemma, pos, n = line.split("\t")
                    if any_pos:
                        counts[lemma] = counts.get(lemma, 0) + int(n)
                    else:
                        counts[f"{lemma}\t{pos}"] = int(n)
                return ({k: str(n) for k, n in counts.items()},
                        {"total": int(meta["total"]),
                         "types": len(counts) if any_pos else int(meta["types"])})

            source = "freq_lemma.tsv.gz"
            any_pos = self._open("freq_lemma_any", source, lambda: read(True))
            by_pos = self._open("freq_lemma", source, lambda: read(False))
            self._lemma_any = _Table(_Counts(any_pos), any_pos.meta["total"], any_pos.meta["types"])
            self._lemma = _Table(_Counts(by_pos), by_pos.meta["total"], by_pos.meta["types"])
        return self._lemma

    def _forms(self) -> _Table:
        if self._form is None:
            self._form = self._simple("freq_form")
        return self._form

    def _stems(self) -> _Table:
        if self._stem is None:
            self._stem = self._simple("freq_stem")
        return self._stem

    def _tags(self) -> dict[str, int]:
        if self._tag is None:
            _, lines = _read(self._dir / "freq_tag.tsv.gz")
            uni: dict[str, int] = {}
            bi: dict[tuple[str, str], int] = {}
            followed: dict[str, int] = {}
            for line in lines:
                tag, nxt, n = line.split("\t")
                if nxt:
                    bi[(tag, nxt)] = int(n)
                    followed[tag] = followed.get(tag, 0) + int(n)
                elif tag != BOS:             # the start of a line is no outcome
                    uni[tag] = int(n)
            self._bigram = bi
            self._followed = followed
            self._tag_total = sum(uni.values())
            self._tag = uni
        return self._tag

    def _readings(self) -> DiskTable:
        """Form -> its lines of ``freq_reading`` without the form, in the order of the file."""
        if self._reading is None:
            def build():
                _, lines = _read(self._dir / "freq_reading.tsv.gz")
                rows: dict[str, list[str]] = {}
                for line in lines:
                    form, _, rest = line.partition("\t")
                    rows.setdefault(form, []).append(rest)
                return {form: "\n".join(r) for form, r in rows.items()}, {}

            self._reading = self._open("freq_reading", "freq_reading.tsv.gz", build)
        return self._reading

    def _reading_entry_uncached(self, form: str) -> Optional[_Entry]:
        rows = self._readings().get(form)
        if rows is None:
            return None
        entry = _Entry()
        for row in rows.split("\n"):
            kind, lemma, tag, ctx, n = row.split("\t")
            key, count = (lemma, tag), int(n)
            if kind == "r":
                entry.readings[key] = count
                entry.total += count
                continue
            side = "prev" if kind == "p" else "next"
            by_reading = getattr(entry, side)
            if by_reading is None:
                by_reading = {}
                setattr(entry, side, by_reading)
            by_reading.setdefault(key, {})[ctx] = count
        return entry

    def _entry(self, form: str) -> Optional[_Entry]:
        get = self._reading_entry
        if form.endswith("H"):
            body = canon_form(form[:-1] + "s")[:-1]
            found = [e for e in (get(body + "s"), get(body + "r")) if e]
            return max(found, key=lambda e: e.total) if found else None
        return get(canon_form(form))

    # -- queries ----------------------------------------------------------- #

    def lemma_logp(self, lemma: str, pos: Optional[str] = None) -> float:
        """Log-probability that a running word belongs to ``lemma``.

        ``lemma`` is the dictionary form: a nominal stem, or a root with its
        preverbs fused by sandhi (``Agam``). DCS files a causative or class-10
        verb under its ``-ay`` stem (``kAray``, ``cintay``). With ``pos`` (one
        of ``sktwords.types.POS``) only that word class is counted: finite
        verbs, participles, absolutives and infinitives share ``verb``.
        """
        table = self._lemmas()
        key = canon_lemma(lemma)
        if pos is None:
            return self._lemma_any.logp(key)
        return table.logp(f"{key}\t{_LEMMA_POS.get(pos, pos)}")

    def lemma_count(self, lemma: str, pos: Optional[str] = None) -> int:
        table = self._lemmas()
        key = canon_lemma(lemma)
        if pos is None:
            return self._lemma_any.counts.get(key)
        return table.counts.get(f"{key}\t{_LEMMA_POS.get(pos, pos)}")

    def form_logp(self, form: str) -> float:
        """Log-probability of an un-sandhied inflected word (``rAmas``, ``punar``)."""
        table = self._forms()
        if form.endswith("H"):
            body = canon_form(form[:-1] + "s")[:-1]
            return max(table.logp(body + "s"), table.logp(body + "r"))
        return table.logp(canon_form(form))

    def form_count(self, form: str) -> int:
        table = self._forms()
        if form.endswith("H"):
            body = canon_form(form[:-1] + "s")[:-1]
            return max(table.counts.get(body + "s"), table.counts.get(body + "r"))
        return table.counts.get(canon_form(form))

    def reading_counts(self, form: str) -> dict[tuple[str, str], int]:
        """Counts per ``(lemma, coarse tag)`` of an un-sandhied word; ``{}`` if unseen.

        Only forms seen at least 3 times are in the table. Lemmas are as
        ``evalkit.normalize_lemma`` writes them; tags are those of `coarse_tag`.
        """
        entry = self._entry(form)
        return dict(entry.readings) if entry else {}

    def reading_logp(
        self,
        form: str,
        lemma_keys,
        tag: str,
        prev_tag: Optional[str] = None,
        next_tag: Optional[str] = None,
    ) -> Optional[float]:
        """Natural-log P(reading | form [, neighbouring tags]), or None.

        ``lemma_keys`` is one lemma or several (an `Analysis` lemma, stem and
        root): the reading counts as seen when any of them, normalised by
        ``evalkit.normalize_lemma``, is a lemma the corpus gives the form with
        this ``tag``; the best of the matching readings is returned. A reading
        that was not seen with the form (another tag, another lemma) gets the
        smoothed floor, the shared unseen slot of the formula in the module
        docstring, not None. None means the form itself is not in the table
        (seen fewer than 3 times), so the caller backs off to lemma and tag
        statistics.

        ``prev_tag`` and ``next_tag`` (`coarse_tag` values, `BOS` / `EOS` at
        the edges) are used when the form has context rows; the formula is in
        the module docstring.
        """
        entry = self._entry(form)
        if entry is None:
            return None
        if isinstance(lemma_keys, str):
            lemma_keys = (lemma_keys,)
        keys = {_lemma_key(k) for k in lemma_keys if k}
        denom = entry.total + ALPHA * (len(entry.readings) + 1)
        sides = []
        if prev_tag is not None and entry.prev is not None:
            sides.append((entry.prev, prev_tag))
        if next_tag is not None and entry.next is not None:
            sides.append((entry.next, next_tag))

        def score(reading: tuple[str, str]) -> float:
            value = math.log((entry.readings[reading] + ALPHA) / denom)
            for table, ctx in sides:
                counts = table.get(reading, {})
                value += math.log(
                    (counts.get(ctx, 0) + ALPHA) / (sum(counts.values()) + ALPHA * len(TAGS))
                )
            return value

        unseen = math.log(ALPHA / denom) - len(sides) * math.log(len(TAGS))
        matches = [r for r in entry.readings if r[1] == tag and r[0] in keys]
        if not matches:
            target = unseen
        elif not sides:
            return max(math.log((entry.readings[r] + ALPHA) / denom) for r in matches)
        else:
            target = max(score(r) for r in matches)
        if not sides:
            return unseen
        return target - _logsumexp([score(r) for r in entry.readings] + [unseen])

    def analysis_logp(
        self,
        form: str,
        analysis,
        prev_tag: Optional[str] = None,
        next_tag: Optional[str] = None,
    ) -> Optional[float]:
        """`reading_logp` for a ``sktwords.types.Analysis`` of ``form``.

        The lemma keys are the analysis' lemma, stem and root; the tag is
        ``coarse_tag(pos, case, number)``. None for a non-final compound member
        (``pos == "stem"``: the table holds full words only) as well as for a
        form below the table's threshold.
        """
        if analysis.pos == "stem":
            return None
        tag = coarse_tag(analysis.pos, analysis.case, analysis.number)
        counts = self.reading_counts(form) if analysis.pos == "participle" else {}
        stem_key = _lemma_key(analysis.stem) if analysis.stem else None
        under_stem = sum(c for (k, _), c in counts.items() if k == stem_key)
        if analysis.root and under_stem >= NOUN_ONLY_SHARE * sum(counts.values()) > 0:
            # DCS lemmatises a participle or gerundive under its root (kArya: kf); a form
            # it files (nearly) only under the stem is the noun (caryAm: caryA), not the
            # participle, which then counts as unseen with the form
            keys = (analysis.lemma, analysis.root)
        else:
            keys = (analysis.lemma, analysis.stem, analysis.root)
        return self.reading_logp(form, keys, tag, prev_tag, next_tag)

    def stem_logp(self, stem: str) -> float:
        """Log-probability of ``stem`` among non-final compound members.

        The key is the member as it stands in the compound before sandhi:
        ``mahA`` (not ``mahat``), ``rAja``, ``kfta``, ``manas``, and with the
        final a pada can end in: ``vAk``, ``dik``, ``zaw``. Prefixes that DCS
        splits off count as members too: ``a``, ``an``, ``su``, ``sa``.
        """
        return self._stems().logp(canon_form(stem))

    def stem_count(self, stem: str) -> int:
        return self._stems().counts.get(canon_form(stem))

    def tag_logp(self, tag: str, prev_tag: Optional[str] = None) -> float:
        """Log-probability of a coarse tag, given the tag before it if any.

        Tags come from `coarse_tag`; `BOS` and `EOS` stand for the edges of a
        line (``tag_logp(tag, BOS)`` for the first word, ``tag_logp(EOS, tag)``
        after the last). Smoothing is additive over the closed tag set `TAGS`,
        so the probabilities after any ``prev_tag`` sum to 1 and an unseen
        transition scores ``log(ALPHA / (N(prev_tag) + ALPHA * len(TAGS)))``,
        ``N`` being the number of transitions counted out of ``prev_tag``.
        """
        uni = self._tags()
        size = len(TAGS)
        if prev_tag is None:
            return math.log((uni.get(tag, 0) + ALPHA) / (self._tag_total + ALPHA * size))
        pair = self._bigram.get((prev_tag, tag), 0)
        return math.log((pair + ALPHA) / (self._followed.get(prev_tag, 0) + ALPHA * size))

    def unseen_logp(self, table: str) -> float:
        """The score of an item absent from ``lemma``, ``form`` or ``stem``."""
        t = {"lemma": self._lemmas, "form": self._forms, "stem": self._stems}[table]()
        if table == "lemma":
            t = self._lemma_any
        return math.log(ALPHA / t.denominator)


_default: Optional[Freq] = None


def get_freq(data_dir: Optional[os.PathLike | str] = None) -> Freq:
    """The shared `Freq` over the packaged resources.

    ``data_dir`` says where its table files are kept; only the first call
    matters, since the figures are the same wherever the files are.
    """
    global _default
    if _default is None:
        _default = Freq(data_dir=data_dir)
    return _default
