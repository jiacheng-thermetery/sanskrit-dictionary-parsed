"""Hand-checked morpheme breakdowns, and a property test over running text."""

from __future__ import annotations

import pytest

from sktwords import paths
from sktwords.morph import Morph
from sktwords.morphemes import breakdown, joined
from sktwords.types import Analysis, Morpheme

needs_data = pytest.mark.skipif(
    not (paths.vidyut_dir() / "kosha").exists(),
    reason="vidyut data is not installed (run `skt setup`)")

KINDS = {"prefix", "augment", "reduplication", "root", "stem", "member", "vikarana",
         "secondary", "krt", "taddhita", "ending"}

# word | lemma | part of speech | form:kind of each morpheme (0 = no sound of its own)
BREAKDOWNS = """
gacCati       | gam       | verb       | gacC:root a:vikarana ti:ending
Bavati        | BU        | verb       | Bav:root a:vikarana ti:ending
karoti        | kf        | verb       | kar:root o:vikarana ti:ending
dadAti        | dA        | verb       | da:reduplication dA:root ti:ending
juhoti        | hu        | verb       | ju:reduplication ho:root ti:ending
ruRadDi       | ruD       | verb       | ruRad:root Di:ending
sunoti        | su        | verb       | su:root no:vikarana ti:ending
krIRAti       | krI       | verb       | krI:root RA:vikarana ti:ending
dIvyati       | div       | verb       | dIv:root ya:vikarana ti:ending
tudati        | tud       | verb       | tud:root a:vikarana ti:ending
corayati      | cur       | verb       | cor:root ay:vikarana a:vikarana ti:ending
laBate        | laB       | verb       | laB:root a:vikarana te:ending
paSyati       | dfS       | verb       | paSy:root a:vikarana ti:ending
agacCat       | gam       | verb       | a:augment gacC:root a:vikarana t:ending
AsIt          | as        | verb       | A:augment as:root It:ending
Bavet         | BU        | verb       | Bav:root a:vikarana i:vikarana t:ending
syAt          | as        | verb       | s:root yA:vikarana t:ending
gacCatu       | gam       | verb       | gacC:root a:vikarana tu:ending
jagAma        | gam       | verb       | ja:reduplication gAm:root a:ending
cakAra        | kf        | verb       | ca:reduplication kAr:root a:ending
baBUva        | BU        | verb       | ba:reduplication BUv:root a:ending
akArzIt       | kf        | verb       | a:augment kAr:root z:vikarana It:ending
agamat        | gam       | verb       | a:augment gam:root a:vikarana t:ending
gamizyati     | gam       | verb       | gam:root izya:vikarana ti:ending
dAsyati       | dA        | verb       | dA:root sya:vikarana ti:ending
gantAsmi      | gam       | verb       | gan:root tAs:vikarana mi:ending
aBavizyat     | BU        | verb       | a:augment Bav:root izya:vikarana t:ending
kriyate       | kf        | verb       | kri:root ya:vikarana te:ending
kArayati      | kf        | verb       | kAr:root ay:secondary a:vikarana ti:ending
jigamizati    | gam       | verb       | ji:reduplication gam:root iza:secondary a:vikarana ti:ending
cikIrzati     | kf        | verb       | ci:reduplication kIr:root za:secondary a:vikarana ti:ending
boBUyate      | BU        | verb       | bo:reduplication BU:root ya:secondary a:vikarana te:ending
samAgacCati   | samAgam   | verb       | sam:prefix A:prefix gacC:root a:vikarana ti:ending
pratyAgacCati | pratyAgam | verb       | prati:prefix A:prefix gacC:root a:vikarana ti:ending
anvapaSyat    | anudfS    | verb       | anu:prefix a:augment paSy:root a:vikarana t:ending
saMskaroti    | saMskf    | verb       | sam:prefix skar:root o:vikarana ti:ending
gataH         | gam       | participle | ga:root ta:krt s:ending
samavetAH     | samave    | participle | sam:prefix ava:prefix i:root ta:krt as:ending
kftavAn       | kf        | participle | kf:root tavAn:krt 0:ending
gacCan        | gam       | participle | gacC:root a:vikarana an:krt 0:ending
kurvARaH      | kf        | participle | kur:root v:vikarana ARa:krt s:ending
kriyamARaH    | kf        | participle | kri:root ya:vikarana mARa:krt s:ending
karizyan      | kf        | participle | kar:root izya:vikarana an:krt 0:ending
kartavyam     | kf        | participle | kar:root tavya:krt am:ending
karaRIyam     | kf        | participle | kar:root aRIya:krt am:ending
deyam         | dA        | participle | de:root ya:krt am:ending
BUtAni        | BU        | participle | BU:root ta:krt Ani:ending
gatvA         | gam       | absolutive | ga:root tvA:krt
Agamya        | Agam      | absolutive | A:prefix gam:root ya:krt
upasaMgamya   | upasaMgam | absolutive | upa:prefix sam:prefix gam:root ya:krt
gantum        | gam       | infinitive | gan:root tum:krt
devasya       | deva      | nominal    | deva:stem sya:ending
devena        | deva      | nominal    | deva:stem ina:ending
devAnAm       | deva      | nominal    | devA:stem nAm:ending
senayA        | senA      | nominal    | senay:stem A:ending
agninA        | agni      | nominal    | agni:stem nA:ending
nadyAH        | nadI      | nominal    | nady:stem As:ending
pitaram       | pitf      | nominal    | pitar:stem am:ending
rAjYA         | rAjan     | nominal    | rAjY:stem A:ending
manasA        | manas     | nominal    | manas:stem A:ending
PalAni        | Pala      | nominal    | Pala:stem Ani:ending
BagavAn       | Bagavat   | nominal    | BagavAn:stem 0:ending
kartAram      | kf        | nominal    | kar:root tAr:krt am:ending
tasmin        | tad       | nominal    | ta:stem smin:ending
tatra         | tatra     | indeclinable | tatra:stem
kaScit        | kim       | nominal    | ka:stem s:ending cit:member
mattaH        | asmad     | nominal    | mat:stem tas:taddhita
Sriyam        | SrI       | nominal    | Sriy:stem am:ending
enam          | ena       | nominal    | ena:stem m:ending
"""

