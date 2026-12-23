"""Tables that map vidyut's grammatical enums onto `types` and onto human labels.

Keys are what ``str()`` gives for a vidyut enum value (its SLP1 spelling with
Pāṇinian markers, e.g. ``"la~w"``, ``"praTamA"``), except for kṛt suffixes,
which are keyed by ``Krt.<x>.name`` (``"kta"``, ``"Satf"``, ``"in_"``) because
that is the form `types.Analysis.krt` carries.

Sanskrit terms in the tables are SLP1; `iast` turns them into the IAST used in
labels shown to the reader.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

# --- SLP1 -> IAST for labels ----------------------------------------------------

_IAST = {
    "A": "ā", "I": "ī", "U": "ū", "f": "ṛ", "F": "ṝ", "x": "ḷ", "X": "ḹ",
    "E": "ai", "O": "au", "M": "ṃ", "H": "ḥ",
    "K": "kh", "G": "gh", "N": "ṅ", "C": "ch", "J": "jh", "Y": "ñ",
    "w": "ṭ", "W": "ṭh", "q": "ḍ", "Q": "ḍh", "R": "ṇ",
    "T": "th", "D": "dh", "P": "ph", "B": "bh",
    "S": "ś", "z": "ṣ", "~": "", "\\": "", "^": "",
}


def iast(slp1: str) -> str:
    """SLP1 to IAST, dropping accent and nasal-marker signs of an upadeśa."""
    return "".join(_IAST.get(ch, ch) for ch in slp1)


# --- tense, person, number, gender, case, voice -----------------------------------


class Feature(NamedTuple):
    key: str      # canonical value from `types`
    en: str       # English label
    sa: str       # Sanskrit term, SLP1


LAKARA = {
    "la~w": Feature("lat", "present", "law"),
    "li~w": Feature("lit", "perfect", "liw"),
    "lu~w": Feature("lut", "periphrastic future", "luw"),
    "lf~w": Feature("lrt", "future", "lfw"),
    "le~w": Feature("let", "subjunctive", "lew"),
    "lo~w": Feature("lot", "imperative", "low"),
    "la~N": Feature("lan", "imperfect", "laN"),
    "viDili~N": Feature("vidhilin", "optative", "viDiliN"),
    "ASIrli~N": Feature("ashirlin", "benedictive", "ASIrliN"),
    "lu~N": Feature("lun", "aorist", "luN"),
    "lf~N": Feature("lrn", "conditional", "lfN"),
}
TENSE_EN = {f.key: f.en for f in LAKARA.values()}
TENSE_SA = {f.key: f.sa for f in LAKARA.values()}

PURUSHA = {
    "praTama": Feature("3", "3rd", "praTama-puruza"),
    "maDyama": Feature("2", "2nd", "maDyama-puruza"),
    "uttama": Feature("1", "1st", "uttama-puruza"),
}
PERSON_EN = {f.key: f.en for f in PURUSHA.values()}
PERSON_SA = {f.key: f.sa for f in PURUSHA.values()}

VACANA = {
    "eka": Feature("sg", "sg.", "ekavacana"),
    "dvi": Feature("du", "du.", "dvivacana"),
    "bahu": Feature("pl", "pl.", "bahuvacana"),
}
NUMBER_EN = {f.key: f.en for f in VACANA.values()}
NUMBER_SA = {f.key: f.sa for f in VACANA.values()}

LINGA = {
    "puM": Feature("m", "m.", "puMliNga"),
    "strI": Feature("f", "f.", "strIliNga"),
    "napuMsaka": Feature("n", "n.", "napuMsakaliNga"),
}
GENDER_EN = {f.key: f.en for f in LINGA.values()}
GENDER_SA = {f.key: f.sa for f in LINGA.values()}

VIBHAKTI = {
    "praTamA": Feature("nom", "nom.", "praTamA"),
    "dvitIyA": Feature("acc", "acc.", "dvitIyA"),
    "tftIyA": Feature("ins", "ins.", "tftIyA"),
    "caturTI": Feature("dat", "dat.", "caturTI"),
    "paYcamI": Feature("abl", "abl.", "paYcamI"),
    "zazWI": Feature("gen", "gen.", "zazWI"),
    "saptamI": Feature("loc", "loc.", "saptamI"),
    "samboDanam": Feature("voc", "voc.", "samboDana"),
}
CASE_EN = {f.key: f.en for f in VIBHAKTI.values()}
CASE_SA = {f.key: f.sa for f in VIBHAKTI.values()}

# karmaṇi and bhāve both come out as "passive"; the Sanskrit label keeps them apart.
PRAYOGA = {
    "kartari": Feature("active", "active", "kartari"),
    "karmaRi": Feature("passive", "passive", "karmaRi"),
    "BAve": Feature("passive", "impersonal passive", "BAve"),
}
VOICE_EN = {"active": "active", "passive": "passive"}
VOICE_SA = {"active": "kartari", "passive": "karmaRi"}

PADA_EN = {"P": "parasmaipada", "A": "ātmanepada"}
PADA_SA = {"P": "parasmEpada", "A": "Atmanepada"}

GANA = {
    "BvAdi": 1, "adAdi": 2, "juhotyAdi": 3, "divAdi": 4, "svAdi": 5,
    "tudAdi": 6, "ruDAdi": 7, "tanAdi": 8, "kryAdi": 9, "curAdi": 10,
}
GANA_SA = {v: k for k, v in GANA.items()}

# What a case ending contributes, as a rough English preposition.
CASE_GLOSS = {
    "nom": "(subject)",
    "acc": "(object)",
    "ins": "by, with",
    "dat": "to, for",
    "abl": "from",
    "gen": "of",
    "loc": "in, on, at",
    "voc": "O ...!",
}
PERSON_GLOSS = {
    ("3", "sg"): "he/she/it", ("3", "du"): "they two", ("3", "pl"): "they",
    ("2", "sg"): "you", ("2", "du"): "you two", ("2", "pl"): "you all",
    ("1", "sg"): "I", ("1", "du"): "we two", ("1", "pl"): "we",
}

# --- endings ------------------------------------------------------------------------

# sup endings in their upadeśa form, by (case, number).
SUP = {
    ("nom", "sg"): "su~", ("nom", "du"): "O", ("nom", "pl"): "jas",
    ("acc", "sg"): "am", ("acc", "du"): "Ow", ("acc", "pl"): "Sas",
    ("ins", "sg"): "wA", ("ins", "du"): "ByAm", ("ins", "pl"): "Bis",
    ("dat", "sg"): "Ne", ("dat", "du"): "ByAm", ("dat", "pl"): "Byas",
    ("abl", "sg"): "Nasi~", ("abl", "du"): "ByAm", ("abl", "pl"): "Byas",
    ("gen", "sg"): "Nas", ("gen", "du"): "os", ("gen", "pl"): "Am",
    ("loc", "sg"): "Ni", ("loc", "du"): "os", ("loc", "pl"): "sup",
    ("voc", "sg"): "su~", ("voc", "du"): "O", ("voc", "pl"): "jas",
}

# tiṅ endings in their upadeśa form, by (pada type, person, number).
TIN = {
    ("P", "3", "sg"): "tip", ("P", "3", "du"): "tas", ("P", "3", "pl"): "Ji",
    ("P", "2", "sg"): "sip", ("P", "2", "du"): "Tas", ("P", "2", "pl"): "Ta",
    ("P", "1", "sg"): "mip", ("P", "1", "du"): "vas", ("P", "1", "pl"): "mas",
    ("A", "3", "sg"): "ta", ("A", "3", "du"): "AtAm", ("A", "3", "pl"): "Ja",
    ("A", "2", "sg"): "TAs", ("A", "2", "du"): "ATAm", ("A", "2", "pl"): "Dvam",
    ("A", "1", "sg"): "iw", ("A", "1", "du"): "vahi", ("A", "1", "pl"): "mahiN",
}
TIN_PADA = {name: key[0] for key, name in TIN.items()}

# Surface shapes of the case endings after consonant stems, longest first.
# Used only when no derivation is available to cut a word into stem + ending.
SUP_SURFACE = {
    ("nom", "sg"): ("s", ""), ("nom", "du"): ("O", "I", "e"), ("nom", "pl"): ("as", "Ani", "i"),
    ("acc", "sg"): ("am", "m", ""), ("acc", "du"): ("O", "I", "e"),
    ("acc", "pl"): ("as", "Ani", "n", "i"),
    ("ins", "sg"): ("ena", "eRa", "nA", "RA", "yA", "A"), ("ins", "du"): ("ByAm",),
    ("ins", "pl"): ("Bis", "Es"),
    ("dat", "sg"): ("Aya", "smE", "yE", "ne", "Re", "e"), ("dat", "du"): ("ByAm",),
    ("dat", "pl"): ("Byas",),
    ("abl", "sg"): ("smAt", "At", "yAs", "nas", "Ras", "as", "s", "ur"), ("abl", "du"): ("ByAm",),
    ("abl", "pl"): ("Byas",),
    ("gen", "sg"): ("sya", "yAs", "nas", "Ras", "as", "s", "ur"), ("gen", "du"): ("yos", "os"),
    ("gen", "pl"): ("nAm", "RAm", "zAm", "sAm", "Am"),
    ("loc", "sg"): ("smin", "yAm", "ni", "Ri", "O", "Am", "i", "e"), ("loc", "du"): ("yos", "os"),
    ("loc", "pl"): ("su", "zu"),
    ("voc", "sg"): ("",), ("voc", "du"): ("O", "I", "e"), ("voc", "pl"): ("as", "i"),
}

# --- kṛt suffixes --------------------------------------------------------------------

# Structural prior of a kṛt reading, in log space (see `morph` for the whole scale).
PRODUCTIVE = -0.3    # everyday participles, absolutive, infinitive
REGULAR = -0.7       # the other fully productive participles
COMMON = -1.2        # frequent noun-forming suffixes
OCCASIONAL = -2.2    # real but less frequent formations
RARE = -3.2          # restricted to a handful of roots or senses
EXOTIC = -5.5        # zero-suffix root nouns and the like: mostly spurious as readings
VEDIC = -8.0         # not classical


class KrtInfo(NamedTuple):
    en: str        # function in English
    pos: str       # part of speech from types.POS that the suffix yields
    prior: float   # how plausible a reading with this suffix is, log space
    gloss: str     # what the suffix adds to the root meaning, for morpheme glosses


def _noun(en: str, prior: float, gloss: str = "") -> KrtInfo:
    return KrtInfo(en, "nominal", prior, gloss)


def _part(en: str, prior: float, gloss: str) -> KrtInfo:
    return KrtInfo(en, "participle", prior, gloss)


def _vedic_inf(shape: str) -> KrtInfo:
    return KrtInfo(f"Vedic infinitive in {shape}", "infinitive", VEDIC, "to (do)")


KRT_INFO: dict[str, KrtInfo] = {
    # participles
    "kta": _part("past passive participle", -0.2, "(having been) done"),
    "ktavatu": _part("past active participle", -0.6, "having done"),
    "Satf": _part("present active participle", -0.5, "doing"),
    "SAnac": _part("present middle participle", -0.6, "doing"),
    "cAnaS": _part("present participle in -āna (habit, age, ability)", -1.6, "doing"),
    "SAnan": _part("present participle in -āna used as an agent noun", RARE, "doing"),
    "kvasu": _part("perfect active participle", -2.5, "having done"),
    "kAnac": _part("perfect middle participle", -3.5, "having done"),
    "tavya": _part("gerundive (future passive participle) in -tavya", REGULAR, "to be done"),
    "tavyat": _part("gerundive (future passive participle) in -tavya", REGULAR, "to be done"),
    "anIyar": _part("gerundive (future passive participle) in -anīya", REGULAR, "to be done"),
    "yat": _part("gerundive (future passive participle) in -ya", -0.9, "to be done"),
    "Ryat": _part("gerundive (future passive participle) in -ya", -0.9, "to be done"),
    "kyap": _part("gerundive (future passive participle) in -ya", -1.0, "to be done"),
    "kelimar": _part("gerundive in -elima", EXOTIC, "to be done"),
    # absolutives and infinitives
    "ktvA": KrtInfo("absolutive", "absolutive", -0.2, "having done"),
    "lyap": KrtInfo("absolutive", "absolutive", -0.2, "having done"),
    "Ramul": KrtInfo("absolutive in -am", "absolutive", -4.0, "(while) doing"),
    "tumun": KrtInfo("infinitive", "infinitive", -0.2, "to (do)"),
    "kamul": _vedic_inf("-am"),
    "aDyE": _vedic_inf("-adhyai"),
    "aDyEn": _vedic_inf("-adhyai"),
    "kaDyE": _vedic_inf("-adhyai"),
    "kaDyEn": _vedic_inf("-adhyai"),
    "SaDyE": _vedic_inf("-adhyai"),
    "SaDyEn": _vedic_inf("-adhyai"),
    "ase": _vedic_inf("-ase"),
    "asen": _vedic_inf("-ase"),
    "kase": _vedic_inf("-ase"),
    "kasen": _vedic_inf("-ase"),
    "se": _vedic_inf("-se"),
    "sen": _vedic_inf("-se"),
    "taveN": _vedic_inf("-tave"),
    "taven": _vedic_inf("-tave"),
    "tavE": _vedic_inf("-tavai"),
    "tosun": _vedic_inf("-tos"),
    "kasun": _vedic_inf("-as"),
    # common noun-forming suffixes
    "lyuw": _noun("action or instrument noun in -ana", -1.0, "act or means of doing"),
    "GaY": _noun("action noun in -a (strengthened root)", -1.0, "act of doing"),
    "ktin": _noun("feminine action noun in -ti", -1.0, "act of doing"),
    "tfc": _noun("agent noun in -tṛ", COMMON, "doer"),
    "tfn": _noun("agent noun in -tṛ (habitual)", -1.6, "doer"),
    "Rvul": _noun("agent noun in -aka", -1.3, "doer"),
    "ac": _noun("agent noun or adjective in -a", -1.5, "doing; doer"),
    "ap": _noun("action noun in -a", -1.6, "act of doing"),
    "Rini": _noun("agent noun in -in", -1.6, "doer; doing habitually"),
    "ini": _noun("agent noun in -in", OCCASIONAL, "doer"),
    "GinuR": _noun("agent adjective in -in", OCCASIONAL, "inclined to do"),
    "a": _noun("feminine action noun in -ā (from derived stems)", -2.0, "act of doing"),
    "aN": _noun("feminine action noun in -ā", -2.0, "act of doing"),
    "yuc": _noun("noun or adjective in -ana / -anā", -2.0, "doing; act of doing"),
    "lyu": _noun("agent noun in -ana", -2.0, "doer"),
    "Ryuw": _noun("agent noun in -ana", RARE, "doer"),
    "Yyuw": _noun("noun in -ana", RARE, "act of doing"),
    "Kyun": _noun("instrument noun in -ana (after an accusative)", RARE, "means of doing"),
    "ka": _noun("agent noun or adjective in -a (weak root)", -2.0, "doing; doer"),
    "aR": _noun("agent noun in -a (with its object in compound)", OCCASIONAL, "doer"),
    "wa": _noun("agent noun in -a (f. -ī)", -2.5, "doer"),
    "wak": _noun("agent noun in -a", RARE, "doer"),
    "qa": _noun("agent noun in -a with loss of the root final (-ga, -ja)", -2.5, "doer"),
    "Ra": _noun("agent noun in -a (strengthened root)", -2.5, "doer"),
    "Sa": _noun("noun or adjective in -a from the present stem", RARE, "doing"),
    "Ga": _noun("noun in -a (instrument or place)", -2.5, "means or place of doing"),
    "Kal": _noun("adjective in -a after su-, dus-, īṣat- (easy or hard to ...)", -2.5,
                 "(easy / hard) to do"),
    "Kac": _noun("agent noun in -a (after an accusative)", RARE, "doer"),
    "KaS": _noun("agent noun in -a (after an accusative)", RARE, "doer"),
    "kap": _noun("agent noun in -a", RARE, "doer"),
    "kaY": _noun("adjective in -a (tādṛśa 'such')", RARE, "looking like"),
    "u": _noun("agent adjective in -u (chiefly from desideratives)", -2.0, "wishing to do"),
    "ukaY": _noun("adjective in -uka", -2.5, "inclined to do"),
    "izRuc": _noun("adjective in -iṣṇu", -2.5, "inclined to do"),
    "KizRuc": _noun("adjective in -iṣṇu (becoming)", RARE, "becoming"),
    "KukaY": _noun("adjective in -uka (becoming)", RARE, "becoming"),
    "Aluc": _noun("adjective in -ālu", RARE, "inclined to do"),
    "Aru": _noun("adjective in -āru", RARE, "inclined to do"),
    "Uka": _noun("adjective in -ūka", RARE, "doing intensely"),
    "kurac": _noun("adjective in -ura", RARE, "inclined to do"),
    "Gurac": _noun("adjective in -ura", RARE, "inclined to do"),
    "kmarac": _noun("adjective in -mara", RARE, "inclined to do"),
    "kvarap": _noun("adjective in -vara", RARE, "inclined to do"),
    "varac": _noun("adjective in -vara", RARE, "inclined to do"),
    "knu": _noun("adjective in -nu", RARE, "inclined to do"),
    "ksnu": _noun("adjective in -snu", RARE, "inclined to do"),
    "kru": _noun("adjective in -ru", RARE, "inclined to do"),
    "krukan": _noun("adjective in -ruka", RARE, "inclined to do"),
    "klukan": _noun("adjective in -luka", RARE, "inclined to do"),
    "ru": _noun("adjective in -ru", RARE, "inclined to do"),
    "ra": _noun("adjective in -ra", RARE, "inclined to do"),
    "qu": _noun("adjective in -u (vibhu, prabhu)", RARE, "being"),
    "zAkan": _noun("adjective in -āka", RARE, "inclined to do"),
    "najiN": _noun("adjective in -naj", RARE, "inclined to do"),
    "atfn": _noun("adjective in -at", RARE, "doing"),
    "vuY": _noun("agent adjective in -aka (habitual)", -3.0, "doer"),
    "vun": _noun("agent noun in -aka", -3.0, "doer"),
    "zvun": _noun("agent noun in -aka (craftsman)", -3.0, "doer"),
    "Takan": _noun("agent noun in -thaka", RARE, "doer"),
    "ktic": _noun("noun in -ti (names, benedictions)", -3.0, "doing"),
    "ktri": _noun("adjective in -trima (produced by ...)", RARE, "made by doing"),
    "ki": _noun("noun in -i", -3.0, "act of doing; doer"),
    "kin": _noun("reduplicated agent adjective in -i", RARE, "doer"),
    "iY": _noun("action noun in -i", RARE, "act of doing"),
    "in_": _noun("agent noun in -i", RARE, "doer"),
    "ani": _noun("noun in -ani (in curses)", RARE, "act of doing"),
    "ni": _noun("feminine action noun in -ni", RARE, "act of doing"),
    "ika": _noun("noun in -i naming the root", RARE, ""),
    "ikavaka": _noun("noun in -ika", RARE, ""),
    "itra": _noun("instrument noun in -itra", -3.0, "means of doing"),
    "zwran": _noun("instrument noun in -tra", -2.5, "means of doing"),
    "manin": _noun("noun in -man", -2.5, "act or agent of doing"),
    "kvanip": _noun("agent noun in -van", RARE, "doer"),
    "Nvanip": _noun("agent noun in -van", RARE, "doer"),
    "vanip": _noun("agent noun in -van", RARE, "doer"),
    "aTuc": _noun("action noun in -athu", RARE, "act of doing"),
    "naN": _noun("action noun in -na", -2.5, "act of doing"),
    "nan": _noun("action noun in -na", -2.5, "act of doing"),
    "ya": _noun("feminine action noun in -yā", RARE, "act of doing"),
    "Rvuc": _noun("feminine noun in -ikā (turn, due, debt)", RARE, "turn of doing"),
    "qara": _noun("noun in -ara", RARE, ""),
    # root nouns with a zero suffix
    "kvip": _noun("root noun (zero suffix)", EXOTIC, "doer; doing"),
    "kvin": _noun("root noun (zero suffix)", EXOTIC, "doer; doing"),
    "vic": _noun("root noun (zero suffix)", -6.0, "doer; doing"),
    "viw": _noun("root noun (zero suffix)", -6.0, "doer; doing"),
    "Rvi": _noun("root noun (zero suffix)", -6.0, "doer; doing"),
}

# Suffixes that leave no sound of their own: the bare root is the stem.
ZERO_KRT = frozenset({"kvip", "kvin", "vic", "viw", "Rvi"})

# Suffixes whose stems are indistinguishable; the right-hand name stands for both.
KRT_ALIAS = {"cAnaS": "SAnac", "tavyat": "tavya", "tfn": "tfc"}

# What a participle is called once tense and voice are taken into account.
PARTICIPLE_EN = {
    ("Satf", "lat", "active"): "present active participle",
    ("Satf", "lrt", "active"): "future active participle",
    ("SAnac", "lat", "active"): "present middle participle",
    ("SAnac", "lat", "passive"): "present passive participle",
    ("SAnac", "lrt", "active"): "future middle participle",
    ("SAnac", "lrt", "passive"): "future passive participle",
}
PARTICIPLE_GLOSS = {
    ("Satf", "lrt", "active"): "about to do",
    ("SAnac", "lat", "passive"): "being done",
    ("SAnac", "lrt", "active"): "about to do",
    ("SAnac", "lrt", "passive"): "about to be done",
}

# --- upasargas -------------------------------------------------------------------------

# vidyut's spelling of a prefix -> the citation form used in `Analysis.prefixes`.
PREFIX_CANON = {"AN": "A", "nir": "nis", "dur": "dus"}

PREFIX_GLOSS = {
    "A": "towards, back; up to",
    "ati": "beyond, over; excessively",
    "aDi": "over, above, upon",
    "anu": "after, along, following",
    "apa": "away, off",
    "api": "on, close to; also",
    "aBi": "towards, against, over",
    "ava": "down, off, away",
    "ud": "up, out",
    "upa": "near, towards, under",
    "dus": "badly, with difficulty",
    "ni": "down, into",
    "nis": "out, forth, away",
    "parA": "away, back",
    "pari": "around, about; fully",
    "pra": "forth, forward; very",
    "prati": "towards, back, against, in return",
    "vi": "apart, asunder; without",
    "sam": "together, with; completely",
    "su": "well, easily",
}

# Gati words (A. 1.4.60 ff.) that stand before a verb like a prefix: alaṃkṛ, namaskṛ, āvirbhū.
GATI_GLOSS = {
    "alam": "enough; (with kṛ) adorn, make ready",
    "namas": "homage, bow",
    "Avis": "openly, into view",
    "prAdus": "forth, into view",
    "tiras": "across, aside; out of sight",
    "antar": "within, between",
    "sat": "good, true; (with kṛ) honour, treat well",
    "sAkzAt": "before the eyes, directly",
    "astam": "home; (with gam, i) setting",
    "puras": "in front, before",
    "Srat": "trust, faith",
}
GATI_WORDS = tuple(GATI_GLOSS)
# What a noun stem in -ī / -ū (cvi, A. 5.4.50) before kṛ / bhū / as adds: svīkṛ, bhasmībhū.
CVI_GLOSS = "(made) into, becoming"

# --- secondary (taddhita) suffixes -------------------------------------------------------


class TaddhitaInfo(NamedTuple):
    stem: str        # what the suffix adds to the base, as the derived stem ends ("tva")
    name: str        # the suffix as the grammar teaches it, SLP1 ("tva", "tal")
    en: str          # label
    gloss: str       # what it adds to the meaning of the base
    genders: str     # genders the derived stem is used in
    pos: str         # nominal or indeclinable


TADDHITA_INFO = {
    "tva": TaddhitaInfo("tva", "tva", "abstract noun in -tva", "-ness", "n", "nominal"),
    "tA": TaddhitaInfo("tA", "tal", "abstract noun in -tā", "-ness", "f", "nominal"),
    "tara": TaddhitaInfo("tara", "tarap", "comparative in -tara", "more", "mfn", "nominal"),
    "tama": TaddhitaInfo("tama", "tamap", "superlative in -tama", "most", "mfn", "nominal"),
    "vat": TaddhitaInfo("vat", "matup", "possessive adjective in -vat", "possessing",
                        "mfn", "nominal"),
    "mat": TaddhitaInfo("mat", "matup", "possessive adjective in -mat", "possessing",
                        "mfn", "nominal"),
    "maya": TaddhitaInfo("maya", "mayaw", "adjective in -maya", "made of", "mfn", "nominal"),
    "in": TaddhitaInfo("in", "ini", "possessive adjective in -in", "possessing", "mfn",
                       "nominal"),
    "tas": TaddhitaInfo("tas", "tasil", "adverb in -tas", "from", "", "indeclinable"),
    "Sas": TaddhitaInfo("Sas", "Sas", "adverb in -śas", "by ...s, ... at a time", "",
                        "indeclinable"),
    # A. 5.1.115 tena tulyaM kriyA ced vatiH: an indeclinable (A. 1.1.38) "like ..."
    "vati": TaddhitaInfo("vat", "vati", "adverb of likeness in -vat", "like, as", "",
                         "indeclinable"),
}

# --- derived (sanādi) stems ----------------------------------------------------------


class SanadiInfo(NamedTuple):
    secondary: str   # value from types.SECONDARY
    en: str          # label
    gloss: str       # what it adds to the root meaning


SANADI_INFO = {
    "san": SanadiInfo("desiderative", "desiderative", "wish to"),
    "yaN": SanadiInfo("intensive", "intensive", "do repeatedly or intensely"),
    "yaNluk": SanadiInfo("intensive", "intensive (without -ya-)", "do repeatedly or intensely"),
    "Ric": SanadiInfo("causative", "causative", "cause to"),
    "RiN": SanadiInfo("causative", "stem-forming -aya-", ""),
    "kyac": SanadiInfo("denominative", "denominative (wish for, treat as)", "wish for; treat as"),
    "kAmyac": SanadiInfo("denominative", "denominative (desire)", "desire"),
    "kyaN": SanadiInfo("denominative", "denominative (behave like)", "behave like"),
    "kyaz": SanadiInfo("denominative", "denominative (become)", "become"),
    "yak": SanadiInfo("denominative", "stem-forming -ya-", ""),
    "Aya": SanadiInfo("denominative", "stem-forming -āya-", ""),
    "IyaN": SanadiInfo("denominative", "stem-forming -īya-", ""),
}

# --- vikaraṇas, tense signs and augments ------------------------------------------------


class Sign(NamedTuple):
    en: str      # label
    gloss: str   # contribution to the meaning, may be empty


VIKARANA = {
    "Sap": Sign("class 1 present stem", ""),
    "Syan": Sign("class 4 present stem", ""),
    "Snu": Sign("class 5 present stem", ""),
    "Sa": Sign("class 6 present stem", ""),
    "Snam": Sign("class 7 present stem (nasal infix)", ""),
    "u": Sign("class 8 present stem", ""),
    "SnA": Sign("class 9 present stem", ""),
    "SAnac": Sign("class 9 imperative sign", ""),
    "Ric": Sign("class 10 stem", ""),
    "yak": Sign("passive", "be (done)"),
    "sya": Sign("future", "will"),
    "tAsi~": Sign("periphrastic future", "will"),
    "cli~": Sign("aorist", "past"),
    "si~c": Sign("sigmatic aorist", "past"),
    "ksa": Sign("sa-aorist", "past"),
    "caN": Sign("reduplicated aorist", "past"),
    "aN": Sign("a-aorist", "past"),
    "ciR": Sign("passive aorist", "was (done)"),
    "Am": Sign("periphrastic perfect", "past"),
    "yAsu~w": Sign("optative / benedictive sign", "may, should"),
    "sIyu~w": Sign("optative / benedictive sign (middle)", "may, should"),
    "sip": Sign("subjunctive sign", ""),
}

AUGMENT = {
    "aw": Sign("past-tense augment", "past"),
    "Aw": Sign("past-tense augment (before a vowel)", "past"),
}

# Auxiliary roots of the periphrastic perfect.
AUXILIARY_GLOSS = {"as": "to be", "BU": "to be", "kf": "to do"}

REDUPLICATION = {
    "lit": "perfect",
    "lun": "aorist",
    "desiderative": "desiderative",
    "intensive": "intensive",
    3: "class 3 present",
}

# Feminine stem suffixes (strī-pratyaya).
FEMININE = {"wAp": "A", "cAp": "A", "qAp": "A", "NIp": "I", "NIz": "I", "NIn": "I", "UN": "U",
            "ti": "ti"}


# --- label builders --------------------------------------------------------------------


def krt_label(krt: str, tense: Optional[str] = None, voice: Optional[str] = None) -> str:
    """English name of a kṛt formation, sharpened by tense and voice for participles."""
    name = PARTICIPLE_EN.get((KRT_ALIAS.get(krt, krt), tense, voice))
    if name:
        return name
    info = KRT_INFO.get(krt)
    return info.en if info else f"derivative in {iast(krt)}"


def krt_gloss(krt: str, tense: Optional[str] = None, voice: Optional[str] = None) -> str:
    gloss = PARTICIPLE_GLOSS.get((KRT_ALIAS.get(krt, krt), tense, voice))
    if gloss:
        return gloss
    info = KRT_INFO.get(krt)
    return info.gloss if info else ""


def nominal_label_en(case: Optional[str], number: Optional[str], gender: Optional[str]) -> str:
    parts = [CASE_EN[case] if case else "", NUMBER_EN[number] if number else "",
             GENDER_EN[gender] if gender else ""]
    return " ".join(p for p in parts if p)


def nominal_label_sa(case: Optional[str], number: Optional[str], gender: Optional[str]) -> str:
    parts = [CASE_SA[case] if case else "", NUMBER_SA[number] if number else "",
             GENDER_SA[gender] if gender else ""]
    return iast(" ".join(p for p in parts if p))


_SECONDARY_SA = {"causative": "Rijanta", "desiderative": "sannanta", "intensive": "yaNanta",
                 "denominative": "nAmaDAtu"}


def verb_label_en(tense: str, person: str, number: str, voice: str,
                  pada_type: Optional[str] = None, secondary: tuple[str, ...] = ()) -> str:
    """ "3rd sg. present active", with the middle named when the endings are ātmanepada."""
    mood = TENSE_EN[tense]
    if voice == "passive":
        diathesis = "passive"
    elif pada_type == "A":
        diathesis = "middle"
    else:
        diathesis = "active"
    text = f"{PERSON_EN[person]} {NUMBER_EN[number]} {mood} {diathesis}"
    if secondary:
        text += ", " + " ".join(secondary)
    return text


def verb_label_sa(tense: str, person: str, number: str, voice_sa: str,
                  pada_type: Optional[str] = None, secondary: tuple[str, ...] = ()) -> str:
    parts = [TENSE_SA[tense], PERSON_SA[person], NUMBER_SA[number], voice_sa]
    if pada_type and voice_sa == "kartari":
        parts.append(PADA_SA[pada_type])
    parts.extend(_SECONDARY_SA[s] for s in secondary)
    return iast(" ".join(parts))


def secondary_label_sa(secondary: tuple[str, ...]) -> str:
    return iast(" ".join(_SECONDARY_SA[s] for s in secondary))
