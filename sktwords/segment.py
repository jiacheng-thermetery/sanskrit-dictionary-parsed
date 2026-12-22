"""Sandhi splitting (padaccheda): a printed line -> the un-sandhied words.

The segmenter is a lattice over the characters of the line, searched with a
k-best Viterbi.

Reverse sandhi
    A *junction rule* says how the end of one word (``first``: a vowel, a
    vowel + ``s``/``r``/``n``, or a final stop or ``m``) and the start of the
    next (``second``: a letter, or nothing at the end of a line) are printed.
    The printed result is split at the word boundary into a left part ``L``
    (printed by the left word) and a right part ``R`` (printed by the right
    word), ``"o '"`` for ``as`` + ``a``; a vowel fusion has no boundary and
    both words share the fused vowel (``a`` + ``i`` -> ``e``).
    The rules come from `forward_rules` (written here, family by family, from
    the grammar) merged with vidyut's table ``data/vidyut/sandhi/rules.csv``.
    `audit_table` lists the rows of that table the grammar here does not
    produce; a few of them are wrong (``n`` + ``S`` -> ``c C``) and are not
    used. Every rule is indexed by its printed result with the space removed,
    so text printed with or without the space at the boundary is read alike.

Lattice
    A state is a position in the line (spaces removed), the letters the
    sandhi rule fixed about the start of the next word (``pre``: the ``a``
    restored behind an avagraha, the ``i`` hidden in an ``e``), and the
    coarse tag of the last word. An edge is

    * a word: ``pre`` + printed letters + the ``first`` of a junction rule
      that matches the print where the word ends, accepted by
      `Morph.is_pada`;
    * a non-final compound member, accepted by `Morph.is_stem`, which must be
      followed by more of the compound;
    * an unknown stretch, at a high price.

    A member must be accepted by `Morph.is_stem` and must not be a particle
    (ca-, eva-), a pronoun in a form other than its compound form (te-; tat-
    and mat- are members), or a rare member that is above all a finite verb or
    an indeclinable (dadAti-, nAsti-). A compound never ends in a finite verb,
    a case form of a personal or demonstrative pronoun, or a particle; an
    indeclinable, absolutive or infinitive ends one at BAD_FINAL_PENALTY
    (waived for an absolutive after the negation a-/an-), and a word read as a
    final pays for the reading that allows it (FINAL_W): kanyA-aham would need
    the noun aha. After a preverb member a verbal form costs
    PREVERB_VERBAL_PENALTY more (anu-patati is the verb anupatati). Where the
    printed spelling is no word or member, the kosha's other spelling is
    tried: anusvara for the class nasal before a velar, palatal or retroflex
    stop (taraMga, DanaMjaya), ``ttr`` / ``ttv`` for ``tr`` / ``tv`` (pattra).

    Words never cross a printed space; only when a chunk cannot be read at
    all is it tried joined to a neighbour (whole chunks only), and the slow
    ``Morph.is_pada(derive=True)`` is allowed for the stretch. Before that,
    the derivation is already tried for words the kosha lacks that end a
    chunk or stand before a vowel (sTApitas, viBAvayAmi), for a word that
    ends in a secondary suffix + ending anywhere (anityatvAt, SUnyatAyAm,
    `_derivative_tail`), and for a word that begins like a preverb anywhere
    (saYjanayaMs tatra); interrogative + cit / cana is read as one word
    (kaScit). A word with a visarga inside or beginning with api- is not
    derived (antaHpravizwam, apy avapAtayadBiH). Anusvara before a stop inside a chunk counts as the class nasal;
    candrabindu (~) is dropped, jihvamuliya and upadhmaniya (Z, V) are read
    as visarga, an avagraha printed apart from its word is joined to it (the
    token's surface is then the word without the avagraha), and an avagraha
    that starts the line is read as a.

Scores (natural-log space; all weights are the constants below)
    word:   W_FORM * (log P(form) - W_TAGNORM * log P(tag)), i.e. log P(form | tag),
            + W_LEMMA * log P(lemma) + W_PRIOR * prior of the best reading
            with that tag + W_TAG * log P(tag | previous tag) + WORD_PENALTY
            (+ UNSEEN_FORM_PENALTY for a form DCS never has, SHORT_PENALTY).
            Where the form is in the corpus reading table (`Freq.reading_counts`,
            forms seen 3 times or more) the lemma and prior terms are weighted
            W_READ_KEEP and W_READ_TAG * log P(tag | form) is added, so a
            homograph is read with the tags the corpus gives it.
            A secondary derivative whose base is a compound pays
            DERIVED_COMPOUND_PENALTY, one in -tva / -tA / -maya whose suffix
            part is itself a word DERIVED_CUT_PENALTY (DCS writes anaBijYa- tayA).
    member: W_STEM * log P(member) + W_LEMMA * log P(lemma) + W_PRIOR * prior
            + W_TAG * log P(CPD | previous tag) + MEMBER_PENALTY
            (+ SHORT_MEMBER_PENALTY for rare two-letter members, and for a
            pronoun log(member count / word count) of its form where that
            is negative: yat- is mostly the word yat printed solid)
    plus the penalty of the junction rule, a penalty for a printed layout
    that the convention of the text makes unlikely (two separate words
    printed solid after a vowel or anusvara, a compound broken by a space,
    a preverb printed solid with the next word read as a word of its own:
    PREVERB_SOLID_PENALTY, a vowel fusion splitting a printed chunk that is
    itself a common word, oM = A + Um: CHUNK_FUSION_PENALTY, a final m read
    from a class nasal printed before a space, tAn niboDa = tAm:
    P_M_NASAL_SPACE), the compound-final costs above, and
    log P(</s> | last tag) at the end.

    Every score depends on the text alone: the caches only remember what a
    pure function of a word returned, so the same text gets the same result
    whatever was segmented before.

Search
    A cheap first pass scores the lattice with frequencies only and finds,
    for every edge, the best estimated path through it; edges far below the
    best are dropped (PRUNE_MARGIN), words left to the slow derivation
    sooner (DERIVE_MARGIN), and unknown stretches are dropped unless needed
    (UNK_MARGIN). Only the surviving words are analysed. The k-best Viterbi then keeps k + STATE_K partial paths per
    state, one per token path (the same tokens reached with other tags keep
    only the best), and at most BEAM per position.

The readings of every token of a result are then ranked in context and
that score is written into ``Analysis.score``: where the corpus has the form
(`Freq.analysis_logp`), RANK_READING * log P(reading | form, tags of the
neighbouring tokens) leads, the other terms weighted RANK_READING_KEEP and
RANK_READING_PRIOR; otherwise prior, lemma frequency and fit of the tag with
the tags of the neighbours. Three rules of syntax are added: prohibitive
mA, a vocative after he / bhos, no pronoun or verb as a compound final; and
a reading that agrees in gender, case and number with a likely reading of a
neighbouring word gains RANK_AGREE (`_agreement`). Among the divisions
within SEG_AGREE_MARGIN of the best that cut the line at the same places, each
pair of neighbouring feminine singulars as first read adds SEG_AGREE (prekzaRA
nimnanABiH, not prekzaRAH).

A printed chunk that the best path reads as a pile of fragments (JUNK_PIECES
or more pieces, most of one or two letters and rare: ca | Um | pu- teH for
"computer") is searched again as one word or one unknown stretch
(`_junk_chunks`). The a- elided after -e / -o without a printed avagraha costs
P_AVAGRAHA_OMITTED_SPACE before a space (once in 1,283 such places in DCS dev).

`Segmenter.split_compound` divides one word into its compound members with
the same lattice, compound-internal edges only, and returns a division only
when every member is plausible (see its docstring).

Junction rules beyond the textbook ones: sas / ezas printed sa / eza before a
consonant (the pada is sas / ezas), bhos / bhagos / aghos before a voiced
letter (Bo rAjan), n left unassimilated as e-texts print it (tAn SAstra,
P_N_PLAIN), and pausa forms of a visarga or a stop inside a line before a
space (apaSyat acintayat).
"""

from __future__ import annotations

import csv
import math
import os
import re
from dataclasses import replace
from itertools import islice
from pathlib import Path
from typing import NamedTuple

from . import paths
from .freq import BOS, EOS, Freq, coarse_tag, get_freq
from .labels import GATI_WORDS
from .morph import compound_form, peel_prefix, split_indefinite
from .types import Analysis, Segmentation, Token

__all__ = [
    "Rule",
    "Segmenter",
    "audit_table",
    "build_index",
    "forward_rules",
    "join_words",
    "load_table",
]

# --------------------------------------------------------------------------- #
# Weights (log space). Tuned on eval/dcs_dev.jsonl; see tools/eval_segmenter.py.
# --------------------------------------------------------------------------- #

W_FORM = 1.0             # weight of log P(form) of a full word (DCS form table)
W_STEM = 1.0             # weight of log P(member) of a compound member (DCS stem table)
W_LEMMA = 0.3            # weight of log P(lemma) of the reading
W_PRIOR = 0.5            # weight of Morph's structural prior (Analysis.score)
W_TAG = 1.0              # weight of the tag-bigram log-probability
WORD_PENALTY = -5.0      # per full word: discourages chopping into short words
MEMBER_PENALTY = 0.0     # per non-final compound member
SHORT_PENALTY = -1.5     # extra for a word or member of one letter (a, A, i, u)
UNSEEN_FORM_PENALTY = -6.0  # a full word DCS never has as a form (mostly compounds DCS splits)
UNK_PENALTY = -25.0      # per unknown stretch
UNK_CHAR = -6.0          # per letter of an unknown stretch
UNK_TAG_LOGP = -3.0      # stands in for the tag transitions into and out of an unknown stretch
NOANALYSIS_PENALTY = -8.0  # a word the kosha lists but Morph.analyze gives no reading for
                           # (among them the kosha's neuter rows of stems in a long vowel)
BAD_FINAL_PENALTY = -10.0 # a compound ended by an indeclinable, absolutive or infinitive
                          # (a finite verb, a pronoun or a particle never ends one)
FINAL_W = 1.0             # a word ending a compound is charged FINAL_W * (log P(lemma) + prior)
                          # of its best reading that may end one, against its best reading
                          # (kanyA-aham read through the noun aha, not asmad)
UPASARGA_MEMBER_PENALTY = 0.0  # a preverb as a compound member (pra- arTI for prArTI)
PREVERB_VERBAL_PENALTY = -8.0  # a verb form or participle after a preverb member (anu- patati):
                               # it is the prefixed verb, derived by vidyut where it can be
PRONOUN_MEMBER_W = 1.0   # weight of the log-ratio a pronoun member is charged (_pronoun_member)
SHORT_MEMBER_PENALTY = -3.0  # a member of two letters DCS hardly has as a member (pa-, ni-, ta-)
SHORT_MEMBER_MIN = 50     # ... i.e. seen fewer than this many times as a member
RARE_MEMBER = 20          # a member seen fewer times than this in DCS is rare: if it is also a
                          # particle (ca-), an indeclinable the kosha lists as a stem (syAt-) or a
                          # word whose reading as a finite verb or an indeclinable leads its
                          # nominal readings by VERB_MEMBER_MARGIN (dadAti-, asti-, nAsti-), it
                          # is not taken as a member
VERB_MEMBER_MARGIN = 2.0
RARE_VERBAL_MEMBER = 10   # ... the tests for indeclinables and verbs (not particles) apply to
                          # members seen fewer times than this (samyak- is a member 15 times)
SPELLING_PENALTY = -0.5   # a word found only under the kosha's other spelling (taraMga, pattra)
CHUNK_FUSION_PENALTY = -3.0  # a vowel fusion that splits a printed chunk which is itself a
                             # word the corpus has (oM is om, not A + Um) ...
CHUNK_WORD_MIN = 10          # ... at least this many times
TIGHT_PENALTY = -3.0     # two separate words printed solid where the left one ends in a vowel,
                         # anusvara or visarga (texts put a space there)