# Bhagavadgita 2.11-38, word by word; a hyphen joins the members of a compound.
TEXT = """
aSocyAn anvaSocaH tvam prajYA-vAdAn ca BAzase gata-asUn agata-asUn ca na anuSocanti paRqitAH
na tu eva aham jAtu na Asam na tvam na ime jana-aDipAH na ca eva na BavizyAmaH sarve vayam
ataH param
dehinaH asmin yaTA dehe kOmAram yOvanam jarA taTA deha-antara-prAptiH DIraH tatra na muhyati
mAtrA-sparSAH tu kOnteya SIta-uzRa-suKa-duHKa-dAH Agama-apAyinaH anityAH tAn titikzasva BArata
yam hi na vyaTayanti ete puruzam puruza-fzaBa sama-duHKa-suKam DIram saH amftatvAya kalpate
na asataH vidyate BAvaH na aBAvaH vidyate sataH uBayoH api dfzwaH antaH tu anayoH
tattva-darSiBiH
avinASi tu tat vidDi yena sarvam idam tatam vinASam avyayasya asya na kaScit kartum arhati
antavantaH ime dehAH nityasya uktAH SarIriRaH anASinaH aprameyasya tasmAt yuDyasva BArata
yaH enam vetti hantAram yaH ca enam manyate hatam uBO tO na vijAnItaH na ayam hanti na hanyate
na jAyate mriyate vA kadAcit na ayam BUtvA BavitA vA na BUyaH ajaH nityaH SASvataH ayam
purARaH na hanyate hanyamAne SarIre
veda avinASinam nityam yaH enam ajam avyayam kaTam saH puruzaH pArTa kam GAtayati hanti kam
vAsAMsi jIrRAni yaTA vihAya navAni gfhRAti naraH aparARi taTA SarIrARi vihAya jIrRAni anyAni
saMyAti navAni dehI
na enam Cindanti SastrARi na enam dahati pAvakaH na ca enam kledayanti ApaH na Sozayati mArutaH
acCedyaH ayam adAhyaH ayam akledyaH aSozyaH eva ca nityaH sarva-gataH sTARuH acalaH ayam
sanAtanaH
avyaktaH ayam acintyaH ayam avikAryaH ayam ucyate tasmAt evam viditvA enam na anuSocitum arhasi
aTa ca enam nitya-jAtam nityam vA manyase mftam taTA api tvam mahA-bAho na enam Socitum arhasi
jAtasya hi DruvaH mftyuH Druvam janma mftasya ca tasmAt aparihArye arTe na tvam Socitum arhasi
avyakta-AdIni BUtAni vyakta-maDyAni BArata avyakta-niDanAni eva tatra kA paridevanA
AScaryavat paSyati kaScit enam AScaryavat vadati taTA eva ca anyaH AScaryavat ca enam anyaH
SfRoti SrutvA api enam veda na ca eva kaScit
dehI nityam avaDyaH ayam dehe sarvasya BArata tasmAt sarvARi BUtAni na tvam Socitum arhasi
sva-Darmam api ca avekzya na vikampitum arhasi DarmyAt hi yudDAt SreyaH anyat kzatriyasya na
vidyate
yadfcCayA ca upapannam svarga-dvAram apAvftam suKinaH kzatriyAH pArTa laBante yudDam IdfSam
aTa cet tvam imam Darmyam saMgrAmam na karizyasi tataH sva-Darmam kIrtim ca hitvA pApam
avApsyasi
akIrtim ca api BUtAni kaTayizyanti te avyayAm saMBAvitasya ca akIrtiH maraRAt atiricyate
BayAt raRAt uparatam maMsyante tvAm mahA-raTAH yezAm ca tvam bahu-mataH BUtvA yAsyasi lAGavam
avAcya-vAdAn ca bahUn vadizyanti tava ahitAH nindantaH tava sAmarTyam tataH duHKataram nu kim
hataH vA prApsyasi svargam jitvA vA Bokzyase mahIm tasmAt uttizWa kOnteya yudDAya
kfta-niScayaH
suKa-duHKe same kftvA lABa-alABO jaya-ajayO tataH yudDAya yujyasva na evam pApam avApsyasi
"""

