# sktwords

sktwords reads a line of classical Sanskrit and tells you what is in it. It
undoes sandhi (padaccheda, compounds included), reduces every word to its
dictionary form with a full grammatical parse, and gives English meanings
morpheme by morpheme: stem, root, suffix, ending. It is meant as a
"Whitaker's Words" for Sanskrit. Whitaker's Words takes a Latin word, prints
its possible parses and the dictionary entry, and saves the reader a trip to
the dictionary. sktwords does the same for a whole line, and has one more job
that Latin does not need: Sanskrit is written with its words run together by
sandhi, so the words must be found before they can be looked up. The tool is
for a learner who is tired of flipping through the dictionary. It is not a
translator and it does not read the line for you; it gives the parts, and you
put them together.

Vedic Sanskrit is outside its scope.

## Sample output

```
$ skt "dharmo rakṣati rakṣitaḥ"
dharmo rakṣati rakṣitaḥ
= dharmaḥ | rakṣati | rakṣitaḥ

dharmaḥ   dharma m.  nom. sg.
            dharma  stem                   law, duty, right conduct; virtue, merit; religion; nature or property of a thing
            s       ending  su (nom. sg.)  (subject)
rakṣati   √rakṣ 1P  3rd sg. present active
            rakṣ  root      √rakṣ (class 1)             to protect, guard, defend; to watch over, preserve
            a     vikarana  śap (class 1 present stem)
            ti    ending    tip (3rd sg. parasmaipada)  he/she/it
rakṣitaḥ  rakṣita  past passive participle of √rakṣ 1, m. nom. sg.
            rakṣ  root    √rakṣ (class 1)                to protect, guard, defend; to watch over, preserve
            ita   krt     kta (past passive participle)  (having been) done
            s     ending  su (nom. sg.)                  (subject)

1 less likely reading not shown (--all shows them)
```

A line with sandhi between words (`tasmāc chāriputra`, `aprāptitvād`) and
compounds (`śāriputra`, `bodhisattvaḥ`):

```
$ skt "tasmāc chāriputra aprāptitvād bodhisattvaḥ"
tasmāc chāriputra aprāptitvād bodhisattvaḥ
= tasmāt | śāriputra | aprāptitvāt | bodhisattvaḥ

tasmāt        indeclinable  therefore, for that reason; from that, thence
or            tad m./n.  abl. sg.
śāriputra     śāriputra m.  voc. sg.
                śāri   member                 a particular bird
                putra  member                 son
                -      ending  su (voc. sg.)  O ...!
                means  Sariputra, a foremost disciple of the Buddha, famed for wisdom [builtin]
aprāptitvāt   aprāptitva n.  abl. sg.
                aprāpti  stem                                   non-attainment; non-acquisition
                tva      taddhita  tva (abstract noun in -tva)  -ness
                āt       ending    ṅasi (abl. sg.)              from
bodhisattvaḥ  bodhisattva m.  nom. sg.
                bodhi   member                 enlightenment, perfect knowledge
                sattva  member                 being, existence
                s       ending  su (nom. sg.)  (subject)
                means  bodhisattva, one on the way to Buddhahood [builtin]
```

How to read it. Line 2 is the padaccheda: words in pausa form, `-` inside a
compound. Each block is one word: the pada as the reader sees it, the
dictionary form with gender (or `√root class+pada` for a verb), and the parse.
The indented rows are its morphemes, with the technical name of each and its
meaning. `means` is the dictionary meaning of the whole word, with its source
in brackets (`dcs`, `builtin`, `mw`), shown where the morphemes do not already
say it, and always in full when a gloss in the table had to be cut. A compound
that the dictionary lists as one word (`bodhisattva`, `avalokiteśvara`) keeps
its own meaning on the `means` line and shows its members as `member` rows; a
member that is itself a verbal derivative has one more line showing where it
comes from:

```
avalokiteśvaraḥ  avalokiteśvara m.  nom. sg.
                   avalokita  member                 look at
                     <- ava-√lok "look at" + -ita (past passive participle)
                   īśvara     member                 lord, master, ruler
                   s          ending  su (nom. sg.)  (subject)
                   means  name of a Bodhisattva [dcs]
```