STEM_SPACE_PENALTY = -16.0 # a compound broken by a space (hyphenated compounds)
DERIVE_AT_VOWEL = True   # also try the derivation for a word that ends before a vowel
DERIVE_MIN = 4           # shortest word the slow derivation is tried for
DERIVE_PENALTY = -3.0    # a word only Morph.is_pada(derive=True) accepts
DERIVED_COMPOUND_PENALTY = -6.0  # a secondary derivative of a compound (cittanirmala-tA): the
                                 # compound and the derivative of its last member are read
DERIVED_CUT_PENALTY = -4.0  # a derivative in -tva / -tA / -maya whose suffix part is a word
                            # (anaBijYa- tayA): DCS writes the base as a member
VATI_CUT_PENALTY = -8.0  # the same for an adverb in -vat "like" (Sibivat): DCS writes Sibi vat
JOIN_PENALTY = -6.0      # a word read across a printed space (chunk joined to a neighbour)
W_TAGNORM = 1.0          # log P(form) - W_TAGNORM * log P(tag) is the emission log P(form | tag)
PREVERB_SOLID_PENALTY = -3.0  # a preverb read as a word of its own, printed solid with the next
PREFIX_DERIVE_ANYWHERE = True   # derive a preverb + word the kosha lacks inside a chunk too
PREFIX_DERIVE_PENALTY = -5.0  # a preverb + word the kosha does not list, derived by vidyut
TAGS_PER_WORD = 2        # distinct tags of a word kept as separate lattice edges
MAX_WORD = 32            # longest word or member tried, in letters
W_READ_TAG = 1.0         # weight of log P(tag | form) from the reading table in a word's emission
W_READ_KEEP = 0.5        # ... and the weight of the lemma and prior terms kept beside it
RANK_LEMMA = 0.6         # ranking the readings of a token: weight of log P(lemma)
RANK_PRIOR = 0.5         # ranking: weight of Morph's prior
RANK_TAG = 1.0           # ranking: weight of the tag bigrams with the neighbouring tokens
RANK_SYNTAX = 6.0        # ranking: a reading a rule of syntax calls for (see _rank_readings)
RANK_READING = 2.0       # ranking: weight of log P(reading | form, neighbouring tags)
                         # (Freq.analysis_logp), where the form is in the reading table
RANK_READING_KEEP = 0.1  # ... and the share of the lemma and tag terms kept beside it
RANK_READING_PRIOR = 0.1  # ... and the weight of Morph's prior beside it
RANK_AGREE = 1.0         # ranking: a reading that agrees in gender, case and number with a
                         # likely reading of a neighbouring word (see _agreement)
AGREE_MARGIN = 2.0       # ... likely: within this of that word's best reading
SEG_AGREE = 2.0          # a division gains this for each pair of neighbouring words that
                         # agree in gender, case and number (_agreeing_pairs) ...
SEG_AGREE_MARGIN = 4.0   # ... if it scores within this of the best division
SEG_AGREE_EXTRA = 2      # divisions looked at beyond k for it
NEG_PRONOUN_PENALTY = -4.0  # a demonstrative ending a compound after the negation (a-tasmin)
STATE_K = 3              # extra partial paths kept per state beyond k
PRUNE_MARGIN = 60.0      # edges whose best estimated path is this far below the best are dropped
DERIVE_MARGIN = 50.0     # words left to the slow derivation whose best estimated path is this far
                         # below are dropped
UNSEEN_MARGIN = 1e9      # the same for words DCS never has as a form
UNK_MARGIN = 30.0        # unknown stretches whose best estimated path is this far below are dropped
PRUNE_MIN_LEN = 0        # ... in lines of at least this many letters (shorter ones are not pruned)
C_WORD = -3.0            # estimate of reading, tag and transition terms of a word not yet analysed
C_STEM = -4.0            # the same for a compound member
C_TRANS = -2.0           # estimate of the tag transition of an analysed word or member
SPLIT_MEMBER_MIN = 3      # split_compound: a non-final member seen fewer times as a member ...
SPLIT_LEMMA_MIN = 10      # ... or a last member seen fewer times as a nominal lemma is junk
SPLIT_MIN_SCORE = -36.0   # ... and so is a division that scores lower than this
JUNK_PIECES = 3          # a chunk read as this many pieces or more, most of one or two
                         # letters, is junk: it is read as one word or one unknown stretch
JUNK_RARE = 100          # ... rare: seen fewer times than this as that word or member
BEAM = 120               # most partial paths kept per position (guard for long input)

_INDEFINITE_ENDS = ("cit", "cid", "cana", "api")


def _aux_forms() -> frozenset:
    """Perfect forms of as, BU and kf as printed after the -Am of a periphrastic perfect."""
    forms = """Asa AsatuH AsuH AsiTa AsaTuH Asiva Asima
        baBUva baBUvatuH baBUvuH baBUviTa baBUvaTuH baBUviva baBUvima
        cakAra cakratuH cakruH cakarTa cakraTuH cakara cakfva cakfma
        cakre cakrAte cakrire cakfze cakrATe cakfQve cakrivahe cakrimahe""".split()
    out = set(forms)
    for f in forms:
        if f.endswith("H"):
            out.update(f[:-1] + x for x in ("r", "s", "S", "z", ""))   # AsuH before a word
        if f.endswith("a"):
            out.add(f + "s")
    return frozenset(out)


_PERIPHRASTIC_AUX = _aux_forms()
_R_DOUBLING = re.compile(r"r([kKgGcCjJwWqQtTdDpPbBmnNRyvlSzs])\1")
# Pronoun stems whose case forms do not end a compound.
_PRONOUN_LEMMAS = frozenset((
    "asmad", "yuzmad", "tad", "etad", "idam", "adas", "yad", "kim", "tyad", "enad", "ena"))
# The forms in which those pronouns stand as non-final compound members (tadarTa,
# matkfte, tvadanya); any other form of theirs (te-, aham-) is not a member.
_PRONOUN_MEMBER_FORMS = frozenset((
    "tat", "tad", "etat", "etad", "yat", "yad", "mat", "mad", "tvat", "tvad", "asmat",
    "asmad", "yuzmat", "yuzmad", "idam", "kim", "adas", "tyat", "tyad"))
# Particles, conjunctions and pronominal adverbs: never a compound final, and not a
# member unless DCS has them as one (tat-, yat-, tatra-; see RARE_MEMBER).
_PARTICLES = frozenset((
    "ca", "eva", "iti", "na", "tu", "hi", "vA", "iva", "api", "u", "sma", "ha", "nu",
    "Kalu", "kila", "cit", "cana", "atha", "aTa", "yadi", "tadA", "yadA", "kadA",
    "sarvadA", "tatra", "yatra", "kutra", "tatas", "yatas", "kutas", "iha", "atra", "adya",
    "mA", "evam", "katham", "vE", "nanu", "aho", "he", "Bos", "ced", "cet", "yat", "tat",
    "punar", "tAvat", "yAvat", "nUnam", "uta", "atho", "yena", "tena", "kena", "yasmAt",
    "tasmAt"))
# First two letters of the preverbs (for the cheap test before a derivation).
# Preverbs: kept as members (sam- parivArya) where the preverb + word is no listed word and
# cannot be derived; UPASARGA_MEMBER_PENALTY makes the derived word win where it can be.
_UPASARGAS = frozenset((
    "pra", "parA", "apa", "sam", "anu", "ava", "nis", "nir", "dus", "dur", "vi", "A", "ni",
    "aDi", "api", "ati", "su", "ud", "ut", "aBi", "prati", "pari", "upa"))
_PREFIX_STARTS = frozenset(p[:2] for p in (
    "pra", "parA", "apa", "ava", "upa", "anu", "aDi", "api", "ati", "aBi", "prati", "pari",
    "vi", "ni", "nis", "nir", "niz", "nI", "dus", "dur", "duz", "du", "sam", "saM", "saY",
    "saN", "saR", "ud", "ut", "uc", "uj", "ul", "Av")) | frozenset(
    "A" + c for c in "kKgGcCjJwWqQtTdDnpPbBmyrlvSzsh")

# Penalties of junction rules that are grammatical but less usual in print.
P_AVAGRAHA_OMITTED = -1.0    # so 'pi printed sopi (DCS dev: 0 in 4 solid word ends in e / o, too few to set it)
P_AVAGRAHA_OMITTED_SPACE = -6.75  # so 'pi printed so pi, gate boDi read gate aboDi:
                                  # log((1 + .5) / (1282 + 1.5)), DCS dev
P_AY_AV_KEPT = -1.5          # e/E + vowel keeping its y (rare in classical print)
P_O_AV = -0.5                # o + vowel: either the a or the av spelling
P_PRAGRHYA = -2.0            # dual in I/U/e or the like standing in hiatus
P_HIATUS = -4.0              # two vowels left unjoined across a printed space (prose editions)
P_C_SINGLE = -0.5            # vowel + C printed without the doubling c
P_VISARGA_KEPT = -1.0        # visarga kept before c/S/s/z where it may assimilate
P_PAUSA_SPELLED = -1.0       # final s / r printed as such at the end of a line (sarvAs)
P_PAUSA_MIDLINE = -2.5       # pausa form inside a line (half-verse end, editorial)
P_COMPOUND_SK = -2.5         # s/z kept before k/p inside a compound (namaskAra, nizkAma)
P_M_KEPT = -1.5              # m printed before a consonant instead of anusvara
P_M_PAUSA_ANUSVARA = -0.5    # line-final m printed as anusvara
P_M_ANUSVARA_VOWEL = -1.5    # final m printed as anusvara before a vowel and a space (kaTaM etat)
P_O_BEFORE_F = -2.0          # -as printed -o before the vowel f (nEko fziH; the grammar has a f)
P_M_NASAL_SPACE = -3.0       # m printed as the class nasal before a space (tAn niboDa read tAm)
P_NASAL_ALT = -1.0           # stop + nasal written with the voiced stop instead of the nasal
P_H_PLAIN = -0.5             # stop + h without the h turning aspirate
P_S_PLAIN = -0.5             # t/n/k + S without S turning C
P_VOICED_PAUSA = -1.0        # a voiced stop at the end of a line
P_N_SHORT_SINGLE = -2.0      # n after a short vowel not doubled before a vowel
P_SAS = 0.5                  # bonus: sa / eza printed for sas / ezas before a consonant
P_N_PLAIN = -2.0             # n left unassimilated before c, t, l, S ... (e-text spelling)
P_BHOS_Y = -1.5              # bhos + vowel printed with its y kept (Boy atra)

# --------------------------------------------------------------------------- #
# Phonology
# --------------------------------------------------------------------------- #

VOWELS = "aAiIuUfFxXeEoO"
_VOWEL_SET = frozenset(VOWELS)
CONSONANTS = "kKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzsh"
_CONS_SET = frozenset(CONSONANTS)
LETTERS = frozenset(VOWELS + CONSONANTS + "MH'")
_VISARGA_SIGNS = frozenset("ZV")     # jihvamuliya, upadhmaniya
_VOICED_CONS = frozenset("gGNjJYqQRdDnbBmyrlvh")
_NASALS = frozenset("NYRnm")
_CLASS_NASALS = frozenset("NYRn")
_SHORT = frozenset("aiufx")
_LONG = {"a": "A", "i": "I", "u": "U", "f": "F", "x": "X"}
_CLASS = {"a": "a", "A": "a", "i": "i", "I": "i", "u": "u", "U": "u",
          "f": "f", "F": "f", "x": "x", "X": "x"}
_GUNA_A = {"i": "e", "u": "o", "f": "ar", "x": "al", "e": "E", "o": "O"}
_SEMIVOWEL = {"i": "y", "u": "v", "f": "r", "x": "l"}
_CLASS_NASAL = {**dict.fromkeys("kKgGN", "N"), **dict.fromkeys("cCjJY", "Y"),
                **dict.fromkeys("wWqQR", "R"), **dict.fromkeys("tTdDn", "n"),
                **dict.fromkeys("pPbBm", "m")}
_STOP_VOICED = {"k": "g", "w": "q", "t": "d", "p": "b"}
_STOP_NASAL = {"k": "N", "w": "R", "t": "n", "p": "m"}
_ASPIRATE = {"g": "G", "q": "Q", "d": "D", "b": "B"}
_VOICELESS_OF = {"g": "k", "q": "w", "d": "t", "b": "p"}