# Words of the passage that have no reading: adverbs in -vat are not in vidyut's kosha.
KNOWN_GAPS = {"AScaryavat"}


def _breakdown_rows():
    for line in BREAKDOWNS.strip().splitlines():
        pada, lemma, pos, pieces = (cell.strip() for cell in line.split("|"))
        want = [tuple(piece.split(":")) for piece in pieces.split()]
        want = [("" if form == "0" else form, kind) for form, kind in want]
        yield pytest.param(pada, lemma, pos, want, id=pada)


def _text():
    padas, members = [], []
    for token in TEXT.split():
        *before, last = token.split("-")
        members.extend(before)
        padas.append(last)
    return padas, members


def _distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _check(word: str, morphemes: list[Morpheme]) -> None:
    """The pieces are well formed and give the word back up to sandhi at their seams."""
    assert morphemes, word
    for m in morphemes:
        assert m.kind in KINDS, (word, m)
        assert m.label, (word, m)
        # an ending may be empty, and so may a ṇic the grammar elides (kAryate)
        assert m.form or m.kind == "ending" or m.label.endswith(", elided"), (word, m)
    seams = max(sum(1 for m in morphemes if m.form) - 1, 0)
    assert _distance(joined(morphemes), word) <= 2 * seams, (word, joined(morphemes))


@pytest.fixture(scope="module")
def morph():
    return Morph()


def _reading(morph, pada, lemma, pos) -> Analysis:
    found = [a for a in morph.analyze(pada) if a.lemma == lemma and a.pos == pos]
    assert found, f"{pada}: no reading {lemma} / {pos}"
    return found[0]