`or` lines are other readings of the same word. Readings that differ only in
gender or case are folded into one line, and readings that are far less likely
in the corpus are left out unless you ask with `--all`. A last line `other
division:` names a second way of dividing the line when there is one that
scores close to the best and in which every word has a reading
(`ādyā | iva` beside `ādi | eva`); most lines have none.

A word the dictionary does not explain, or explains only as a name, shows the
meanings of its own members (`karmavipāka-  karma "act, deed, work" + vipāka
"ripening"`), and a derivative is shown with the root and suffix it is made of
(`sādhana  <- √sādh + -ana`) rather than cut into look-alike words. A member
that is itself a compound the dictionary lists shows its members too
(`prajñāpāramitā-  prajñā "wisdom" + pāramitā "perfection"; as one word: ...`).
The feminine of an adjective (`durlabhā`, `tanvī`) takes the adjective's meaning
first; where the dictionary has only a plant or a name for the feminine
(`mahāphalā`), the one-line view gives the members' meanings before it. A
derivative of an indeclinable whose last vowel is shortened before the suffix
(`amithyatvāt`, from `mithyā`) is read as one word and says so. Sanskrit inside
a meaning is written in the output script.

## Install

Python 3.10 or later.

```
pip install -e .
skt --setup
```

`skt --setup` downloads vidyut's data files once (about 32 MB, about 80 MB on
disk) into `data/` next to the checkout, or into `~/.local/share/sktwords` when there is no
`data/` directory. Set `SKTWORDS_DATA` or pass `--data DIR` to put them
somewhere else. The glossary, the dictionary drawn from the Digital Corpus of
Sanskrit and the frequency tables are part of the package; nothing else is
fetched.

Optionally, `skt --fetch-mw` builds a Monier-Williams database from the Cologne
Digital Sanskrit Dictionaries on your machine; its entries then appear as extra
meanings, marked `[mw]`. That data is licensed CC BY-NC-SA 3.0 (non-commercial,
share-alike), so it is not bundled and not downloaded unless you ask. Treat
output that contains `[mw]` text under that licence.

The very first analysis after `skt --setup` also builds its caches in
`data/cache` (an index of compound stems and the lookup tables of the dictionary
and the frequencies); that happens once, takes about 20 seconds, and skt says so
on standard error. After that a run starts in under a second, a line takes tens
of milliseconds, and the program uses about 300 MB of memory, most of it
vidyut's word list.

## Usage

```
skt "dharmo rakṣati rakṣitaḥ"
skt धर्मक्षेत्रे कुरुक्षेत्रे समवेता युयुत्सवः
echo "rāmaḥ vanaṃ gacchati" | skt --brief
skt --json "yadā yadā hi dharmasya" | python -m json.tool
```

Text comes from the arguments, else from standard input when it is piped (one
line, one analysis), else from a prompt (Ctrl-D, `exit` or `quit` ends it). A
line may hold several sentences separated by `|`, `.`, `;` or the danda; each
is analysed on its own. In ITRANS and Velthuis, where `.` is part of a letter, a
`.` ends a sentence only before a space or at the end of the line. Output piped
into a program that stops reading (`| head`) ends quietly.

| option | effect |
|---|---|
| `--scheme S` | input script: `auto` (default), `iast`, `deva`, `slp1`, `hk`, `iso`, `itrans`, `velthuis`, `wx` |
| `--script S` | script for the Sanskrit in the output: `iast` (default), `deva`, `slp1`, `hk` |
| `-k N` | consider N sandhi divisions (default 3); the best is analysed, the next is named on the `other division` line when it is close to the best and every word in it has a reading |
| `--brief` | one line per word: word, dictionary form, parse, first meaning |
| `--all` | show every reading of every word, also the unlikely ones (default: at most three per word, none scoring more than 8 below the best) |
| `--sanskrit-labels` | name the forms in Sanskrit terms (laṭ prathama-puruṣa ekavacana ...) |
| `--json` | print the analysis as JSON (schema `sktwords.result/1`, documented in `sktwords/render.py`); every Sanskrit string is given as SLP1 and in the chosen script (Sanskrit inside a gloss text in the chosen script), and every reading is kept |
| `--width N` | wrap meanings at N columns (default: no wrapping) |
| `--no-color` | never use ANSI colours (they are used only on a terminal, and not when `NO_COLOR` is set) |
| `--data DIR` | data directory |
| `--setup` | download the vidyut data and exit |
| `--fetch-mw` | build the optional Monier-Williams database and exit |
| `--version` | print the version |