class Rule(NamedTuple):
    """One junction: ``first`` + ``second`` printed as ``left`` + ``right``.

    ``fused`` rules (vowel fusion) have one printed piece, held in ``left``,
    that both words share. ``second == ""`` is the end of a line (pausa).
    """

    first: str
    second: str
    left: str
    right: str
    fused: bool
    penalty: float
    space_only: bool = False     # only where the print has a space at the boundary
    solid_only: bool = False     # only where the print has no space there


def _rule(first: str, second: str, result: str, penalty: float = 0.0,
          space_only: bool = False, solid_only: bool = False) -> Rule:
    if " " in result:
        left, right = result.split(" ", 1)
        return Rule(first, second, left, right, False, penalty, space_only, solid_only)
    if second == "":
        return Rule(first, second, result, "", False, penalty)
    return Rule(first, second, result, "", True, penalty)


def _vowel_rules(l: str, r: str) -> list[tuple[str, float]]:
    """A word-final vowel ``l`` before ``r`` (a letter or "" for pausa)."""
    if r == "":
        return [(l, 0.0)]
    if r in _VOWEL_SET:
        if l in "aA":
            if r in "aA":
                merged = "A"
            elif r in "EO":
                merged = r
            else:
                merged = _GUNA_A[_CLASS.get(r, r)]
            return [(merged, 0.0)]
        if l in _CLASS:
            out = []
            if _CLASS.get(r) == _CLASS[l]:
                out.append((_LONG.get(_CLASS[l], l), 0.0))
            else:
                out.append((_SEMIVOWEL[_CLASS[l]] + " " + r, 0.0))
            if l in "IU":
                out.append((l + " " + r, P_PRAGRHYA))   # dual: kavI iti
            return out
        if l == "e":
            if r == "a":
                return [("e '", 0.0)]
            return [("a " + r, 0.0), ("ay " + r, P_AY_AV_KEPT), ("e " + r, P_PRAGRHYA)]
        if l == "o":
            if r == "a":
                return [("o '", 0.0)]
            return [("av " + r, P_O_AV), ("a " + r, P_O_AV)]
        if l == "E":
            return [("A " + r, 0.0), ("Ay " + r, P_AY_AV_KEPT)]
        if l == "O":
            return [("Av " + r, 0.0), ("A " + r, P_AY_AV_KEPT)]
        return []
    if r == "C":
        return [(l + " cC", 0.0), (l + " C", P_C_SINGLE)]
    return [(l + " " + r, 0.0)]


def _visarga_rules(first: str, r: str) -> list[tuple[str, float]]:
    """A word-final s or r (``first`` = vowel + s/r) before ``r``."""
    v, kind = first[0], first[1]
    if r == "":
        # in pausa the visarga; some e-texts keep the s / r as the dictionary spells it
        return [(v + "H", 0.0), (first, P_PAUSA_SPELLED)]
    out: list[tuple[str, float]] = []
    if kind == "s" and v == "a":
        if r == "a":
            out += [("o '", 0.0)]
        elif r in _VOWEL_SET:
            out.append(("a " + r, 0.0))
        elif r in _VOICED_CONS:
            out.append(("o " + r, 0.0))
    elif kind == "s" and v == "A":
        if r in _VOWEL_SET or r in _VOICED_CONS:
            out.append(("A " + r, 0.0))
    else:
        if r == "r":
            out.append((_LONG.get(v, v) + " r", 0.0))
        elif r in _VOWEL_SET or r in _VOICED_CONS:
            out.append((v + "r " + r, 0.0))
    if r in "kKpP":
        out.append((v + "H " + r, 0.0))
        out.append((v + "s " + r, P_COMPOUND_SK))       # namaskAra
        if v not in "aA":
            out.append((v + "z " + r, P_COMPOUND_SK))   # nizkAma, catuzpada
    elif r in "cC":
        out += [(v + "S " + r, 0.0), (v + "H " + r, P_VISARGA_KEPT)]
    elif r in "wW":
        out += [(v + "z " + r, 0.0), (v + "H " + r, P_VISARGA_KEPT)]
    elif r in "tT":
        out += [(v + "s " + r, 0.0), (v + "H " + r, P_VISARGA_KEPT)]
    elif r in "Szs":
        out += [(v + r + " " + r, 0.0), (v + "H " + r, P_VISARGA_KEPT)]
    elif r in _VOWEL_SET or r in _VOICED_CONS:
        out.append((v + "H " + r, P_PAUSA_MIDLINE))     # kAryaH iti
    return out


def _m_rules(r: str) -> list[tuple[str, float]]:
    if r == "":
        return [("m", 0.0), ("M", P_M_PAUSA_ANUSVARA)]
    if r in _VOWEL_SET:
        return [("m " + r, 0.0)]
    out = [("M " + r, 0.0)]
    if r in _CLASS_NASAL and r != "m":
        out.append((_CLASS_NASAL[r] + " " + r, 0.0))    # saYjaya, tannimittam
    out.append(("m " + r, 0.0 if r == "m" else P_M_KEPT))
    return out


def _n_rules(first: str, r: str) -> list[tuple[str, float]]:
    """``first`` = vowel + n."""
    v = first[0]
    if r == "":
        return [(first, 0.0)]
    if r in _VOWEL_SET:
        if v in _SHORT:
            return [(v + "nn " + r, 0.0), (v + "n " + r, P_N_SHORT_SINGLE)]
        return [(v + "n " + r, 0.0)]
    out = _n_assimilated(v, r)
    if r in _N_ASSIMILATES:
        out.append((v + "n " + r, P_N_PLAIN))      # e-text spelling: tAn SAstra, mahAn lABaH
    return out


_N_ASSIMILATES = frozenset("cCwWtTjJqQlS")


def _n_assimilated(v: str, r: str) -> list[tuple[str, float]]:
    if r in "cC":
        return [(v + "MS " + r, 0.0)]
    if r in "wW":
        return [(v + "Mz " + r, 0.0)]
    if r in "tT":
        return [(v + "Ms " + r, 0.0)]
    if r in "jJ":
        return [(v + "Y " + r, 0.0)]
    if r in "qQ":
        return [(v + "R " + r, 0.0)]
    if r == "l":
        return [(v + "l l", 0.0), (v + "M l", 0.0), (v + "Ml l", 0.0)]
    if r == "S":
        return [(v + "Y C", 0.0), (v + "Y S", P_S_PLAIN), (v + "Y cC", P_S_PLAIN)]
    return [(v + "n " + r, 0.0)]


def _stop_rules(stop: str, r: str) -> list[tuple[str, float]]:
    """A pada-final stop k, w, t or p before ``r``."""
    voiced, nasal = _STOP_VOICED[stop], _STOP_NASAL[stop]
    if r == "":
        return [(stop, 0.0), (voiced, P_VOICED_PAUSA)]
    if r in _VOWEL_SET:
        return [(voiced + " " + r, 0.0)]
    if r in _NASALS:
        return [(nasal + " " + r, 0.0), (voiced + " " + r, P_NASAL_ALT)]
    if r == "h":
        return [(voiced + " " + _ASPIRATE[voiced], 0.0), (voiced + " h", P_H_PLAIN)]
    if stop == "t":
        if r in "cC":
            return [("c " + r, 0.0)]
        if r in "jJ":
            return [("j " + r, 0.0)]
        if r in "wW":
            return [("w " + r, 0.0)]
        if r in "qQ":
            return [("q " + r, 0.0)]
        if r == "l":
            return [("l l", 0.0)]
        if r == "S":
            return [("c C", 0.0), ("c S", P_S_PLAIN)]
    if r == "S":
        return [(stop + " S", 0.0), (stop + " C", P_S_PLAIN)]
    if r in _VOICED_CONS:
        return [(voiced + " " + r, 0.0)]
    return [(stop + " " + r, 0.0)]


def _firsts() -> list[str]:
    out = list(VOWELS)
    out += [v + k for v in VOWELS for k in "sr"]
    out += [v + "n" for v in VOWELS]
    out += ["k", "w", "t", "p", "m", "N"]
    return out


def forward_rules() -> list[Rule]:
    """Every junction rule of the grammar written here."""
    rules: list[Rule] = []
    seconds = list(VOWELS) + list(CONSONANTS) + [""]
    for first in _firsts():
        for second in seconds:
            if len(first) == 1 and first in _VOWEL_SET:
                outs = _vowel_rules(first, second)
            elif len(first) == 2 and first[1] in "sr":
                outs = _visarga_rules(first, second)
            elif len(first) == 2 and first[1] == "n":
                outs = _n_rules(first, second)
            elif first == "m":
                outs = _m_rules(second)
            elif first == "N":
                if second in _VOWEL_SET:
                    outs = [("NN " + second, 0.0), ("N " + second, P_N_SHORT_SINGLE)]
                else:
                    outs = [("N" + (" " + second if second else ""), 0.0)]
            else:
                outs = _stop_rules(first, second)
            for result, pen in outs:
                rules.append(_rule(first, second, result, pen))
            if first in _STOP_VOICED and second and (second in _VOWEL_SET
                                                     or second in _VOICED_CONS):
                # pausa form of a stop inside a line (apaSyat acintayat), only before a space
                rules.append(_rule(first, second, first + " " + second, P_PAUSA_MIDLINE, True))
            if first in _VOWEL_SET and second in _VOWEL_SET:
                # editorial hiatus: a vowel left unjoined before a printed space
                rules.append(_rule(first, second, first + " " + second, P_HIATUS, True))
            if (second == "a" and (first in ("e", "o") or first == "as")):
                # the elided a- with no avagraha printed (so pi / sopi): DCS dev has it
                # once in 1,283 word ends in e / o before a space, never in 4 printed solid
                rules.append(_rule(first, second, first[0].replace("a", "o") + " ",
                                   P_AVAGRAHA_OMITTED_SPACE, space_only=True))
                rules.append(_rule(first, second, first[0].replace("a", "o") + " ",
                                   P_AVAGRAHA_OMITTED, solid_only=True))
            if first == "m" and second in _VOWEL_SET:
                # final m printed as anusvara before a vowel (kaTaM etat), a printer's habit
                rules.append(_rule(first, second, "M " + second, P_M_ANUSVARA_VOWEL, True))
            if first == "as" and second in "fFxX":
                # -as before the vowel r printed as before a voiced consonant (nEko fziH)
                rules.append(_rule(first, second, "o " + second, P_O_BEFORE_F, True))
    # bhos, bhagos, aghos before a vowel or a voiced consonant (8.3.17, 8.3.22): the s
    # becomes y, which is dropped (Bo rAjan, Bo atra; rarely Boy atra)
    for word in _BHOS:
        for second in VOWELS + "".join(sorted(_VOICED_CONS)):
            rules.append(_rule(word, second, word[:-1] + " " + second))
            if second in _VOWEL_SET:
                rules.append(_rule(word, second, word[:-1] + "y " + second, P_BHOS_Y))
    return rules


_BHOS = ("Bos", "Bagos", "aGos")
_NEGATABLE = frozenset(("tad", "etad", "idam", "adas"))
_NEGATION = frozenset(("a", "an"))
# Interjections a vocative follows; tenses of the verb after prohibitive mA.
_VOCATIVE_PARTICLES = frozenset(("he", "Bos", "ayi", "aye", "are", "re", "aho", "hA", "ho"))
_PROHIBITIVE_TENSES = frozenset(("lot", "lun", "vidhilin"))


def load_table(path: os.PathLike | str | None) -> list[tuple[str, str, str]]:
    """Rows (first, second, result) of vidyut's sandhi table; [] if it is missing."""
    if path is None or not Path(path).is_file():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return [(r["first"], r["second"], r["result"]) for r in csv.DictReader(f)]


def _expand_first(first: str) -> list[str]:
    """The ``first`` values of `forward_rules` that a table's ``first`` covers."""
    if first in ("s", "r"):
        return [v + first for v in VOWELS]
    if first == "n":
        return [v + "n" for v in VOWELS]
    return [first]