@needs_data
@pytest.mark.parametrize("pada, lemma, pos, want", list(_breakdown_rows()))
def test_breakdown(morph, pada, lemma, pos, want):
    a = _reading(morph, pada, lemma, pos)
    got = breakdown(a)
    assert [(m.form, m.kind) for m in got] == want
    _check(a.pada, got)


@needs_data
def test_labels_and_glosses(morph):
    by_kind = {m.kind: m for m in breakdown(_reading(morph, "samavetAH", "samave", "participle"))}
    assert by_kind["prefix"].label == "upasarga" and by_kind["prefix"].gloss
    assert by_kind["root"].label == "√i (class 2)" and "go" in by_kind["root"].gloss
    assert by_kind["krt"].label == "kta (past passive participle)"
    assert by_kind["ending"].label == "jas (nom. pl.)"

    pieces = breakdown(_reading(morph, "jigamizati", "gam", "verb"))
    assert pieces[0].label == "reduplication (desiderative)"
    assert pieces[2].label == "san (desiderative)" and pieces[2].gloss == "wish to"
    assert pieces[-1].label == "tip (3rd sg. parasmaipada)" and pieces[-1].gloss == "he/she/it"

    pieces = breakdown(_reading(morph, "kriyate", "kf", "verb"))
    assert pieces[1].label == "yak (passive)"
    assert breakdown(_reading(morph, "agacCat", "gam", "verb"))[0].gloss == "past"
    assert breakdown(_reading(morph, "devasya", "deva", "nominal"))[-1].gloss == "of"
    assert breakdown(_reading(morph, "Agamya", "Agam", "absolutive"))[-1].label == "lyap (absolutive)"


@needs_data
def test_periphrastic_perfect_shows_the_auxiliary(morph):
    pieces = breakdown(_reading(morph, "cintayAmAsa", "cint", "verb"))
    kinds = [m.kind for m in pieces]
    assert kinds.count("root") == 2
    assert any(m.label == "√as (auxiliary)" for m in pieces)
    assert any(m.form == "Am" and "periphrastic perfect" in m.label for m in pieces)


@needs_data
def test_exact_join_without_sandhi(morph):
    for pada, lemma, pos in [("gacCati", "gam", "verb"), ("devasya", "deva", "nominal"),
                             ("gatvA", "gam", "absolutive"), ("gantum", "gam", "infinitive"),
                             ("rAjYA", "rAjan", "nominal"), ("gamizyati", "gam", "verb")]:
        a = _reading(morph, pada, lemma, pos)
        assert joined(breakdown(a)) == a.pada


@needs_data
def test_merged_vowels_are_undone(morph):
    # e of samavetAs is a + i; the pieces show the vowels before they merged
    a = _reading(morph, "samavetAH", "samave", "participle")
    assert joined(breakdown(a)) == "samavaitaas"
    # the pronoun's own two vowels are not a seam
    assert [m.form for m in breakdown(_reading(morph, "tAn", "tad", "nominal"))] == ["ta", "an"]


@needs_data
def test_final_stop_follows_the_word_asked_about(morph):
    for pada in ("tat", "tad"):
        a = morph.analyze(pada)[0]
        assert joined(breakdown(a)) == pada


@needs_data
def test_stem_breakdown(morph):
    gata = morph.stem_analyses("gata")[0]
    assert [(m.form, m.kind) for m in breakdown(gata)] == [("ga", "root"), ("ta", "krt")]
    deva = [a for a in morph.stem_analyses("deva") if a.lemma == "deva"][0]
    assert [(m.form, m.kind) for m in breakdown(deva)] == [("deva", "stem")]
    for stem in ("rAja", "mahA", "yogi", "Agata", "vAk"):
        for a in morph.stem_analyses(stem):
            _check(stem, breakdown(a))


def test_fallback_without_a_kosha_entry():
    a = Analysis(pada="devasya", pos="nominal", lemma="deva", stem="deva", gender="m",
                 case="gen", number="sg")
    assert [(m.form, m.kind) for m in breakdown(a)] == [("deva", "stem"), ("sya", "ending")]
    a = Analysis(pada="tatra", pos="indeclinable", lemma="tatra")
    assert [(m.form, m.kind) for m in breakdown(a)] == [("tatra", "stem")]