Exit status: 0 done; 1 nothing to analyse or a runtime failure; 2 a usage
error, or the vidyut data is missing (the message says to run `skt --setup`).

**Input.** Any of the schemes above, detected from the text unless `--scheme`
is given. Detection is a guess: a line typed in SLP1 or Harvard-Kyoto that
looks like IAST (SLP1 `kzetre`) may be misread, so give `--scheme slp1` or
`--scheme hk` for those. IAST may write the anusvara as `ṃ` or `ṁ`; the
visarga must be `ḥ` (a plain `h` is the letter h, so `rāmah` is not read as
`rāmaḥ`). Characters the input scheme has no value for are reported on standard
error (`skt: warning: could not read ...`) and the rest of the line is still
analysed; so are the letters f, q, w, x, z in IAST, which are a sign that a word
is not Sanskrit. Sandhi is expected as printed (`dharmo`, `tasmāc`, `yadā
yadā`), and so are common printers' spellings: anusvara before a vowel
(`kathaṃ etat`) and the periphrastic perfect in two words (`cintayām āsa`).
Dandas, digits and the avagraha are understood. Typographic marks in pasted text
are tolerated: a curly apostrophe is read as an avagraha (`rāmo’pi`), and
quotation marks, dashes and invisible marks are dropped.

The same machinery is a Python library: `sktwords.engine.Engine().analyze(text)`
returns one `Result` per sentence, `Engine().word("rāmaḥ")` the readings of a
single word, best first, and `sktwords.render` turns either into text or JSON.
The data types are in `sktwords/types.py`.

## Android app

`android/` holds an app that runs the same engine on a phone, offline and
without any permission: type, paste or share a line and it shows the division
and a block for every word. `android/README.md` says how to build and install
it, what an APK contains, and what was and was not tested.

## How it works

