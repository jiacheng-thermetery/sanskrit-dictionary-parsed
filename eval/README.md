# Evaluation sets from the Digital Corpus of Sanskrit

Two files of sandhied lines with their gold segmentation, lemmas and
morphology, for measuring an analyzer of classical Sanskrit:

| file             | lines | words  | size    |
|------------------|------:|-------:|--------:|
| `dcs_dev.jsonl`  | 2,875 | 23,962 | 2.83 MB |
| `dcs_test.jsonl` | 2,829 | 25,093 | 2.93 MB |

Tune on dev; report on test. Everything else that is classical in the corpus
is training data: 198 texts, 8,484 chapters, 577,093 lines, 4,343,637 words.
The frequency tables under `sktwords/resources/freq_*.tsv.gz` are counted from
that training portion only.

Both files and the tables are written by `tools/build_dcs_resources.py`; nothing
here is edited by hand.

## Source and licence

The data come from the CoNLL-U release of the **Digital Corpus of Sanskrit**
(DCS), <https://github.com/OliverHellwig/sanskrit>, directory
`dcs/data/conllu`, at commit `8aeed5a` (24 August 2026). DCS is licensed under
[Creative Commons BY 4.0](https://creativecommons.org/licenses/by/4.0/). The
files here, and the frequency tables, are derived from it: converted to SLP1,
re-spelled in the conventions described below, filtered, and in places
corrected against the printed text. They are redistributed under the same
CC BY 4.0 licence. Please cite the corpus as its author asks:

```
@Manual{dcs,
  title  = {{The Digital Corpus of Sanskrit (DCS)}},
  author = {Hellwig, Oliver},
  year   = {2010--2024}
}
```

## Which texts

**Vedic is left out entirely**, from training as well as from dev and test.
That is every text DCS dates to its earliest period, plus a few later-dated
ones that are Vedic in language or made up largely of Vedic citations:

- Saṃhitās and supplements: Ṛgveda, Ṛgvedakhilāni, Atharvaveda (Śaunaka),
  Atharvaveda (Paippalāda), Maitrāyaṇīsaṃhitā, Kāṭhakasaṃhitā,
  Taittirīyasaṃhitā, Vājasaneyisaṃhitā (Mādhyandina)
- Brāhmaṇas: Aitareya-, Śatapatha-, Jaiminīya-, Pañcaviṃśa-, Gopatha-,
  Kauṣītaki-, Taittirīya-, Ṣaḍviṃśa-, Sāmavidhānabrāhmaṇa,
  Jaiminīya-Upaniṣad-Brāhmaṇa
- Āraṇyakas: Aitareya-Āraṇyaka, Śāṅkhāyanāraṇyaka, Taittirīyāraṇyaka,
  Kaṭhāraṇyaka
- Early Upaniṣads: Bṛhadāraṇyaka-, Chāndogya-, Aitareya-, Taittirīya-,
  Kauṣītaki-, Kaṭha-, Muṇḍaka-, Śvetāśvataropaniṣad
- Śrautasūtras: Baudhāyana-, Āpastamba-, Āśvālāyana-, Kātyāyana-,
  Bhāradvāja-, Vaikhānasa-, Drāhyāyaṇa-, Jaiminīya-, Vārāha-, Mānava-,
  Hiraṇyakeśi-, Lāṭyāyana-, Śāṅkhāyanaśrautasūtra, Vaitānasūtra
- Gṛhyasūtras: Kauśikasūtra, Vārāha-, Gobhila-, Vaikhānasa-, Jaimini-,
  Pāraskara-, Hiraṇyakeśi-, Khādira-, Āpastamba-, Āśvalāyana-, Bhāradvāja-,
  Baudhāyana-, Śāṅkhāyana-, Mānava-, Kāṭhaka-, Kauṣītakagṛhyasūtra
- Dharmasūtras of the Vedic schools: Gautama-, Baudhāyana-, Āpastamba-,
  Vasiṣṭhadharmasūtra
- Ancillary: Nirukta, Ṛgvidhāna, Ṛgvedavedāṅgajyotiṣa, Atharvavedapariśiṣṭa,
  Atharvaprāyaścittāni, Kauśikasūtradārilabhāṣya, Kauśikasūtrakeśavapaddhati

That is 71 of the 271 texts. In addition, every chapter that carries
dependency annotation (the Vedic Treebank layer) is left out wherever it
occurs, which removes 74 chapters of otherwise classical texts: Mahābhārata
36, Arthaśāstra 9, Rāmāyaṇa 5, Suśrutasaṃhitā 4, Carakasaṃhitā 3,
Aṣṭāṅgahṛdayasaṃhitā 2, Buddhacarita 2, Manusmṛti 2, Viṣṇupurāṇa 2, and one
each of Abhidharmakośa, Avadānaśataka, Bhāratamañjarī, Haṭhayogapradīpikā,
Kāmasūtra, Kūrmapurāṇa, Matsyapurāṇa, Nyāyabindu, Rasaratnasamuccayaṭīkā.

The other 200 texts count as classical: the epics and Purāṇas, kāvya, śāstra
of every kind (law, medicine, alchemy, philosophy, grammar, poetics,
lexica), tantra, narrative, and the Buddhist texts. Three groups in it are
judgment calls: the late Upaniṣads (Amṛtabindu, Brahmabindu, Garbha,
Nādabindu, Śira'upaniṣad), the Vaikhānasadharmasūtra, and works in Buddhist
Hybrid Sanskrit (Lalitavistara, Saddharmapuṇḍarīka, Divyāvadāna). The
complete lists are in the builder (`VEDIC_TEXTS`) and in the file its
`--summary` option writes.

## The split

No random numbers are involved; the split is a function of file names and line
counts.

1. Dev and test draw on four genres, each with a list of texts
   (`EVAL_GENRES` in the builder): **epic** (Mahābhārata, Rāmāyaṇa), **kāvya**
   (18 texts, among them Kumārasaṃbhava, Kirātārjunīya, Buddhacarita,
   Saundarānanda, Meghadūta), **śāstra** (21 texts: dharma, artha, kāma,
   medicine, yoga, sāṃkhya, nyāya, poetics, astronomy) and **narrative
   prose** (Hitopadeśa, Tantrākhyāyikā, Śukasaptati, Vetālapañcaviṃśatikā,
   Daśakumāracarita).
2. A *unit* is a whole text, or one chapter of a text longer than 1,000
   lines. Units are never divided, so no chapter has lines on two sides.
3. Within a genre the units are visited in the order of the SHA-1 of their
   names. The parity of the hash picks dev (even) or test (odd). The unit is
   taken if that side has not yet reached 740 corpus lines for the genre and
   the unit does not push it more than 12 % beyond.
4. Everything not taken is training data.

The quota is set so that each file stays under 3 MB. The units that were
taken:

| side | text | chapters |
|------|------|----------|
| dev  | Mahābhārata | 2.47, 3.139, 3.257, 5.30, 6.74, 6.115, 12.95, 13.141 |
| dev  | Rāmāyaṇa | Bā 53, Bā 65, Ay 49, Yu 38, Utt 88 |
| dev  | Buddhacarita | 1, 9, 10, 14 |
| dev  | Saundarānanda | 4, 5 |
| dev  | Kirātārjunīya | 7 |
| dev  | Manusmṛti | 7 |
| dev  | Viṣṇusmṛti | 19 |
| dev  | Suśrutasaṃhitā | Sū 36, Cik 3, Utt 65 |
| dev  | Yogasūtrabhāṣya | on 1.23, 2.32, 2.41 |
| dev  | Sāṃkhyakārikābhāṣya | on 47 |
| dev  | Tantrākhyāyikā | 1 |
| dev  | Daśakumāracarita | 1.1 |
| test | Mahābhārata | 1.81, 1.188, 5.88, 9.55 |
| test | Rāmāyaṇa | Ay 94, Ār 23, Ār 43 |
| test | Buddhacarita | 8 |
| test | Saundarānanda | 7, 11 |
| test | Kirātārjunīya | 15 |
| test | Kumārasaṃbhava | 5 |
| test | Caurapañcaśikā | whole text |
| test | Aṣṭāṅgahṛdayasaṃhitā | Sū 9, Cik 20, Utt 40 |
| test | Carakasaṃhitā | Nid 2 |
| test | Suśrutasaṃhitā | Sū 24, Nid 16, Utt 66 |
| test | Kāmasūtra | 6.2 |
| test | Viṣṇusmṛti | 30, 33 |
| test | Yogasūtrabhāṣya | on 1.35, 4.7 |
| test | Sāṃkhyakārikābhāṣya | on 17, 59 |
| test | Daśakumāracarita | 1.3, 1.5, 2.6 |
| test | Śukasaptati | 3, 6, 9, 21, 26 |
| test | Vetālapañcaviṃśatikā | whole text |

|                        | dev   | test  |
|------------------------|------:|------:|
| texts drawn on         | 12    | 17    |
| chapters               | 31    | 36    |
| corpus lines           | 3,102 | 3,126 |
| corpus words           | 26,271| 29,311|
| **lines kept**         | 2,875 | 2,829 |
| words in kept lines    | 23,962| 25,093|
| of them epic           | 751   | 741   |
| kāvya                  | 728   | 715   |
| śāstra                 | 741   | 689   |
| narrative prose        | 655   | 684   |

A corpus line is kept when

- it has 3 to 40 words (242 lines fall outside),
- every word has an un-sandhied form in DCS and the words account for the
  whole printed line (127 lines do not), and
- every form, after the corrections described under "Reconstructed forms",
  reproduces the printed line by regular sandhi (155 lines do not).

Stock phrases recur across the corpus, so a few kept lines also occur word for
word in training (63 in dev, 91 in test) and two occur in both dev and test
(`Bavanti cAtra`, `yaTovAca BagavAn DanvantariH`). Parallel verses that differ
in a word or two are not detected.

## File format

One JSON object per line:

```json
{"id": "dcs-27781",
 "text": "AHS, Sū., 9",
 "surface": "dravyam eva rasAdInAM SrezWaM te hi tadASrayAH",
 "gold": [
  {"form": "dravyam", "lemma": "dravya", "upos": "NOUN",
   "feats": {"pos": "nominal", "case": "nom", "number": "sg", "gender": "n"}},
  {"form": "eva", "lemma": "eva", "upos": "PART", "feats": {"pos": "indeclinable"}},
  {"form": "rasa", "lemma": "rasa", "upos": "NOUN", "feats": {"pos": "stem"}, "cpd": true},
  {"form": "AdInAm", "lemma": "Adi", "upos": "NOUN",
   "feats": {"pos": "nominal", "case": "gen", "number": "pl", "gender": "m"}},
  ...
 ]}
```

| field | meaning |
|-------|---------|
| `id` | `dcs-` and the DCS sentence id |
| `text` | DCS citation of the chapter (kept in DCS's own spelling) |
| `surface` | the printed line in SLP1, as DCS has it: sandhied, words that sandhi fuses written together, anusvāra and avagraha as printed |
| `gold[].form` | the un-sandhied word in SLP1, kosha conventions (below) |
| `gold[].lemma` | the lemma in SLP1, kosha conventions |
| `gold[].lemma_alt` | optional: other lemmas that are equally right (below) |
| `gold[].upos` | DCS's universal part-of-speech tag |
| `gold[].feats` | morphology in the vocabulary of `sktwords.types` |
| `gold[].cpd` | `true` for a non-final member of a compound; absent otherwise |

`feats` holds:

- `pos`: `verb`, `nominal`, `participle`, `absolutive`, `infinitive`,
  `indeclinable`, or `stem` (exactly when `cpd` is true)
- `case` (`nom acc ins dat abl gen loc voc`), `number` (`sg du pl`),
  `gender` (`m f n`) for anything declined
- `person` (`1 2 3`) and `tense` (a lakāra: `lat lit lut lrt let lot lan
  vidhilin ashirlin lun lrn`) for finite verbs
- `participle`: `past` (kta, ktavatu), `present`, `future`, `perfect`,
  `gerundive`
- `voice`: `passive` where DCS marks it

The lakāra is derived from DCS's tense, mood and formation features: present
indicative `lat`, optative `vidhilin`, imperative `lot`, imperfect `lan`,
future `lrt`, periphrastic future `lut`, conditional `lrn`, precative
`ashirlin`, subjunctive `let`; a past tense is `lun` when DCS names an aorist
formation or marks it injunctive or passive, and `lit` otherwise. This mapping
is the builder's reading of DCS's labels and has not been checked against a
second annotation; treat `tense` as less reliable than case, number, gender
and person.

## Conventions

The gold follows vidyut's kosha, so that a `form` can be looked up there as it
stands; 97.1 % of the full words of the training data and 98.9 % of the
compound members can. DCS differs in the following ways, each of which the
builder converts.

**Spelling**

| DCS | here | |
|-----|------|-|
| `rāmaḥ`, `punaḥ`, `pituḥ` | `rAmas`, `punar`, `pitur` | final visarga is written as the `s` or `r` it stands for. It is `r` when the lemma ends in `r`, in the vocative (`pitar`) and genitive-ablative (`pitur`) singular of stems in `ṛ`, and in `ahar`; otherwise `s`. |
| `vanaṃ` | `vanam` | final anusvāra is `m` |
| `saṃcaya`, `kiṃnara` | `saYcaya`, `kinnara` | anusvāra before a stop or a nasal is the nasal of that class; before a semivowel, sibilant or `h` it stays (`saMyoga`, `saMskAra`) |
| `tad`, `abhavad` | `tat`, `aBavat` | a final voiced stop of a full word is devoiced |
| `gachati` | `gacCati` | `ch` after a vowel is doubled |
| `mad`, `tvad`, `ka`, `ubh`, `tya` | `asmad`, `yuzmad`, `kim`, `uBa`, `tyad` | pronoun lemmas |
| `bhagavant`, `jagant` | `Bagavat`, `jagat` | lemmas of stems in `-at` |
| `kḷp`, `prakṝ` | `kxp`, `prakF` | (DCS writes `ḷ` and `ṝ` with stray code points) |

**Words**

- A compound is given member by member. A non-final member has `cpd: true`
  and stands in its compound form: `mahA`, `rAja`, `tad`, `manas`, and with a
  pada-final consonant where the stem ends in one that cannot end a word
  (`vAk` for `vāc`, `dik` for `diś`, `zaw` for `ṣaṣ`).
- DCS leaves indeclinable first members unmarked (`a-`, `an-`, `su-`, `sa-`,
  `ati-`, `nAnA-` and the like are particles or adverbs there). They are
  marked `cpd` here: always for the bound prefixes `a an su ku dus nis sa`,
  and otherwise when the indeclinable ends in a vowel and is printed solid
  with a following consonant, which two separate words never are. Particles
  that some editions print solid (`natu`, `tathāhi`) are excepted by a list.
- DCS treats the indefinites as one word with a lemma of their own:
  `kaScit`, `kecit`, `kasyacit`, `kiYcit` (lemma `kaScit`, with `kim` as
  `lemma_alt`), `kvacit` (lemma `kvacid`), `kadAcit` (lemma `kadAcid`). The
  kosha has `kas` and `cit` only.
- DCS splits off a few suffixes as words: `-tvAt` after a compound member
  (lemma `tva`), `-Adikam` (lemma `Adika`).

**Lemmas**

- A noun, adjective or pronoun has its stem.
- A verb, and every participle, absolutive and infinitive, has its root with
  the preverbs fused by sandhi, as dictionaries list it: `Agam`, `saNgam`,
  `praRam`, `aDizWA`, `upe`. `lemma_alt` gives the bare root (`gam`, `gam`,
  `nam`, `sTA`, and both `i` and `I` for `upe`, which either root gives). It
  is found through the `preverbs` column of DCS's dictionary, for 9,905 of
  the 9,994 prefixed verbs listed there.
- A causative or tenth-class verb is filed under its stem in `-ay`
  (`kAray`, `cintay`, `pUjay`). `lemma_alt` adds the kosha's spelling in `-i`
  (`kAri`, `cinti`, `pUji`), and the root where the stem without `-ay` is a
  DCS root or the kosha derives the `-i` stem from one (`kf`, `cint`). A
  tenth-class root that differs from its stem by guṇa has no such alternate
  (`coday` has `codi` but not `cud`).

**Reconstructed forms**

DCS marks most un-sandhied forms as reconstructed: 78 % of the words of the
classical texts, and about nine in ten in the epics and in most texts the
evaluation sets draw on. A reconstructed form is generated from lemma and
features rather than read off the text, and it has systematic faults:

| printed | DCS form | fault |
|---------|----------|-------|
| `rasena` | `raseṇa` | retroflexion applied or omitted wrongly |
| `rājan` (voc.), `himavān` | `rājñ`, `himavant` | a bare stem for the nominative or vocative |
| `rāma` (voc.) | `rāmaiḥ` | the instrumental plural for the vocative singular of every a-stem |
| `me`, `tava`, `tvām` | `mama`, `te`, `tvā` | one fixed form per case where the language has two |
| `prayatnataḥ` | `prayatnāt` | an adverb in `-tas` analysed as an ablative |
| `sumukhī`, `rudantī` | `sumukhā`, `rudatī` | a feminine in `-ā` for one in `-ī`; the weak stem of a present participle |
| `pathi`, `patyuḥ`, `sakhā` | `pathini`, `pateḥ`, `sakhiḥ` | regular endings on an irregular stem |

The builder therefore checks every form against the printed line: the forms
of each printed chunk are joined by `sktwords.evalkit.sandhi_join` and must
give the chunk. Where they do not, one form of the chunk is replaced by a
candidate that does: an un-sandhied reading of the printed word, or the DCS
form with a different ending, within two edits of the DCS form; forms of the
personal pronouns and `-tas` adverbs are admitted at any distance. Of several
candidates the nearest wins; between equally near ones, one that keeps a
final `s` of the DCS form (outside the nominative and vocative singular and
the dual), then one that stands in the text unchanged. When that does not
decide, nothing is replaced. `n`/`ṇ` inside a word is taken from the print
when the trigger lies in the same word. Over the classical corpus 3,052,092
chunks check out (85,326 of them after a replacement) and 15,134 do not; a
further 10,694 contain something that cannot be transliterated.

A line with a chunk that still fails is not in dev or test. In training,
reconstructed forms of failing chunks are left out of the form and stem tables
(44,549 words, 1.0 %); their lemmas and tags are still counted.

What this cannot catch is a wrong form that sandhi happens to turn into the
same print, and a few wrong choices between candidates (a short final `i` for
a long one before `iva`, for instance).

## Scoring

`sktwords.evalkit` reads the files and scores a segmentation:

```python
from sktwords.evalkit import evaluate, iter_eval, score_line, aggregate

def segment(surface):            # the analyzer under test
    ...                          # -> [(pada, lemma), ...] in text order

print(evaluate("eval/dcs_dev.jsonl", segment))
```

A prediction is a list of `(pada, lemma)` or `(pada, lemma,
compound_with_next)` items, one per word, each compound member being its own
item. `lemma` may be one string or several accepted keys; pass
`(analysis.lemma, analysis.stem, analysis.root)` so that a participle given
with its stem still matches DCS's root.

Forms are compared after `normalize_form`, which removes every difference of
convention:

- final visarga, `s` and `r` are one (`rAmaH` = `rAmas`, `punaH` = `punar`)
- final anusvāra is `m`
- anusvāra before a stop or nasal is the homorganic nasal
- a final voiced stop is devoiced (`tad` = `tat`)
- an initial avagraha is `a`
- `C` = `cC` after a vowel; `ttr` = `tr`, `ttv` = `tv` (`pattra` = `patra`)
- the whole words `sa`, `eza`, `Bo` equal `sas`, `ezas`, `Bos`: the gold mixes
  the two spellings of the same word. A non-final compound member (`sa-` "with") is
  exempt (`normalize_form(w, member=True)`; `score_line` passes the gold `cpd`
  and the predicted `compound_with_next`). This raised the dev strict F1 of the
  segmenter by 0.0019 (0.9242 to 0.9261) and the lenient F1 by 0.0020.

Lemmas are compared after `normalize_lemma`: the same spelling rules (a final
`s` or `r` is kept), the pronoun stems of DCS and the kosha equated (`mad` =
`asmad`, `tvad` = `yuzmad`, `ka` = `kim`, `ena` = `enad`), and a final `-A`
shortened, so that a feminine stem matches the masculine stem DCS files many
adjectives under (`priyA` = `priya`). Any of `lemma` and `lemma_alt` may match
any of the predicted keys. The pronoun rule means a prediction of the root
`mad` for a form of `asmad` is not told apart by the lemma score.

`aggregate` returns, micro-averaged over words:

| key | |
|-----|-|
| `precision`, `recall`, `f1` | strict word-level scores. Predicted and gold words are aligned by longest common subsequence of normalized forms; an aligned pair is a correct word. |
| `sentence_exact` | share of lines whose predicted forms equal the gold forms exactly |
| `lenient_precision`, `lenient_recall`, `lenient_f1`, `lenient_sentence_exact` | as above, forgiving granularity (next paragraph) |
| `lemma_accuracy` | share of strictly correct words whose lemma also matches; `lemma_scored_words` is the denominator |
| `lines`, `gold_words`, `pred_words` | counts |

By default a word is correct when its form matches, whatever its
`compound_with_next` flag. `score_line(pred, gold, flags=True)`,
`aggregate(scores, flags=True)` and `evaluate(path, segment, flags=True)` also
require the flag to agree with the gold's `cpd` for a word to count in the
strict scores (`precision`, `recall`, `f1`) and in `sentence_exact`; a
prediction without a flag counts as `False`. The lenient scores and the lemma
score are unchanged by it, and the result carries `"flags": True`.
`aggregate(flags=True)` raises `ValueError` for scores made without the flag.
On the dev set the strict F1 of the segmenter falls from 0.926 to 0.923 and
`sentence_exact` from 0.677 to 0.663 under `flags=True`.

How finely a compound is split is partly convention: DCS splits every
compound to its smallest members, an analyzer may know `rAjapuruza` as a
stem, and DCS's `kaScit` is `kas` + `cit` to the kosha. The lenient scores
therefore also count as correct, on both sides,

- one predicted word that equals the sandhi-join of consecutive gold members
  of one compound (all but the last marked `cpd`), and
- several predicted words whose sandhi-join equals one gold word, provided
  the prediction marks them as one compound (`compound_with_next`, when
  given) or the last is `cit`, `cana` or `api`.

Nothing else is forgiven: a word boundary in the wrong place is an error in
both sets of numbers. Report both; the strict numbers measure agreement with
DCS's segmentation, the lenient ones measure whether the words are right.

`sandhi_join` is a permissive list of regular outcomes (it reproduces 1,464
of the 1,467 rules in vidyut's sandhi table) and is used for checking and
scoring only, not for analysis.

## Frequency tables

`sktwords/resources/freq_*.tsv.gz` (1.7 MB together), read by
`sktwords.freq.Freq`. Each file starts with `# total=<N> types=<V>`, the
number of training words and of distinct items behind the table, then a
header line, then rows sorted by falling count.

| file | rows | columns |
|------|-----:|---------|
| `freq_lemma` | 75,509 | lemma, `verb` / `nominal` / `indeclinable`, count |
| `freq_form` | 115,054 | un-sandhied full word, count; the 105,217 words seen once are left out but counted in `N` and `V` |
| `freq_stem` | 27,573 | non-final compound member, count |
| `freq_tag` | 843 | tag, following tag (empty for a unigram), count |
| `freq_reading` | 138,134 | form, kind, lemma, tag, context tag, count (below) |

`freq_reading` (0.83 MB) holds, for every un-sandhied form seen at least 3
times (same training portion and the same form-verification policy as
`freq_form`; 82,468 forms, 3,322,549 words), the counts per reading, that is per
`(lemma, coarse tag)`; rows of kind `r`. Tokens without a coarse tag
(un-annotated words) and non-final compound members are not counted. Lemmas are
stored as `normalize_lemma` writes them (so `asmat`, `yuzmat`, `tat`: a final
voiced stop is devoiced), and a caller matches an `Analysis` by trying its
lemma, stem and root. For the 595 forms that are frequent (200 or more) and
ambiguous (two lemmas or two tags with 5 % of the form each) there are also
rows of kind `p` and `n`: counts of the reading per coarse tag of the previous
and of the next word (`<s>` / `</s>` at the edges; a neighbour without a tag
is not counted). `Freq.reading_logp` combines them as documented in
`sktwords/freq.py`.

Keys are folded as queries are (`canon_form`, `canon_lemma`): kosha
conventions, with `tt` before `r`/`v` simplified. Tags are `V`, `ABS`, `INF`,
`IND`, `CPD`, `<case>.<number>`, and `<s>` / `</s>` for the edges of a line.

## Rebuilding

```
git clone --filter=blob:none --sparse https://github.com/OliverHellwig/sanskrit data/dcs
git -C data/dcs sparse-checkout set dcs/data/conllu
python tools/build_dcs_resources.py --summary summary.json --report coverage.json
```

This takes about ten minutes and 1.4 GB of disk. `--eval-only` writes just the
two evaluation files (ten seconds). The output depends on the corpus revision
and, for `lemma_alt` only, on vidyut's kosha (0.4.0), which is used when it is
present under the data directory. Given the same inputs the output is
byte-identical from run to run.