def test_joined():
    assert joined([Morpheme("ga", "root", "x"), Morpheme("ta", "krt", "x"),
                   Morpheme("", "ending", "x")]) == "gata"


@needs_data
def test_every_reading_of_the_hand_checked_words(morph):
    for row in _breakdown_rows():
        pada = row.values[0]
        for a in morph.analyze(pada):
            _check(a.pada, breakdown(a))


# --- running text ------------------------------------------------------------------------------


def test_text_is_long_enough():
    padas, members = _text()
    assert len(padas) + len(members) >= 300
    assert len(set(padas)) >= 200


@needs_data
def test_running_text_is_analysed(morph):
    padas, members = _text()
    missing = {pada for pada in padas if not morph.analyze(pada)}
    assert missing <= KNOWN_GAPS, sorted(missing - KNOWN_GAPS)
    no_stem = {stem for stem in members if not morph.is_stem(stem)}
    assert not no_stem, sorted(no_stem)
    assert all(morph.stem_analyses(stem) for stem in set(members))


@needs_data
def test_running_text_breaks_down(morph):
    padas, members = _text()
    readings = 0
    for pada in sorted(set(padas)):
        for a in morph.analyze(pada):
            _check(a.pada, breakdown(a))
            readings += 1
    for stem in sorted(set(members)):
        for a in morph.stem_analyses(stem):
            _check(a.pada, breakdown(a))
            readings += 1
    assert readings >= 300


@needs_data
def test_running_text_first_readings(morph):
    # the first reading names the right word for these everyday forms of the passage
    want = {
        "tvam": "yuzmad", "aham": "asmad", "na": "na", "ca": "ca", "eva": "eva", "ayam": "idam",
        "enam": "ena", "saH": "tad", "yaH": "yad", "kaScit": "kim", "hanti": "han",
        "hanyate": "han", "manyate": "man", "paSyati": "dfS", "vadati": "vad", "SfRoti": "Sru",
        "arhasi": "arh", "BUtvA": "BU", "kftvA": "kf", "kartum": "kf",
        "Socitum": "Suc", "dehe": "deha", "SarIre": "SarIra", "dehI": "dehin", "naraH": "nara",
        "puruzaH": "puruza", "BUtAni": "BUta", "jAyate": "jan", "mriyate": "mf", "ucyate": "vac",
        "karizyasi": "kf", "avApsyasi": "avAp", "uttizWa": "utTA", "vihAya": "vihA",
        "gfhRAti": "grah", "dahati": "dah", "vetti": "vid", "vidDi": "vid", "jitvA": "ji",
        "tasmAt": "tad", "yena": "yad", "sarvam": "sarva", "idam": "idam", "tatra": "tatra",
        "kOnteya": "kOnteya", "BArata": "BArata", "mahIm": "mahI", "kIrtim": "kIrti",
    }
    wrong = {pada: morph.analyze(pada)[0].lemma for pada, lemma in want.items()
             if morph.analyze(pada)[0].lemma != lemma}
    assert not wrong


# --------------------------------------------------------------------------- #
# Review fixes and the readings Morph builds itself
# --------------------------------------------------------------------------- #

def _root_piece(morph, pada, lemma, pos):
    return next(m for m in breakdown(_reading(morph, pada, lemma, pos)) if m.kind == "root")


@needs_data
@pytest.mark.parametrize("pada, lemma, pos, word", [
    ("sIdati", "sad", "verb", "sit"),       # the dhātupāṭha's "to go, to lose power ..."
    ("patati", "pat", "verb", "fall"),      # "to go"
    ("nayati", "nI", "verb", "lead"),       # "to obtain, to carry"
    ("hitam", "DA", "participle", "put"),   # "to wear, to obey"
    ("BuNkte", "Buj", "verb", "eat"),
])
def test_root_is_glossed_from_the_dictionary(morph, pada, lemma, pos, word):
    assert word in _root_piece(morph, pada, lemma, pos).gloss