**Transliteration.** All code works in SLP1, one ASCII letter per Sanskrit
sound. Input in any supported script is converted on the way in (`translit.py`,
on top of vidyut's `lipi`) and everything shown is converted on the way out,
so the rest of the program never sees IAST or Devanagari.

**Sandhi splitter.** `segment.py` lays the line out as a lattice and searches it
for the best division. A table of junction rules (vidyut's, plus rules written
from the grammar) says how the end of one word and the start of the next are
printed; run backwards, a rule proposes where a word may end and what the
sound was before sandhi. A candidate word must be one the morphology accepts,
and a non-final member of a compound one it accepts as a member. A Viterbi
search keeps the best few paths. The score is built from corpus statistics:
how often the form, the lemma and the reading occur, how likely one
part-of-speech tag is after another, plus penalties for things a grammarian
would call unlikely (a rare compound member, a preverb read as a word of its
own, a final that a compound cannot end in). Compounds are split into members
in the same search. An initial `a-` elided after `-e` or `-o` is read where the
avagraha is printed; with a space and no avagraha it needs strong evidence (the
corpus has it once in about 1,300 such places), so `gate bodhi` is not
`gate abodhi`. Neighbouring words that agree in gender, case and number help
choose between readings of one word (`tattvaṃ nihitam`: neuter), and a feminine
singular in `-ā` beside another (`prekṣaṇā nimnanābhiḥ`) is preferred to the
plural `-āḥ`. A printed chunk that would otherwise come out as a pile of
one- and two-letter pieces is shown as one unknown word. A word crosses a
printed space only in three cases: a
periphrastic perfect printed in two words (`tarkayām āsa`, read as
`tarkayāmāsa`), a compound printed with a space inside it (at a heavy price),
and a chunk that cannot be read at all, which is tried joined to a neighbour.
The counts come from the training portion of the Digital Corpus of Sanskrit.

**Morphology.** `morph.py` analyses a word using vidyut's kosha, which lists
the inflected forms of nouns and verbs, and vidyut's Vyakarana, a model of the
Aṣṭādhyāyī that derives forms and so recognises kṛdantas, taddhitas, causatives
and the rest. A word gets every reading that produces it: finite verb, noun or
adjective case, participle, absolutive, infinitive, indeclinable, or a
compound member. Words the kosha lacks but the corpus has (`bodhisattva`,
`kvāpi`) are added from a supplement built from the corpus. When gender is
ambiguous, the dictionary's recorded genders for the stem decide the order.

**Dictionary.** `lexicon.py` gives meanings from three sources, in this order:
a glossary shipped with the program (`resources/builtin_glosses.tsv`, written
for this project, 2 to 4 short senses for each of about 3,400
lemmas, the commonest in the corpus; they account for 82.7 per cent of its tokens), the
Digital Corpus of Sanskrit dictionary (CC BY 4.0), and Monier-Williams if you
fetched it. A verb's meaning is looked up under its prefixed form first
(`sam-ava-√i`, `samave`) and then under the bare root, where the dictionary
gives both.

**Morphemes.** `morphemes.py` asks the Vyakarana for the derivation of the
word and reads the morphemes off its steps: preverbs, augment, reduplication,
root, class sign, secondary suffix (causative, desiderative), kṛt or taddhita
suffix, ending. Each is given its technical name and, where there is one, an
English meaning. A compound that the dictionary lists whole is cut into its
members by asking the splitter for the compound-internal division; a word that
is a root + kṛt derivative, with or without preverbs (`adhikāra`, `nirvāṇa`,
`sādhana`, `samādhi`), is not cut, because it is a derivative and not a
compound; its derivation is shown under the stem. A causative ṇic that the
grammar drops (`kāryate`) still has its row, marked "elided", and `-vat`
after a noun is read first as the indeclinable "like ..." (vati), then as the
adjective "possessing ..." (matup).

## Accuracy

Measured on this checkout, with the tools in `tools/`.

| test | what is counted | result |
|---|---|---|
| DCS dev, strict word F1 | predicted words that match a gold word, compounds split exactly as DCS splits them | 0.9338 |
| DCS dev, lenient word F1 | as above, and a different granularity of the same word (`avalokiteśvara` or `avalokita īśvara`) is forgiven | 0.9836 |
| DCS dev, lemma | of the words found correctly, those whose first reading has the right lemma | 0.9770 |
| DCS dev, lines exact | lines whose predicted words are exactly the gold's (strict) | 0.7050 (0.6908 when the compound flag must agree too) |
| DCS dev, lenient exact | lines exact under the lenient rule | 0.9103 |
| DCS dev, speed | average over 2,875 lines on a shared machine | 31.3 ms a line; 19.8 ms for the 1,781 lines of up to 50 letters |
| Bhagavadgītā 1.1-20 | 42 lines, 233 words | 233 of 233 words right, 42 of 42 lines exactly right, first-reading lemma 259 of 259 |
| Heart Sutra, Sanskrit | 20 lines, 134 words | 134 of 134 words right, 20 of 20 lines exactly right, first-reading lemma 183 of 184 |
| Heart Sutra, Chinese cross-check | 131 terms of Xuanzang's translation (T251), each to be found as a lemma in the Sanskrit | 120 found by lemma of a token, 129 found when the members of a compound are also counted; ordered runs in order 10 of 11 and 10 of 11 |

The dev set is 2,875 lines (23,962 words) of epic, kāvya, śāstra and narrative
prose from the Digital Corpus of Sanskrit, kept apart from the data the tables
are counted from. By genre, strict F1 is 0.9464 (epic), 0.9357 (kāvya), 0.9215
(narrative) and 0.9327 (śāstra).

What these numbers show: how often the splitter finds the corpus's own word
divisions on lines it was not counted from, and whether the first reading names
the right lemma. They do not show:

- *Generalisation.* The dev lines were used to choose the weights of the
  splitter, so the dev figures are the optimistic ones. A held-out test set
  exists (below) and has not been used for tuning.
- *Anything about the meanings.* No number here says whether a gloss is the
  right sense in context. The glosses are dictionary senses, listed in order,
  and the first one is not chosen by the line. In a sample of 400 glossary
  lines re-read against the DCS entries, 4 had a defect of wording and none a
  wrong sense; DCS entries used as a fallback were not re-read.
- *The parse of a reading beyond its lemma.* Case, number and tense of the
  first reading are not scored in the table above.
- *Texts unlike these.* The two acceptance texts are short, the Bhagavadgītā
  is part of the Mahābhārata, most of which is in the data the corpus tables
  are counted from (so its score may not be an independent one), and the
  Heart Sutra gold was written by hand for this project. Both were also used
  to find and fix faults: on the first run, before anyone had looked at them,
  the Bhagavadgītā passage had 231 of 233 words and 40 of 42 lines right, and
  the Heart Sutra 131 of 134 words and 17 of 20 lines, with 120 of the 131
  Chinese terms found. They show that nothing is badly broken on two familiar
  texts, not that the tool is 100 per cent accurate on Sanskrit.
- *Agreement with a grammarian.* Where DCS and a grammarian divide a word
  differently, the strict score follows DCS.

### Held-out test

On the 2,829 held-out DCS test lines (25,093 words): strict word F1 0.9191
(P 0.9279, R 0.9105), lenient word F1 0.9776, lemma 0.9733, lines exact 0.6384
(0.6232 when the compound flag must agree too), lenient exact 0.8752, 30.5 ms a
line. By genre, strict F1 is 0.9368 (epic), 0.9160 (kāvya), 0.9192 (narrative),
0.9168 (śāstra) and 0.8759 (127 lines of other texts).

These figures were measured once, after all tuning, on lines never used in
development. They are the ones to expect on a new text of these kinds; the dev
figures above are higher because the weights were chosen on the dev lines. One
later correction (an agreement bonus that could cut a word in two) was made
without looking at the test lines, and the test was not run again.

## Limitations

- Classical Sanskrit only. Vedic texts and Vedic forms (subjunctives, Vedic
  infinitives, accent) are not supported and the corpus tables leave them out.
- About 64 per cent of held-out corpus lines (70 per cent of the dev lines)
  come out with exactly the corpus's words, 88 per cent when a different
  cut of the same compound is forgiven. Where the splitter is wrong it is usually in a long compound, at a
  boundary where several divisions are possible, or in a rare word. Both
  readings of the printed text are available through `-k` and the `other
  division` line, which names the next best when it is close.
- A stretch that no word of the kosha or the corpus covers is shown as `no
  analysis`, and so is a chunk that could only be read as a pile of one- and
  two-letter pieces (`computer`). A foreign word that happens to divide into
  two or three ordinary-looking pieces (`hello` as `het | laḥ`) is still read
  so: the splitter cannot tell it from an unusual division. Letters IAST does
  not have are reported, which catches many such words.
- Homographs are ranked by how often the corpus has each reading, with the
  neighbouring words' tags, and not by syntax or meaning. `tasmāt` is read as
  the adverb in preference to the ablative of `tad` because the corpus does so;
  `yasmāt` and `tasmāt` side by side are not resolved by this; a participle and
  the noun it has become (`jīvitam`) tie. Where this is wrong the right reading is
  usually the next `or` line, or under `--all`.
- Glosses are dictionary senses without context. The first sense may not be the
  one the text means, some entries are long, proper-name descriptions are cut at about 80 columns in the
  table (the full text is on the `means` line), and a verb gets its meaning
  from the root or the prefixed verb, not from the sense it has in the line.
  Where a word is only in the optional Monier-Williams data, its meaning is
  absent unless you fetched that.
- Morpheme cuts follow vidyut's derivation, not always the cut a teacher would
  draw. An ending that fuses with the stem vowel is shown as the grammar
  derives it (`sarva` + `jas` as `sarva` +
  `ī`; `deva` + `ina` for `devena`); where the grammar strengthens the stem's
  last vowel the stem is shown as the dictionary has it and the strengthened
  vowel with the ending (`hetu` + `os`). The endings are glossed with a short English preposition or role
  (`by, with`, `(subject)`), which is a hint and not a translation.
- Some compounds the dictionary lists whole are not offered as members (a word
  that is also a prefixed derivative such as `nirvāṇa`; a compound whose first
  member has two letters, such as `bhūpati`), and a few members are wrong when
  the splitter finds a plausible but unintended division.
- DCS cuts `-tva`, `-tā` and `-maya` derivatives off their base (`bāla`
  `ghāti` `tvāt`); sktwords keeps most of them whole, and the strict score
  counts that as an error while the lenient score does not.
- Gaps seen in the acceptance texts: `śūnyatāyā na` in the Heart Sutra is
  divided `śūnyatā yā na`, and `bodhi` in the mantra is read first as the
  neuter of `bodhin` "awakening", with `bodhi` "enlightenment" as an `or` line.
- No metre and no syntax. Agreement is used only lightly: a word's readings are
  ranked by whether they agree with a likely reading of the word next to it, and
  a feminine singular in `-ā` beside another is preferred to a plural; a
  subject and its verb, or words further apart (`tṛṣṇā na jīrṇā`), are not
  matched, and the metre of a verse is not used to choose between divisions.
- The first call of a session takes about two seconds (about 20 seconds once,
  right after `skt --setup`), and the splitter averages 27 ms a line, with
  worst cases of about half a second for long lines.

## Data sources and licences

sktwords is Apache-2.0 (`LICENSE`, `NOTICE`). `THIRD_PARTY.md` lists everything
it uses and under what terms; in short:

- vidyut 0.4.0 (Ambuda), MIT: morphology, sandhi rules, kosha, derivations.
  Installed by pip; its data files are downloaded by `skt --setup`.
- The Digital Corpus of Sanskrit (Oliver Hellwig), CC BY 4.0: the dictionary,
  the frequency tables and the evaluation lines in `eval/` are derived from it.
  Cite it as Hellwig, Oliver: *The Digital Corpus of Sanskrit (DCS)*,
  2010-2024, <https://github.com/OliverHellwig/sanskrit>. Many of its English
  meanings coincide in wording with Monier-Williams' dictionary; `THIRD_PARTY.md`
  gives the measured figure.
- Monier-Williams, Cologne Digital Sanskrit Dictionaries, CC BY-NC-SA 3.0:
  optional, built on your machine by `skt --fetch-mw`, never redistributed here.
- `resources/builtin_glosses.tsv` and `tests/fixtures/` are this project's own
  work.

## Development

```
pip install -e ".[dev]"
python -m pytest -q
```

The tests that need the vidyut data are skipped when it is not installed.

Tools, all run from the repository root:

- `python tools/eval_segmenter.py --file eval/dcs_dev.jsonl` scores the
  splitter on the dev lines (strict, lenient, lemma, flags, speed, by genre).
  `eval/README.md` explains the files and the scoring; the test file
  `eval/dcs_test.jsonl` is for a final measurement, not for tuning.
- `python tools/eval_gold.py [--file NAME] [--verbose] [--json OUT] [--dev]`
  scores the full engine on the two acceptance texts in `tests/fixtures/`
  (Bhagavadgītā 1.1-20 and the Heart Sutra with Xuanzang's Chinese): division
  of every word, lemma, the Chinese cross-check at token level and with member
  morphemes, and gloss coverage.
- `python tools/build_dcs_resources.py` and `python tools/build_dcs_dictionary.py`
  rebuild the frequency tables, the evaluation files and the dictionary from a
  checkout of the DCS (under `data/dcs-probe/repo`); `python tools/build_stems.py`
  rebuilds the stem cache that `morph.py` reads from `data/cache/stems`, and
  `python tools/measure_memory.py` prints the memory used after each step of
  loading.
- The weights of the splitter are named constants at the top of
  `sktwords/segment.py`; the module docstrings of `segment.py`, `morph.py`,
  `lexicon.py`, `freq.py` and `render.py` describe each part.