def _table_rule(first: str, second: str, result: str) -> Rule | None:
    """A table row as a Rule in the scheme used here (None if it does not fit)."""
    if any(ch not in LETTERS and ch != " " for ch in result):
        return None                     # '~l l': nasalised l is not SLP1 text
    if first in ("s",) and second == "" and result == "H":
        return None                     # covered by every vowel + s
    if first == "n":
        # The table's n rules print the n's replacement only; the vowel before it
        # is in the forward rules' "first". Prefix nothing: handled by forward rules.
        return None
    return _rule(first, second, result)


def audit_table(rows: list[tuple[str, str, str]]) -> dict[str, list]:
    """Compare vidyut's table with `forward_rules`.

    Returns ``{"extra": rows the grammar here does not produce,
    "missing_firsts": word endings the table has no rule for}``. A table row
    for a bare ``s`` / ``r`` / ``n`` stands for that letter after any vowel.
    """
    mine = {(r.first, r.second, (r.left + r.right) if r.fused or r.second == ""
             else r.left + " " + r.right) for r in forward_rules()}
    extra = []
    for first, second, result in rows:
        ok = False
        for f in _expand_first(first):
            want = result
            if first in ("s", "r", "n") and f != first:
                want = f[0] + result        # the table leaves the vowel out
            if (f, second, want) in mine:
                ok = True
                break
        if not ok:
            extra.append((first, second, result))
    table_firsts = {f for row in rows for f in _expand_first(row[0])}
    missing = sorted(set(_firsts()) - table_firsts)
    return {"extra": extra, "missing_firsts": missing}


# Table rows found wrong by the audit; never used.
_BAD_TABLE_ROWS = frozenset({("n", "S", "c C"), ("n", "h", "d D")})


def build_index(rules: list[Rule]) -> dict[str, list[Rule]]:
    """Rules keyed by their printed result with the space removed."""
    index: dict[str, list[Rule]] = {}
    seen = set()
    for r in rules:
        key = (r.first, r.second, r.left, r.right, r.fused, r.space_only, r.solid_only)
        if key in seen:
            continue
        seen.add(key)
        index.setdefault(r.left + r.right, []).append(r)
    return index


def join_words(left: str, right: str) -> list[str]:
    """Every printed form of ``left`` + ``right`` under `forward_rules`, best first.

    Fused vowels are printed solid, other junctions with a space. ``right``
    may be "" for the end of a line. Meant for tests and for checking rules.
    """
    out = []
    for r in sorted(forward_rules(), key=lambda r: -r.penalty):
        if not left.endswith(r.first):
            continue
        if r.second:
            if not right.startswith(r.second):
                continue
        elif right:
            continue
        head = left[: len(left) - len(r.first)]
        tail = right[len(r.second):]
        if r.fused or not r.second:
            out.append(head + r.left + tail)
        else:
            out.append(head + r.left + " " + r.right + tail)
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------- #
# The segmenter
# --------------------------------------------------------------------------- #

class _Edge(NamedTuple):
    pada: str
    kind: str            # "w" word, "s" compound member, "u" unknown
    end: int             # end of this token's print (exclusive, in the spaceless line)
    new_s: int           # where the next word's own print continues
    new_pre: str         # letters of the next word fixed by the rule
    next_start: int      # where the next token's print starts
    penalty: float       # rule + layout penalties
    readings: tuple | None  # ((tag, emission, final cost, after preverb), ...) best first;
                               # the final cost is what ending a compound costs (None:
                               # impossible), "after preverb" what it costs more after a
                               # preverb member (a verbal form there is the prefixed verb);
                               # None until the edge survives pruning and is analysed
    cheap: float = 0.0   # estimate of the emission used for pruning (see PRUNE_MARGIN)
    derive: bool = False  # the slow derivation may be tried for this word


class _Entry(NamedTuple):
    score: float
    seq: int
    parent: _Entry | None
    edge: _Edge | None
    tag: str
    start: int           # start of this token's print
    next_start: int
    sig: int = 0         # identifies the token path (same tokens, same sig), whatever the tags


_PROSE_SPACING_MIN = 2   # a line with at least this many chunks uses spaces between words