@needs_data
def test_root_gloss_uses_the_lexicon_passed_in(morph):
    class Fake:
        def root_gloss(self, root, gana=None, prefixes=(), hint=None, full=False):
            from sktwords.types import Gloss
            return [Gloss(root, "", "FAKE " + root, "builtin")]
    a = _reading(morph, "gacCati", "gam", "verb")
    assert next(m for m in breakdown(a, lexicon=Fake()) if m.kind == "root").gloss == "FAKE gam"


@needs_data
@pytest.mark.parametrize("pada, lemma, label", [
    ("jagAma", "gam", "ṇal (3rd sg. parasmaipada)"),
    ("dadO", "dA", "ṇal (3rd sg. parasmaipada)"),
    ("jajYe", "jan", "eś (3rd sg. ātmanepada)"),
    ("cakrus", "kf", "us (3rd pl. parasmaipada)"),
])
def test_perfect_endings_name_the_substitute(morph, pada, lemma, label):
    assert breakdown(_reading(morph, pada, lemma, "verb"))[-1].label == label


@needs_data
@pytest.mark.parametrize("pada, lemma, want", [
    ("gurUn", "guru", ["gurU", "n"]), ("agnIn", "agni", ["agnI", "n"]),
    ("nadIs", "nadI", ["nadI", "s"]), ("rAmAn", "rAma", ["rAma", "an"]),
])
def test_accusative_plural_keeps_the_long_vowel_with_the_stem(morph, pada, lemma, want):
    a = next(r for r in morph.analyze(pada) if r.lemma == lemma and r.case == "acc")
    assert [m.form for m in breakdown(a)] == want


@needs_data
def test_injunctive_has_no_augment(morph):
    a = next(r for r in morph.analyze("BUs") if r.tense == "lun")
    got = breakdown(a)
    assert [(m.form, m.kind) for m in got] == [("BU", "root"), ("s", "ending")]
    assert "be" in got[0].gloss


@needs_data
@pytest.mark.parametrize("pada, lemma, want", [
    ("guhyatamam", "guhyatama", [("guhya", "stem"), ("tama", "taddhita"), ("m", "ending")]),
    ("AScaryavAn", "AScaryavat", [("AScarya", "stem"), ("vAn", "taddhita"), ("", "ending")]),
    ("avivekitA", "avivekitA", [("aviveki", "stem"), ("tA", "taddhita"), ("", "ending")]),
    ("tejomayI", "tejomaya", [("tejo", "stem"), ("mayI", "taddhita"), ("", "ending")]),
])
def test_secondary_derivative_breakdown(morph, pada, lemma, want):
    a = _reading(morph, pada, lemma, "nominal")
    got = breakdown(a)
    assert [(m.form, m.kind) for m in got] == want
    assert got[0].gloss and got[1].gloss                # the base's meaning, the suffix's


@needs_data
def test_denominative_breakdown(morph):
    got = breakdown(_reading(morph, "putrIyati", "putrIy", "verb"))
    assert [(m.form, m.kind) for m in got] == [
        ("putrI", "stem"), ("ya", "secondary"), ("a", "vikarana"), ("ti", "ending")]
    assert got[0].label == "putra (noun stem)" and "son" in got[0].gloss
    assert got[1].label.startswith("kyac")


@needs_data
@pytest.mark.parametrize("pada, lemma, pos, first, label", [
    ("alaMkaroti", "alaMkf", "verb", "alam", "gati"),
    ("namaskftya", "namaskf", "absolutive", "namas", "gati"),
    ("AvirBavati", "AvirBU", "verb", "Avis", "gati"),
    ("svIkaroti", "svIkf", "verb", "svI", "gati: sva with cvi (-ī)"),
    ("BasmIBavati", "BasmIBU", "verb", "BasmI", "gati: bhasma with cvi (-ī)"),
])
def test_gati_is_a_piece_of_its_own(morph, pada, lemma, pos, first, label):
    got = breakdown(_reading(morph, pada, lemma, pos))
    assert (got[0].form, got[0].kind, got[0].label) == (first, "prefix", label)
    assert got[0].gloss
    assert any(m.kind == "root" for m in got)