class Segmenter:
    """k-best lattice segmenter. See the module docstring."""

    CACHE_WORDS = 100_000       # entries of one cache; past that the older half goes

    def __init__(self, morph=None, freq: Freq | None = None, data_dir=None):
        if morph is None:
            from .morph import Morph
            morph = Morph(data_dir)
        self.morph = morph
        self.freq = freq if freq is not None else get_freq(data_dir)
        base = Path(data_dir) if data_dir else paths.data_dir()
        table = load_table(base / "vidyut" / "sandhi" / "rules.csv")
        rules = forward_rules()
        for first, second, result in table:
            if (first, second, result) in _BAD_TABLE_ROWS:
                continue
            r = _table_rule(first, second, result)
            if r is not None:
                rules.append(r)
        self.rules = rules
        self.index = build_index(rules)
        self._maxkey = max(len(k) for k in self.index)
        self._word: dict[str, tuple | None] = {}
        self._stem: dict[str, tuple | None] = {}
        self._derived: dict[str, tuple | None] = {}
        self._tag_cache: dict[tuple[str, str], float] = {}
        self._pada: dict[str, bool] = {}
        self._member: dict[str, bool] = {}
        self._cheap: dict[tuple[str, bool], tuple] = {}
        self._neg_cache: dict[str, bool] = {}

    def trim_caches(self) -> None:
        """Drop the older half of a cache that is full. `segment` calls it between lines.

        The caches hold what pure functions of a word returned, so only time is lost.
        """
        for cache in (self._word, self._stem, self._derived, self._pada, self._member,
                      self._cheap, self._neg_cache):
            if len(cache) > self.CACHE_WORDS:
                for key in list(islice(cache, (len(cache) + 1) // 2)):
                    del cache[key]

    # -- scoring helpers ------------------------------------------------- #

    def _tag(self, tag: str, prev: str) -> float:
        key = (prev, tag)
        v = self._tag_cache.get(key)
        if v is None:
            if tag == "UNK" or prev == "UNK":
                v = UNK_TAG_LOGP
            else:
                v = self.freq.tag_logp(tag, prev)
            self._tag_cache[key] = v
        return v

    def _reading_score(self, a: Analysis) -> float:
        return W_LEMMA * self.freq.lemma_logp(a.lemma, a.pos) + W_PRIOR * a.score

    def _word_info(self, pada: str, derive: bool = False) -> tuple | None:
        """((tag, emission, final cost, after preverb), ...) of a full word, or None.

        Accepted are words `Morph.is_pada` knows, an interrogative written with
        cit / cana / api (kaScit), and, as the second tier, a word that is a
        preverb + a known word and that `Morph.is_pada(derive=True)` derives
        (praklidyate). ``derive`` allows the slow check for any word.
        """
        cache = self._derived if derive else self._word
        if pada in cache:
            return cache[pada]
        info = None
        extra = 0.0
        ok = self._is_pada(pada)
        if not ok and pada_may_be_indefinite(pada):
            ok = bool(self.morph.analyze(pada))
        if (not ok and len(pada) >= 5 and pada[:2] in _PREFIX_STARTS
                and any(self.morph.is_pada(rest) for _, rest in peel_prefix(pada))):
            ok = self.morph.is_pada(pada, derive=True)
            extra = PREFIX_DERIVE_PENALTY
        if not ok and derive and len(pada) >= 3:
            ok = self.morph.is_pada(pada, derive=True)
            extra = DERIVE_PENALTY
        if ok:
            base = W_FORM * self.freq.form_logp(pada) + WORD_PENALTY + extra
            if self.freq.form_count(pada) == 0:
                base += UNSEEN_FORM_PENALTY
            if len(pada) == 1:
                base += SHORT_PENALTY
            best: dict[str, float] = {}
            plain = -1e18                        # best FINAL_W-weighted reading of the word
            final: dict[str, float] = {}         # the same, per tag, among readings that may
                                                 # end a compound
            noun: dict[str, float] = {}          # ... and among those, nouns (not verbal)
            for a in self.morph.analyze(pada):
                tag = coarse_tag(a.pos, a.case, a.number)
                sc = self._reading_score(a)
                if self._compound_base(a):
                    sc += DERIVED_COMPOUND_PENALTY
                elif self._suffix_word(a):
                    sc += VATI_CUT_PENALTY if a.raw.piece == "vati" else DERIVED_CUT_PENALTY
                if tag not in best or sc > best[tag]:
                    best[tag] = sc
                fw = FINAL_W * (self.freq.lemma_logp(a.lemma, a.pos) + a.score)
                plain = max(plain, fw)
                f = _final_cost(a)
                if f is not None and (tag not in final or fw + f > final[tag]):
                    final[tag] = fw + f
                if (f is not None and a.pos == "nominal"
                        and (tag not in noun or fw + f > noun[tag])):
                    noun[tag] = fw + f
            if best:
                dist = self._tag_dist(pada) if W_READ_TAG else None
                if dist is not None:
                    # the corpus knows the readings of this form: log P(tag | form) leads
                    unseen = dist.get(None)
                    best = {t: W_READ_TAG * dist.get(t, unseen) + W_READ_KEEP * sc
                            for t, sc in best.items()}
                ranked = sorted(best.items(), key=lambda kv: -kv[1])[:TAGS_PER_WORD]
                info = tuple((t, base + sc - W_TAGNORM * self._tag_uni(t),
                              final[t] - plain if t in final else None,
                              max(noun.get(t, -1e18) - final[t], PREVERB_VERBAL_PENALTY)
                              if t in final else 0.0)
                             for t, sc in ranked)
            else:
                info = (("IND", base + NOANALYSIS_PENALTY - W_TAGNORM * self._tag_uni("IND"),
                         BAD_FINAL_PENALTY, 0.0),)
        cache[pada] = info
        return info

    def _compound_base(self, a: Analysis) -> bool:
        """True if ``a`` is a secondary derivative whose base is no single stem
        (cittanirmala-tA): the lattice should read the compound and the derivative
        of its last member (citta- nirmalatAyAm)."""
        raw = a.raw
        if getattr(raw, "kind", None) != "taddhita" or not isinstance(raw.base, str):
            return False
        base = raw.base
        for b in (base, base[1:] if base[:1] == "a" else None,
                  base[2:] if base[:2] == "an" else None):
            if b and len(b) >= 2 and (self.morph.is_stem(b)
                                      or self.morph.is_stem(compound_form(b) or b)):
                return False
        return True

    def _suffix_word(self, a: Analysis) -> bool:
        """True if ``a`` is an abstract or a derivative in -maya whose suffix part is
        itself a word (anaBijYa-tayA, dvija-tvam): the corpus writes base- suffix."""
        raw = a.raw
        if (getattr(raw, "kind", None) != "taddhita" or raw.piece not in _CUT_SUFFIXES
                or not isinstance(raw.cut, int) or raw.cut <= 0):
            return False
        return self._is_pada(a.pada[raw.cut:])

    def _tag_dist(self, form: str) -> dict | None:
        """log P(tag | form) from the reading table (key None: a tag not seen with it)."""
        counts = self.freq.reading_counts(form)
        if not counts:
            return None
        by_tag: dict = {}
        for (_, tag), c in counts.items():
            by_tag[tag] = by_tag.get(tag, 0) + c
        denom = math.log(sum(counts.values()) + 0.5 * (len(counts) + 1))
        out = {t: math.log(c + 0.5) - denom for t, c in by_tag.items()}
        out[None] = math.log(0.5) - denom
        return out

    def _tag_uni(self, tag: str) -> float:
        v = self._tag_cache.get((None, tag))
        if v is None:
            v = self.freq.tag_logp(tag)
            self._tag_cache[(None, tag)] = v
        return v

    def _stem_info(self, stem: str) -> tuple | None:
        if stem in self._stem:
            return self._stem[stem]
        info = None
        if self._member_ok(stem):
            base = W_STEM * self.freq.stem_logp(stem) + MEMBER_PENALTY + self._short_member(stem)
            base += self._pronoun_member(stem)
            if stem in _UPASARGAS:
                base += UPASARGA_MEMBER_PENALTY
            readings = self.morph.stem_analyses(stem)
            if readings:
                s = max(self._reading_score(a) for a in readings)
            else:
                s = NOANALYSIS_PENALTY
            info = (("CPD", base + s, 0.0, 0.0),)
        self._stem[stem] = info
        return info

    # -- lattice --------------------------------------------------------- #

    def _prepare(self, text: str):
        """Spaceless letters, offsets into ``text``, and chunk ends."""
        letters, offs, space_before = [], [], []
        pending_space = True
        for i, ch in enumerate(text):
            if ch in LETTERS or ch in _VISARGA_SIGNS:
                if ch in _VISARGA_SIGNS:
                    ch = "H"            # jihvamuliya / upadhmaniya: visarga before k / p
                if (letters and letters[-1] == "'" and pending_space):
                    pending_space = False  # an avagraha printed apart from its word (so ' pi)
                letters.append(ch)
                offs.append(i)
                space_before.append(pending_space)
                pending_space = False
            elif ch == "~":
                pass                    # candrabindu: marks the letter before it, no break
            else:
                pending_space = True
        if letters and letters[0] == "'":
            letters[0] = "a"            # a line that starts with an avagraha ('pi = api)
        n = len(letters)
        # Anusvara before a stop or nasal of the same chunk is the class nasal
        # (saMjaya = saYjaya); the kosha spells it so. One letter for one.
        for i in range(n - 1):
            if letters[i] == "M" and not space_before[i + 1] and letters[i + 1] in _CLASS_NASAL:
                letters[i] = _CLASS_NASAL[letters[i + 1]]
        chunk_end = [n] * (n + 1)
        # chunk_end[i]: first position > i that starts a new chunk (or n).
        for i in range(n):
            j = i + 1
            while j < n and not space_before[j]:
                j += 1
            chunk_end[i] = j
        return "".join(letters), offs, space_before + [True], chunk_end

    def _periphrastic(self, line: str, space: list, chunk_end: list) -> tuple[list, list]:
        """``space`` and ``chunk_end`` with each periphrastic perfect printed in two
        chunks made one (tarkayAm Asa, IkzAM cakre: A. 3.1.35-40, kf, BU and as after
        -Am in the perfect). The two chunks are joined when the second is a perfect
        form of as, BU or kf and the joined word is one the morphology accepts.
        """
        n = len(line)
        starts = [i for i in range(n) if space[i]] + [n]
        joins = []
        for a, b, c in zip(starts, starts[1:], starts[2:]):
            left, right = line[a:b], line[b:c]
            if len(left) < 5 or left[-2:] not in ("Am", "AM") or right not in _PERIPHRASTIC_AUX:
                continue
            joined = left[:-1] + ("m" if right[0] in _VOWEL_SET else left[-1]) + right
            if self.morph.is_pada(_pausa_to_pada(joined)):
                joins.append(b)
        if not joins:
            return space, chunk_end
        space = list(space)
        for b in joins:
            space[b] = False
        chunk_end = [n] * (n + 1)
        for i in range(n):
            j = i + 1
            while j < n and not space[j]:
                j += 1
            chunk_end[i] = j
        return space, chunk_end

    def _word_chunks(self, line: str, space) -> dict:
        """{end: start} of the printed chunks that are one word the corpus has at least
        CHUNK_WORD_MIN times (in pausa: oM = om)."""
        out = {}
        n = len(line)
        i = 0
        while i < n:
            j = i + 1
            while j < n and not space[j]:
                j += 1
            pada = _pausa_to_pada(line[i:j])
            if (j - i >= 2 and self.freq.form_count(pada) >= CHUNK_WORD_MIN
                    and self._is_pada(pada)):
                out[j] = i
            i = j
        return out

    def _edges(self, pos: int, pre: str, ctx, derive_ranges) -> list[_Edge]:
        """Word and member edges from position ``pos`` with ``pre`` fixed by the last rule."""
        line, space, chunk_end, spaced, _, word_chunks = ctx
        n = len(line)
        edges: dict[tuple, _Edge] = {}
        cend = chunk_end[pos] if pos < n else n
        if pos < n and space[pos]:
            cend = chunk_end[pos]
        limit = min(cend, pos + MAX_WORD)
        maxkey = self._maxkey
        for m in range(pos, limit):
            if m >= n:
                break
            body = pre + line[pos:m]
            for j in range(1, maxkey + 1):
                if m + j > n:
                    break
                rules = self.index.get(line[m:m + j])
                if not rules:
                    continue
                for r in rules:
                    if r.fused:
                        end = m + len(r.left)
                        # the right word goes on after the fused vowel, in the same chunk
                        if end >= cend or r.second == "":
                            continue
                        new_s, new_pre, next_start = end, r.second, m
                        boundary_space = False
                        if word_chunks and word_chunks.get(cend, n) <= pos:
                            # a printed chunk that is one common word (oM) is not two
                            # words fused (A + Um)
                            r = r._replace(penalty=r.penalty + CHUNK_FUSION_PENALTY)
                    else:
                        lend = m + len(r.left)
                        if lend > cend:
                            continue
                        if r.second == "":
                            if lend != n:       # pausa only at the end of the line
                                continue
                            new_s, new_pre, next_start = n, "", n
                            boundary_space = True
                        else:
                            rend = lend + len(r.right)
                            if rend > n:
                                continue
                            # no space inside the right part
                            if any(space[j] for j in range(lend + 1, rend)):
                                continue
                            if lend >= n:
                                continue
                            boundary_space = space[lend]
                            if r.space_only and not boundary_space:
                                continue
                            if r.solid_only and boundary_space:
                                continue
                            next_start = lend
                            if r.right == r.second:
                                new_s, new_pre = lend, ""
                            else:
                                new_s, new_pre = rend, r.second
                        end = lend
                    stem_part = body + r.first
                    if not stem_part:
                        continue
                    self._add_candidates(edges, stem_part, r, end, new_s, new_pre, next_start,
                                         boundary_space, spaced, pos, n, derive_ranges)
        return list(edges.values())

    def _add_candidates(self, edges, word, r: Rule, end, new_s, new_pre, next_start,
                        boundary_space, spaced, pos, n, derive_ranges):
        """Add the edges for ``word`` ending under rule ``r`` (word and member readings).

        Only cheap tests are made here (`Morph.is_pada`, `Morph.is_stem`); the
        readings are looked up for the edges that survive pruning (`_resolve`).
        """
        forms = [word]
        if r.first in ("t", "k", "w", "p"):
            forms.append(word[:-1] + _STOP_VOICED[r.first])
        if "r" in word:
            # a consonant doubled after r (A. 8.4.46: varttate, muhUrtta)
            single = _R_DOUBLING.sub(r"r\1", word)
            if single != word:
                forms.append(single)
        at_end = new_s >= n and r.second == ""
        tight_vowel = (not r.fused and not boundary_space and r.second != ""
                       and (not r.left or r.left[-1] in "aAiIuUfFxXeEoOMH" or r.first == "m"))
        base_pen = r.penalty
        if r.first == "m" and boundary_space and r.left in _CLASS_NASALS:
            # before a space a final m is printed as anusvara; a printed class nasal is
            # that nasal (tAn niboDa: tAn, not tAm), or a stop nasalised (tan na: tat)
            base_pen += P_M_NASAL_SPACE
        word_pen = base_pen + (TIGHT_PENALTY if tight_vowel and spaced else 0.0)
        if word in _UPASARGAS and word != "api" and not boundary_space and r.second:
            # a preverb printed solid with what follows is part of that word (upagacCan,
            # saYjanayan), not a word of its own (karmapravacanIya)
            word_pen += PREVERB_SOLID_PENALTY
        may_derive = (boundary_space or (DERIVE_AT_VOWEL and r.second in _VOWEL_SET)
                      or bool(derive_ranges and any(a <= pos and end <= b
                                                    for a, b in derive_ranges)))
        # sas / ezas printed sa / eza before a consonant (6.1.132): the pada is sas / ezas
        sas = (r.first == "a" and r.second and r.second in _CONS_SET and word in ("sa", "eza")
               and self._is_pada(word + "s"))
        # full words; the kosha's other spelling only when the printed one is not a word
        derived = False
        for form, extra in self._spellings(forms):
            if sas and form == word:
                continue
            if derived and not extra:
                continue            # the derivation reads the pausa variants of the word alike
            status, cheap = self._word_cheap(form, may_derive)
            if status is None:
                continue
            key = (form, "w", end, new_s, new_pre)
            pen = word_pen + extra
            old = edges.get(key)
            if old is None or old.penalty < pen:
                edges[key] = _Edge(form, "w", end, new_s, new_pre, next_start, pen, None,
                                   cheap, status == "derive")
            if status == "known":
                break
            derived = derived or status == "derive"
        if sas:
            form = word + "s"
            # the corpus spells the pronoun either way; score it by the better spelling
            bonus = max(0.0, W_FORM * (self.freq.form_logp(word) - self.freq.form_logp(form)))
            key = (form, "w", end, new_s, new_pre)
            edges[key] = _Edge(form, "w", end, new_s, new_pre, next_start,
                               base_pen + P_SAS + bonus, None, self._form_cheap(form) + bonus)
        # compound members: never at the end of a line
        if r.second == "" or at_end:
            return
        for form, extra in self._spellings(forms):
            if self._member_ok(form):
                pen = base_pen + extra + (STEM_SPACE_PENALTY if boundary_space else 0.0)
                key = (form, "s", end, new_s, new_pre)
                old = edges.get(key)
                if old is None or old.penalty < pen:
                    edges[key] = _Edge(form, "s", end, new_s, new_pre, next_start, pen, None,
                                       self._stem_cheap(form))
                break

    @staticmethod
    def _spellings(forms: list[str]):
        """``forms`` with penalty 0, then the kosha's other spellings of them.

        The kosha writes some words with anusvara before a stop (taraMga,
        SaMkara, DanaMjaya) and others with the class nasal (kaRWa), and
        ``pattra`` / ``sattva`` with the doubled t; the line has the class
        nasal (see `_prepare`) and either t.
        """
        out = [(f, 0.0) for f in forms]
        seen = set(forms)
        for f in forms:
            for alt in _alt_spellings(f):
                if alt not in seen:
                    seen.add(alt)
                    out.append((alt, SPELLING_PENALTY))
        return out

    def _is_pada(self, form: str) -> bool:
        v = self._pada.get(form)
        if v is None:
            v = self._pada[form] = self.morph.is_pada(form)
        return v

    def _member_ok(self, form: str) -> bool:
        """True if ``form`` may stand as a non-final compound member.

        `Morph.is_stem` must accept it, and it must not be a particle (ca-,
        eva-), a pronoun in a form other than its compound form (te-, but
        tat-), or a finite verb the corpus never has as a member (dadAti-).
        """
        v = self._member.get(form)
        if v is not None:
            return v
        v = self.morph.is_stem(form)
        rare = self.freq.stem_count(form) < RARE_MEMBER
        if v and rare and form in _PARTICLES:
            v = False
        if v and form not in _PRONOUN_MEMBER_FORMS:
            readings = self.morph.stem_analyses(form)
            if readings and all(a.lemma in _PRONOUN_LEMMAS for a in readings):
                v = False
            elif (self.freq.stem_count(form) < RARE_VERBAL_MEMBER and readings
                  and _gati(form) not in GATI_WORDS
                  and all(a.stem is None and a.score < -1.0 for a in readings)):
                v = False           # only an indeclinable the kosha lists as a stem (syAt, nAsti)
        if (v and self.freq.stem_count(form) < RARE_VERBAL_MEMBER and self._is_pada(form)
                and _gati(form) not in GATI_WORDS
                and form not in _UPASARGAS):
            readings = self.morph.analyze(form)
            if readings and readings[0].pos in ("verb", "indeclinable"):
                nominal = [a.score for a in readings if a.pos in ("nominal", "participle")]
                if not nominal or readings[0].score - max(nominal) >= VERB_MEMBER_MARGIN:
                    v = False
        self._member[form] = v
        return v

    def _word_cheap(self, form: str, may_derive: bool):
        """("known" | "maybe" | "derive" | None, estimated emission) of a full word.

        Depends on ``form`` alone, never on what earlier lines left in the
        caches, so that the same text is always read the same way.
        """
        key = (form, may_derive)
        found = self._cheap.get(key)
        if found is None:
            found = self._cheap[key] = self._word_cheap_uncached(form, may_derive)
        return found

    def _word_cheap_uncached(self, form: str, may_derive: bool):
        if self._is_pada(form):
            return "known", self._form_cheap(form)
        if pada_may_be_indefinite(form):
            return "maybe", self._form_cheap(form)
        prefixed = len(form) >= 5 and form[:2] in _PREFIX_STARTS
        if (len(form) >= DERIVE_MIN and (may_derive or self._derivative_tail(form))
                and "H" not in form and not form.startswith(_API)):
            # the derivation is tried wherever the word may end in a secondary suffix
            # (anityatvAt, SUnyatAyAm), else only before a space or a vowel
            pen = PREFIX_DERIVE_PENALTY if prefixed else DERIVE_PENALTY
            return "derive", self._form_cheap(form) + pen
        if prefixed:
            if PREFIX_DERIVE_ANYWHERE and "H" not in form and not form.startswith(_API):
                return "derive", self._form_cheap(form) + PREFIX_DERIVE_PENALTY
            return "maybe", self._form_cheap(form) + PREFIX_DERIVE_PENALTY
        return None, 0.0

    def _derivative_tail(self, form: str) -> bool:
        """True if ``form`` ends in a secondary suffix + ending (-tvAt, -tAyAm, -mayena ...)
        after at least three letters of a base."""
        tails = _derivative_tails(self.morph)
        for i in range(max(3, len(form) - _MAX_TAIL), len(form) - 1):
            if form[i:] in tails:
                return True
        return False

    def _form_cheap(self, form: str) -> float:
        est = W_FORM * self.freq.form_logp(form) + WORD_PENALTY + C_WORD
        if self.freq.form_count(form) == 0:
            est += UNSEEN_FORM_PENALTY
        if len(form) == 1:
            est += SHORT_PENALTY
        return est

    def _stem_cheap(self, stem: str) -> float:
        est = W_STEM * self.freq.stem_logp(stem) + MEMBER_PENALTY + C_STEM
        est += self._pronoun_member(stem)
        if stem in _UPASARGAS:
            est += UPASARGA_MEMBER_PENALTY
        return est + self._short_member(stem)

    def _pronoun_member(self, stem: str) -> float:
        """A pronoun as a member is charged log(member count / word count) of its form,
        where negative: yat- and etat- are mostly the words yat and etat printed solid,
        mat- and tvat- are members."""
        if stem not in _PRONOUN_MEMBER_FORMS:
            return 0.0
        ratio = math.log((self.freq.stem_count(stem) + 1) / (self.freq.form_count(stem) + 1))
        return PRONOUN_MEMBER_W * min(0.0, ratio)

    def _short_member(self, stem: str) -> float:
        if len(stem) == 1:
            return SHORT_PENALTY
        if len(stem) == 2 and self.freq.stem_count(stem) < SHORT_MEMBER_MIN:
            return SHORT_MEMBER_PENALTY
        return 0.0

    def _resolve(self, edge: _Edge) -> _Edge | None:
        """The edge with its readings looked up, or None if the word is not one after all."""
        if edge.readings is not None:
            return edge
        if edge.kind == "s":
            info = self._stem_info(edge.pada)
        else:
            info = self._word_info(edge.pada)
            if info is None and edge.derive:
                info = self._word_info(edge.pada, derive=True)
        return edge._replace(readings=info) if info is not None else None

    def _unknown_edges(self, pos: int, pre: str, ctx, orig_space) -> list[_Edge]:
        line, space, chunk_end, _, _, _ = ctx
        n = len(line)
        cend = chunk_end[pos] if pos < n else n
        if orig_space is not None:
            j = pos + 1
            while j < n and not orig_space[j]:
                j += 1
            cend = min(cend, j)
        out = []
        for e in range(pos + 1, min(cend, pos + 40) + 1):
            pada = pre + line[pos:e]
            if e == n or space[e]:
                pada = _pausa_to_pada(pada)
            pen = UNK_PENALTY + UNK_CHAR * (e - pos)
            out.append(_Edge(pada, "u", e, e, "", e, pen, (("UNK", 0.0, 0.0, 0.0),)))
        return out

    def _search(self, line: str, space, chunk_end, k: int, derive_ranges=(),
                orig_space=None, forced=()) -> list[_Entry]:
        n = len(line)
        spaced = sum(1 for i in range(n) if space[i]) >= _PROSE_SPACING_MIN
        ctx = (line, space, chunk_end, spaced, orig_space, self._word_chunks(line, space))
        finals = self._viterbi(ctx, k, self._pruned_edges(ctx, derive_ranges, orig_space,
                                                          keep_unknown=bool(forced),
                                                          forced=forced))
        if not finals and not forced:
            # a word on the estimated best path had no reading after all
            finals = self._viterbi(ctx, k, self._pruned_edges(ctx, derive_ranges, orig_space,
                                                              keep_unknown=True))
        return finals

    def _negatable(self, pada: str) -> bool:
        """True if ``pada`` is a case form of a demonstrative (tasmin, etat), which may
        end a compound with the negation a- (atasmin, "in what is not that")."""
        found = self._neg_cache.get(pada)
        if found is None:
            found = self._neg_cache[pada] = any(
                a.lemma in _NEGATABLE and a.pos == "nominal" for a in self.morph.analyze(pada))
        return found

    def _rare_piece(self, edge: _Edge) -> bool:
        if edge.kind == "u":
            return True
        count = (self.freq.stem_count(edge.pada) if edge.kind == "s"
                 else self.freq.form_count(edge.pada))
        return count < JUNK_RARE

    def _junk_chunks(self, ent: _Entry, space: list) -> list[tuple[int, int]]:
        """Printed chunks that a path reads as a pile of fragments: JUNK_PIECES or more
        pieces, more than half of them one or two letters long, and most of those rare
        in the corpus (ca | Um | pu- teH for "computer"; ca arhatas tO is no pile).
        Such a chunk is no Sanskrit the lattice knows; it is better shown as one
        unknown word."""
        n = len(space) - 1
        pieces: dict[int, list] = {}
        e = ent
        while e is not None and e.edge is not None:
            lo = min(e.start, n - 1)
            while lo > 0 and not space[lo]:
                lo -= 1
            pieces.setdefault(lo, []).append(e)
            e = e.parent
        out = []
        for lo, ents in pieces.items():
            if len(ents) < JUNK_PIECES:
                continue
            short = [x for x in ents if len(x.edge.pada) <= 2]
            rare = sum(1 for x in short if self._rare_piece(x.edge))
            if 2 * len(short) > len(ents) and 2 * rare > len(short):
                hi = lo + 1
                while hi < n and not space[hi]:
                    hi += 1
                out.append((lo, hi))
        return sorted(out)

    def _viterbi(self, ctx, k: int, edge_cache: dict) -> list[_Entry]:
        """k-best paths through the kept edges (tags of the last word in the state)."""
        line, _, _, _, orig_space, _ = ctx
        n = len(line)
        keep = k + STATE_K
        # states[pos][(pre, tag)] -> list of entries (best first), at most one per token path
        states: list[dict] = [{} for _ in range(n + 1)]
        sigs: dict[tuple, int] = {}
        seq = 0
        root = _Entry(0.0, 0, None, None, BOS, 0, 0)
        states[0][("", BOS)] = [root]
        for pos in range(n + 1):
            bucket = states[pos]
            if not bucket:
                continue
            if pos == n:
                break
            # beam guard
            allent = [e for lst in bucket.values() for e in lst]
            if len(allent) > BEAM:
                cut = sorted(allent, key=lambda e: (-e.score, e.seq))[BEAM - 1].score
                for key in list(bucket):
                    bucket[key] = [e for e in bucket[key] if e.score >= cut]
            for (pre, tag), entries in list(bucket.items()):
                if not entries:
                    continue
                edges = edge_cache.get((pos, pre), ())
                for edge in edges:
                    for etag, emit, final, after_preverb in edge.readings:
                        trans = W_TAG * self._tag(etag, tag)
                        add = emit + edge.penalty + trans
                        negated = False
                        if tag == "CPD":
                            if final is None:
                                if not self._negatable(edge.pada):
                                    continue    # cannot end a compound
                                # a-tasmin: the negation compounds with a demonstrative,
                                # which keeps its declension (nañ-tatpuruṣa, a-tad)
                                negated = True
                                final = NEG_PRONOUN_PENALTY
                            add += final
                        if edge.new_s >= n and edge.new_pre == "":
                            if edge.kind == "s":
                                continue
                            add += W_TAG * self._tag(EOS, etag)
                        target = states[edge.new_s]
                        tkey = (edge.new_pre, etag)
                        lst = target.get(tkey)
                        if lst is None:
                            lst = []
                            target[tkey] = lst
                        for ent in entries:
                            if negated and ent.edge.pada not in _NEGATION:
                                continue
                            sc = ent.score + add
                            if tag == "CPD":
                                if etag in ("ABS", "INF") and ent.edge.pada in _NEGATION:
                                    sc -= final   # akftvA, anAdftya: the negation takes these
                                elif ent.edge.pada in _UPASARGAS:
                                    sc += after_preverb   # anu- patati is the verb anupatati
                            if orig_space is not None:
                                st = ent.next_start
                                cross = sum(1 for j in range(st + 1, edge.end) if orig_space[j])
                                if cross:
                                    # read across a printed space: whole chunks only
                                    if edge.kind == "u" or not orig_space[st] or not (
                                            edge.end >= n or orig_space[edge.end]):
                                        continue
                                    sc += JOIN_PENALTY * cross
                            if len(lst) >= keep and sc <= lst[-1].score:
                                if orig_space is None:
                                    break
                                continue
                            skey = (ent.sig, edge.pada, edge.kind, ent.next_start, edge.end)
                            sig = sigs.get(skey)
                            if sig is None:
                                sig = sigs[skey] = len(sigs) + 1
                            else:
                                # the same tokens reached with other tags: keep the better one
                                dup = next((i for i, x in enumerate(lst) if x.sig == sig), None)
                                if dup is not None:
                                    if lst[dup].score >= sc:
                                        continue
                                    del lst[dup]
                            seq += 1
                            new = _Entry(sc, seq, ent, edge, etag, ent.next_start, edge.next_start,
                                         sig)
                            _insert(lst, new, keep)
        finals = [e for (pre, tag), lst in states[n].items() if pre == "" for e in lst]
        finals.sort(key=lambda e: (-e.score, e.seq))
        return finals

    def _pruned_edges(self, ctx, derive_ranges, orig_space,
                      keep_unknown: bool = False, forced=()) -> dict[tuple, list[_Edge]]:
        """Edges of every reachable state that may lie on a good path, with readings.

        A first pass scores the lattice with cheap estimates (form and member
        frequencies, `C_WORD`, `C_STEM`); an edge is kept when the best
        estimated path through it is within `PRUNE_MARGIN` of the best path.
        Only kept edges are analysed with `Morph.analyze`. Unknown stretches
        are kept within `UNK_MARGIN`, or all of them with ``keep_unknown``.
        """
        line = ctx[0]
        n = len(line)
        fwd: list[dict[str, float]] = [{} for _ in range(n + 1)]
        fwd[0][""] = 0.0
        raw: dict[tuple, list[_Edge]] = {}
        for pos in range(n):
            for pre in sorted(fwd[pos]):
                f = fwd[pos][pre]
                edges = self._edges(pos, pre, ctx, derive_ranges)
                edges += self._unknown_edges(pos, pre, ctx, orig_space)
                for lo, hi in forced:
                    # a chunk read as fragments: one word over the whole chunk, or unknown
                    if pos == lo:
                        edges = [e for e in edges if e.end >= hi and e.kind != "s"
                                 and (e.kind == "w" or e.end == hi)]
                    elif lo < pos < hi:
                        edges = []
                raw[(pos, pre)] = edges
                for e in edges:
                    if e.new_s >= n and (e.new_pre or e.kind == "s"):
                        continue
                    v = f + e.cheap + e.penalty
                    target = fwd[e.new_s]
                    if v > target.get(e.new_pre, -1e18):
                        target[e.new_pre] = v
        bwd: dict[tuple, float] = {(n, ""): 0.0}
        for pos in range(n - 1, -1, -1):
            for pre in fwd[pos]:
                best = None
                for e in raw[(pos, pre)]:
                    if e.new_s >= n and (e.new_pre or e.kind == "s"):
                        continue
                    b = bwd.get((e.new_s, e.new_pre))
                    if b is not None:
                        v = e.cheap + e.penalty + b
                        if best is None or v > best:
                            best = v
                if best is not None:
                    bwd[(pos, pre)] = best
        total = bwd.get((0, ""), 0.0)
        floor = total - PRUNE_MARGIN if n >= PRUNE_MIN_LEN else -1e18
        unk_floor = -1e18 if keep_unknown else total - UNK_MARGIN
        derive_floor = total - DERIVE_MARGIN if not derive_ranges else -1e18
        unseen_floor = total - UNSEEN_MARGIN if not derive_ranges else -1e18
        kept: dict[tuple, list[_Edge]] = {}
        for (pos, pre), edges in raw.items():
            f = fwd[pos][pre]
            out = []
            for e in edges:
                b = bwd.get((e.new_s, e.new_pre))
                if b is None:
                    continue
                est = f + e.cheap + e.penalty + b
                if est < (unk_floor if e.kind == "u" else floor):
                    continue
                if e.derive and est < derive_floor:
                    continue            # the slow derivation only near the best path
                if (est < unseen_floor and e.kind == "w"
                        and self.freq.form_count(e.pada) == 0):
                    continue            # a word DCS never has, far from the best path
                e = self._resolve(e)
                if e is not None:
                    out.append(e)
            kept[(pos, pre)] = out
        return kept

    # -- public ------------------------------------------------------------- #

    def segment(self, text: str, k: int = 3) -> list[Segmentation]:
        """At most ``k`` distinct segmentations of ``text``, best first."""
        if not text or not text.strip() or k <= 0:
            return []
        self.trim_caches()
        line, offs, space, chunk_end = self._prepare(text)
        if not line:
            return []
        space, chunk_end = self._periphrastic(line, space, chunk_end)
        finals = self._search(line, space, chunk_end, k)
        unknown = _unknown_ranges(finals[0]) if finals else []
        if unknown:
            # Second tier: the slow derivation for the stretches nothing covers, and
            # chunks that cannot be read joined to their neighbours.
            ranges = []
            for a, b in unknown:
                lo = a
                while lo > 0 and not space[lo]:
                    lo -= 1
                hi = b
                while hi < len(line) and not space[hi]:
                    hi += 1
                ranges.append((lo, hi))
            retry = self._search(line, space, chunk_end, k, derive_ranges=ranges)
            joined = self._join_retry(line, space, ranges, k)
            pool = finals + retry + joined
            pool.sort(key=lambda e: (-e.score, e.seq))
            finals = pool
        junk = self._junk_chunks(finals[0], space) if finals else []
        if junk:
            forced = self._search(line, space, chunk_end, k, derive_ranges=junk, forced=junk)
            if forced:
                finals = forced + [e for e in finals if not self._junk_chunks(e, space)]
                finals.sort(key=lambda e: (-e.score, e.seq))
        results: list[Segmentation] = []
        seen = set()
        for ent in finals:
            chain = _chain(ent)
            key = tuple((e.edge.pada, e.start, e.edge.end, e.edge.kind == "s") for e in chain)
            if key in seen:
                continue
            seen.add(key)
            toks, tags = self._tokens(chain, text, line, offs)
            self._rank_readings(toks, tags)
            results.append(Segmentation(tokens=toks, score=ent.score))
            if len(results) >= k + (SEG_AGREE_EXTRA if SEG_AGREE else 0):
                break
        if SEG_AGREE and len(results) > 1:
            # only divisions that cut the line where the best one does are compared: the
            # bonus chooses between spellings of the same words (prekzaRA / prekzaRAs) and
            # must not pay for cutting one word in two (SUnyatAyAs, not SUnyatA yA)
            best = results[0]
            cuts = _cuts(best.tokens)
            base = _agreeing_pairs(best.tokens)
            results = [replace(r, score=r.score + SEG_AGREE * (_agreeing_pairs(r.tokens) - base))
                       if best.score - r.score <= SEG_AGREE_MARGIN and _cuts(r.tokens) == cuts
                       else r for r in results]
            results.sort(key=lambda r: -r.score)
        return results[:k]

    def split_compound(self, word: str, k: int = 1, *, strict: bool = True) -> list[list[Token]]:
        """At most ``k`` divisions of one word into compound members, best first.

        ``word`` is one un-sandhied pada (``rAjaputras``, ``mahArAjam``; a final
        visarga may be written H) or a bare stem the dictionary lists whole
        (``avalokiteSvara``, ``prajYApAramitA``). Each division is a list of two
        or more Tokens, as `segment` makes them: the non-final members with
        ``compound_with_next=True`` and the readings of `Morph.stem_analyses`,
        the last member with its readings as a word (`Morph.analyze`), or, for
        a bare stem, as a stem. Offsets are into ``word``.

        The lattice of `segment` is used with compound-internal edges only.
        A division is returned only if it is plausible: every member is a stem
        the corpus has as a member at least SPLIT_MEMBER_MIN times (or as a
        nominal lemma SPLIT_LEMMA_MIN times), has three letters or more unless
        it is a-, an-, sa-, su-, dus-, nis- (or their sandhi forms), is not a
        preverb other than those, and the last member is no pronoun, particle
        or secondary suffix (-tva, -tA ...). [] when no division passes: a
        simple word or a derivative (rAmasya, gacCati, kartavya) has none.

        With ``strict=False`` the corpus counts and SPLIT_MIN_SCORE are not
        asked for (the shape tests stay): for a word no dictionary explains,
        whose members are better than nothing (pracCanna-gupta).
        """
        if not word or k <= 0:
            return []
        word = word.strip()
        if not word or any(ch not in LETTERS for ch in word) or "'" in word:
            return []
        pada_mode = self._is_pada(word) or bool(self.morph.analyze(word))
        line = word
        if pada_mode and word[-1] in "sr" and len(word) > 2:
            line = word[:-1] + "H"          # the print of the pada in pausa
        elif pada_mode and word[-1] == "H":
            word = word[:-1] + "s"
        n = len(line)
        if n < 4:
            return []
        space = [True] + [False] * (n - 1) + [True]
        chunk_end = [n] * (n + 1)
        ctx = (line, space, chunk_end, False, None, {})
        stem_mode = not pada_mode or self.morph.is_stem(line)
        memo: dict = {}
        keep = k + STATE_K

        def finals(pos: int, pre: str):
            """(score, [(kind, pada, start, end, readings)]) of a last member from here."""
            out = []
            if pada_mode:
                for e in self._edges(pos, pre, ctx, ()):
                    if e.kind != "w" or e.new_s < n or e.new_pre:
                        continue
                    e = self._resolve(e)
                    if e is None:
                        continue
                    best = None
                    for tag, emit, final, _ in e.readings:
                        if final is None:
                            continue
                        sc = (emit + e.penalty + final + W_TAG * self._tag(tag, "CPD")
                              + W_TAG * self._tag(EOS, tag))
                        best = sc if best is None else max(best, sc)
                    if best is not None:
                        out.append((best, [("w", e.pada, pos, n)]))
            if stem_mode:
                piece = pre + line[pos:]
                info = self._stem_info(piece) if len(piece) >= 2 else None
                if info is not None:
                    out.append((info[0][1] + W_TAG * self._tag("CPD", "CPD"),
                                [("s", piece, pos, n)]))
            return out

        def best_from(pos: int, pre: str, depth: int):
            key = (pos, pre)
            if key in memo:
                return memo[key]
            memo[key] = []                  # no cycles: every edge moves on
            out = []
            if depth > 0:
                out.extend(finals(pos, pre))
            for e in self._edges(pos, pre, ctx, ()):
                if e.kind != "s" or e.new_s >= n:
                    continue
                e = self._resolve(e)
                if e is None:
                    continue
                prev = "CPD" if depth else BOS
                head = e.readings[0][1] + e.penalty + W_TAG * self._tag("CPD", prev)
                for sc, rest in best_from(e.new_s, e.new_pre, depth + 1):
                    # the next member's print starts where the rule says (a fused vowel
                    # belongs to both members, as in `segment`)
                    nxt = (rest[0][0], rest[0][1], e.next_start, rest[0][3])
                    out.append((head + sc, [("s", e.pada, pos, e.end), nxt] + rest[1:]))
            out.sort(key=lambda x: -x[0])
            memo[key] = out[:keep * 4]
            return memo[key]

        results: list[list[Token]] = []
        seen = set()
        for score, path in best_from(0, "", 0):
            if len(path) < 2:
                continue
            if not self._plausible(path, score, strict):
                if not results:
                    return []           # the best division is junk: no division at all
                continue
            sig = tuple(p[1] for p in path)
            if sig in seen:
                continue
            seen.add(sig)
            toks = []
            for i, (kind, pada, a, b) in enumerate(path):
                last = i == len(path) - 1
                if kind == "s":
                    analyses = list(self.morph.stem_analyses(pada))
                else:
                    analyses = list(self.morph.analyze(pada))
                    tags = [coarse_tag(x.pos, x.case, x.number) for x in analyses]
                    ok = [x for x, t in zip(analyses, tags) if _final_cost(x) is not None]
                    analyses = ok or analyses
                toks.append(Token(surface=word[a:max(b, a + 1)], pada=pada, start=a,
                                  end=max(b, a + 1), analyses=analyses,
                                  compound_with_next=not last))
            results.append(toks)
            if len(results) >= k:
                break
        return results

    def _plausible(self, path, score: float, strict: bool = True) -> bool:
        """A division is plausible (see split_compound)."""
        if strict and score < SPLIT_MIN_SCORE:
            return False
        for i, (kind, pada, _, _) in enumerate(path):
            last = i == len(path) - 1
            if not last:
                nxt = path[i + 1][1]
                if pada in _NEGATION:
                    # the negation is a- before a consonant, an- before a vowel (A. 6.3.73-74)
                    if (pada == "a") != (nxt[:1] not in _VOWEL_SET):
                        return False
                    continue
                if pada in _SPLIT_SHORT_OK:
                    continue
                if len(pada) < 3 or pada in _UPASARGAS:
                    return False
                readings = self.morph.stem_analyses(pada)
                if not readings or (pada not in _PRONOUN_MEMBER_FORMS
                                    and all(a.lemma in _PRONOUN_LEMMAS for a in readings)):
                    return False
                if strict and self.freq.stem_count(pada) < SPLIT_MEMBER_MIN:
                    return False
                continue
            if len(pada) < 3:
                return False
            if kind == "s":
                # a bare stem ends in a stem as the dictionary cites it (not Sva of Svan)
                readings = [a for a in self.morph.stem_analyses(pada)
                            if pada in (a.lemma, a.stem)]
            else:
                readings = [a for a in self.morph.analyze(pada) if _final_cost(a) is not None]
            if not readings:
                return False
            lemmas = {a.lemma for a in readings} | {a.stem for a in readings if a.stem}
            if lemmas & _DERIVATIVE_LEMMAS:
                return False
            if strict and max(self.freq.lemma_count(x, "nominal") for x in lemmas) < SPLIT_LEMMA_MIN:
                return False
        return True

    def _join_retry(self, line, space, ranges, k) -> list[_Entry]:
        """Search again with the spaces around unreadable chunks removed."""
        sp = list(space)
        changed = False
        for lo, hi in ranges:
            for j in (lo, hi):
                if 0 < j < len(line) and sp[j]:
                    sp[j] = False
                    changed = True
        if not changed:
            return []
        n = len(line)
        chunk_end = [n] * (n + 1)
        for i in range(n):
            j = i + 1
            while j < n and not sp[j]:
                j += 1
            chunk_end[i] = j
        out = self._search(line, sp, chunk_end, k, derive_ranges=ranges, orig_space=space)
        joined = []
        for ent in out:
            e = ent
            while e is not None and e.edge is not None:
                if any(space[j] for j in range(e.start + 1, e.edge.end)):
                    joined.append(ent)
                    break
                e = e.parent
        return joined

    def _tokens(self, chain: list[_Entry], text: str, line: str, offs: list[int]):
        """Tokens of one path, and the tag each was read with."""
        toks, tags = [], []
        for e in chain:
            edge = e.edge
            a, b = e.start, max(edge.end, e.start + 1)
            b = min(b, len(line))
            if a + 1 < b and line[a] == "'" and offs[a + 1] > offs[a] + 1:
                a += 1                  # the avagraha stands apart: the surface is the word
            start = offs[a] if a < len(offs) else len(text)
            end = offs[b - 1] + 1
            if edge.kind == "s":
                analyses = self.morph.stem_analyses(edge.pada)
            elif edge.kind == "w":
                analyses = self.morph.analyze(edge.pada)
            else:
                analyses = []
            toks.append(Token(surface=text[start:end], pada=edge.pada, start=start, end=end,
                              analyses=list(analyses), compound_with_next=edge.kind == "s"))
            tags.append(e.tag)
        return toks, tags

    def _rank_readings(self, toks: list[Token], tags: list[str]) -> None:
        """Order each token's readings by prior, lemma frequency and fit with its neighbours.

        Where the corpus reading table has the form, log P(reading | form,
        neighbouring tags) from `Freq.analysis_logp` leads (RANK_READING).

        Three rules of syntax are added: mA before an imperative, an
        augmentless aorist, an optative or sma is the prohibitive particle,
        and that verb form is read as such (mA kuru, mA gamaH); a word after a
        vocative interjection (he, Bos) is read as a vocative where it can be;
        a compound final is not read as a pronoun, verb or particle
        (amara-tvam: tva, not yuzmad).
        """
        prohibit = set()
        for i, tok in enumerate(toks):
            if tok.pada == "mA" and not tok.compound_with_next:
                j = i + 1
                if j < len(toks) and toks[j].pada == "sma":
                    prohibit.update((i, j))
                    j += 1
                if j < len(toks) and any(a.pos == "verb" and a.tense in _PROHIBITIVE_TENSES
                                         for a in toks[j].analyses):
                    prohibit.update((i, j))
        for i, tok in enumerate(toks):
            if not tok.analyses:
                continue
            prev = tags[i - 1] if i else BOS
            nxt = tags[i + 1] if i + 1 < len(toks) else EOS
            after_member = i > 0 and toks[i - 1].compound_with_next
            after_voc = i > 0 and toks[i - 1].pada in _VOCATIVE_PARTICLES
            scored = []
            for j, a in enumerate(tok.analyses):
                tag = coarse_tag(a.pos, a.case, a.number)
                lemma = RANK_LEMMA * self.freq.lemma_logp(a.lemma, a.pos)
                before = self._tag(tag, prev)
                if (after_member and a.pos == "indeclinable"
                        and getattr(a.raw, "kind", None) == "taddhita"):
                    # an adverb made from the whole compound (paNgvanDa-vat): DCS writes
                    # the -vat apart, so its tag after a member says nothing
                    before = self._tag_uni(tag)
                ctx = RANK_TAG * (before + self._tag(nxt, tag))
                rp = (self.freq.analysis_logp(tok.pada, a, prev, nxt)
                      if RANK_READING and not tok.compound_with_next else None)
                if rp is not None:
                    s = (RANK_READING * rp + RANK_READING_KEEP * (lemma + ctx)
                         + RANK_READING_PRIOR * a.score)
                else:
                    s = lemma + RANK_PRIOR * a.score + ctx
                if i in prohibit and (a.pos == "indeclinable" if tok.pada == "mA" else
                                      a.pos == "verb" and a.tense in _PROHIBITIVE_TENSES):
                    s += RANK_SYNTAX
                if after_voc and a.case == "voc":
                    s += RANK_SYNTAX
                if after_member and a.pos != "stem" and _final_cost(a) is None:
                    s -= RANK_SYNTAX
                scored.append((-s, j, replace(a, score=s)))
            scored.sort(key=lambda x: (x[0], x[1]))
            tok.analyses = [x[2] for x in scored]
        if RANK_AGREE:
            self._agreement(toks)

    @staticmethod
    def _agreement(toks: list[Token]) -> None:
        """Raise the readings of a nominal that agree in gender, case and number with a
        likely reading of the word before or after it (tattvaM nihitam: nihita n., not
        m. acc.), by RANK_AGREE, among the readings of the lemma read first. A
        non-final compound member takes no part; the neighbour of a compound is its
        last member."""
        def feats(a: Analysis):
            if a.pos in ("nominal", "participle") and a.gender and a.case and a.number:
                return (a.gender, a.case, a.number)
            return None

        likely = []
        for tok in toks:
            if tok.compound_with_next or not tok.analyses:
                likely.append(set())
                continue
            top = tok.analyses[0].score
            likely.append({f for a in tok.analyses
                           if a.score >= top - AGREE_MARGIN and (f := feats(a)) is not None})
        words = [i for i, tok in enumerate(toks) if not tok.compound_with_next]
        for w, i in enumerate(words):
            tok = toks[i]
            if len(tok.analyses) < 2:
                continue
            near = set()
            if w > 0:
                near |= likely[words[w - 1]]
            if w + 1 < len(words):
                near |= likely[words[w + 1]]
            if not near:
                continue
            lemma = tok.analyses[0].lemma
            scored = []
            for j, a in enumerate(tok.analyses):
                # only the form of the same word is chosen so (gender, case, number), not
                # another word (Druvam stays the adverb)
                s = a.score + (RANK_AGREE if a.lemma == lemma and feats(a) in near else 0.0)
                scored.append((-s, j, replace(a, score=s)))
            scored.sort(key=lambda x: (x[0], x[1]))
            tok.analyses = [x[2] for x in scored]


def _cuts(toks: list[Token]) -> tuple:
    """Where a division cuts the line: the span of every token and whether it is a
    compound member."""
    return tuple((t.start, t.end, t.compound_with_next) for t in toks)


_AGREE_SKIP = frozenset(("na", "ca", "eva", "tu", "hi", "api", "iva", "vA", "ha", "sma"))


def _agreeing_pairs(toks: list[Token]) -> int:
    """How many neighbouring words of a division agree in gender, case and number as
    first read (a particle between them is passed over: tfzRA na jIrRA). A
    division that reads a word in -A as the plural -As among singulars loses the
    pair it would otherwise make (SEG_AGREE)."""
    words = [t for t in toks if not t.compound_with_next and t.analyses]
    feats = []
    for t in words:
        a = t.analyses[0]
        if t.pada in _AGREE_SKIP and a.pos == "indeclinable":
            continue
        ok = a.pos in ("nominal", "participle") and a.gender and a.case and a.number
        feats.append((a.gender, a.case, a.number) if ok else None)
    return sum(1 for x, y in zip(feats, feats[1:])
               if x is not None and x == y and x[0] == "f" and x[2] == "sg")


def _insert(lst: list, new: _Entry, keep: int) -> None:
    """Insert into a list kept sorted by score (best first), at most ``keep`` long."""
    i = len(lst)
    while i > 0 and lst[i - 1].score < new.score:
        i -= 1
    lst.insert(i, new)
    if len(lst) > keep:
        lst.pop()


def _chain(ent: _Entry) -> list[_Entry]:
    """The entries of one path, first token first."""
    chain = []
    e = ent
    while e is not None and e.edge is not None:
        chain.append(e)
        e = e.parent
    chain.reverse()
    return chain


def _unknown_ranges(ent: _Entry) -> list[tuple[int, int]]:
    out = []
    e = ent
    while e is not None and e.edge is not None:
        if e.edge.kind == "u":
            out.append((e.start, e.edge.end))
        e = e.parent
    return out[::-1]


# the kosha's anusvara spellings are of velar, palatal and retroflex clusters (taraMga,
# DanaMjaya); before t and p it writes the nasal (santAna, sampad)
_NASAL_STOP = re.compile(r"N(?=[kKgG])|Y(?=[cCjJ])|R(?=[wWqQ])")
_TT = re.compile(r"(?<=[aAiIuUfFeEoO])t(?=[rv])")


_DERIVATIVE_SUFFIXES = ("tva", "tA", "maya", "tama", "tara", "vat", "mat")
_MAX_TAIL = 9
# split_compound: short members that are real (negation, sa-, su-, dus-, nis-), and the
# secondary suffixes that make a derivative, not a compound, when they end the word
_SPLIT_SHORT_OK = frozenset(("a", "an", "sa", "su", "dus", "dur", "duz", "nis", "nir", "niz",
                             "mahA"))
_DERIVATIVE_LEMMAS = frozenset(("tva", "tA", "maya", "vat", "mat", "tara", "tama", "in", "ka",
                                "ika", "tas", "Sas", "vant", "mant"))
# api is a preverb of a few roots only (api-DA, api-nah); a word the kosha lacks that
# begins with it is the particle and a word, not derived (apy avapAtayadBis)
_API = ("api", "apy", "apI")
_CUT_SUFFIXES = frozenset(("tva", "tA", "maya", "vati"))
_DERIVATIVE_TAILS: frozenset | None = None


def _derivative_tails(morph) -> frozenset:
    """Every suffix + ending of the secondary derivatives in `_DERIVATIVE_SUFFIXES`
    (tvAt, tAyAm, mayena, vantam ...), from Morph's declension of model words."""
    global _DERIVATIVE_TAILS
    if _DERIVATIVE_TAILS is None:
        found: set = set()
        try:
            from .morph import _taddhita_tails
            table = _taddhita_tails(morph._fast)
            for key in _DERIVATIVE_SUFFIXES:
                found |= {t for t in table.get(key, ()) if len(t) <= _MAX_TAIL}
        except Exception:           # an older Morph: no derivation inside a chunk
            pass
        _DERIVATIVE_TAILS = frozenset(found)
    return _DERIVATIVE_TAILS


def _gati(form: str) -> str:
    """``form`` with a final r read as s (prAdur- = prAdus), to look up gati words."""
    return form[:-1] + "s" if form.endswith("r") else form


def _alt_spellings(form: str) -> list[str]:
    """Other spellings of ``form`` the kosha may use: anusvara for a class nasal
    before a stop inside the word (taraNga -> taraMga), ``ttr`` / ``ttv`` for
    ``tr`` / ``tv`` after a vowel (patra -> pattra, satva -> sattva)."""
    out = []
    body = form[:-1]
    if _NASAL_STOP.search(body):
        out.append(_NASAL_STOP.sub("M", body) + form[-1])
    if _TT.search(form):
        out.append(_TT.sub("tt", form))
    return out


def _final_cost(a: Analysis) -> float | None:
    """What it costs for reading ``a`` to end a compound; None if it cannot.

    A nominal or participle ends a compound freely; an indeclinable (pUrvam,
    upari), an absolutive or an infinitive at BAD_FINAL_PENALTY; a finite
    verb, a case form of a personal or demonstrative pronoun, or a particle
    (ca, eva, iti) never.
    """
    if a.pos in ("nominal", "participle"):
        return None if a.lemma in _PRONOUN_LEMMAS else 0.0
    if a.pos == "verb":
        return None
    if a.pos == "indeclinable" and (a.lemma in _PARTICLES or a.pada in _PARTICLES):
        return None
    if a.pos == "indeclinable" and getattr(a.raw, "kind", None) == "taddhita":
        # an adverb made from the compound as a whole (paNgvanDa-vat, "like the lame and
        # the blind"): the compound's last word is the derivative
        return 0.0
    return BAD_FINAL_PENALTY


def pada_may_be_indefinite(form: str) -> bool:
    """True if ``form`` may be an interrogative written with cit / cana / api (kaScit)."""
    return form.endswith(_INDEFINITE_ENDS) and split_indefinite(form) is not None


def _pausa_to_pada(s: str) -> str:
    if s.endswith("H"):
        return s[:-1] + "s"
    if s.endswith("M"):
        return s[:-1] + "m"
    return s
