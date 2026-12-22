# Third-party software and data

sktwords itself is licensed under the Apache License 2.0 (see `LICENSE` and
`NOTICE`). The following third-party material is used. The last column says
whether this project redistributes it.

| Component | Licence | What sktwords uses | Redistributed here |
|---|---|---|---|
| vidyut 0.4.0 (Ambuda) | MIT | Python dependency: kosha, prakriya, sandhi, lipi | No (installed by pip) |
| vidyut data files (`data-0.4.0.zip`) | see below | kosha, sandhi rules, dhatupatha, read at run time | No (downloaded into `data/vidyut` at setup) |
| Digital Corpus of Sanskrit (Oliver Hellwig) | CC BY 4.0 | dictionary, frequency tables, evaluation sets | Yes, in derived form |
| Monier-Williams Sanskrit-English Dictionary (Cologne Digital Sanskrit Dictionaries) | CC BY-NC-SA 3.0 | optional extra definitions | No |
| `tests/fixtures` | project's own work | gold word divisions of two public-domain texts | Yes |

The last column is about this repository and the Python package. The Android app (`android/`) is
different: see the next section.

## What the Android app contains

An APK built from `android/` redistributes more than this repository does:

- vidyut 0.4.0, compiled for Android (MIT), with the Rust libraries it is made of;
- four of vidyut's data files, unchanged: `kosha/padas.fst`, `kosha/registry.msgpack`,
  `prakriya/dhatupatha.tsv` and `sandhi/rules.csv`; and an index of word stems and a small
  supplementary kosha that sktwords computes with vidyut;
- the DCS dictionary and frequency tables in the derived form described below (CC BY 4.0);
- Python, Chaquopy, AndroidX and Kotlin, whose licences are in the app under About, Licences.

It contains nothing of the Monier-Williams files. **The licence of `kosha/padas.fst` is not stated
by its source** (see below). For an app you build for yourself that hardly matters; before you give
an APK to others or publish it, ask the vidyut project under which terms that file may be passed on.

## vidyut 0.4.0

- Python package `vidyut`, version 0.4.0, from ambuda.org (the Ambuda project).
- It is a dependency, installed with pip. Nothing of it is copied into this repository. The Android
  app contains it.
- Licence, as found: the installed package metadata (`importlib.metadata`, `pip show vidyut`)
  has empty `License`, `License-Expression` and `Author` fields and no licence classifier.
  The package does ship a licence file, `vidyut-0.4.0.dist-info/licenses/LICENSE.md`, which is the
  MIT licence with the line "Copyright (c) 2022 ambuda.org".
- The data files that vidyut needs at run time are not part of the pip package. sktwords downloads
  `data-0.4.0.zip` from the vidyut GitHub release `py-0.4.0` into `data/vidyut` when you run the
  setup step (`sktwords.setup_data.ensure_vidyut_data`). `data/` is git-ignored and is not
  part of this repository; the Android app does contain four of the files (see above). The README inside the unpacked `prakriya` directory says most of
  its files came from ashtadhyayi.com and are shared with vidyut under an MIT licence; the README
  inside `chandas` names the sources of the metre list. The unpacked archive has no licence file of
  its own, and the licence of `kosha/padas.fst` is not stated in the files that were checked.

## Digital Corpus of Sanskrit (DCS)

- Author: Oliver Hellwig. Repository: <https://github.com/OliverHellwig/sanskrit>.
- Licence: Creative Commons Attribution 4.0 International (CC BY 4.0),
  <https://creativecommons.org/licenses/by/4.0/>.
- Used: the CoNLL-U release (`dcs/data/conllu`), that is the lexicon `lookup/dictionary.csv`
  and the annotated texts.
- Redistributed here, in derived form, under the same licence:
  - `sktwords/resources/dcs_dictionary.tsv.gz` (word list with English meanings, built by
    `tools/build_dcs_dictionary.py`)
  - `sktwords/resources/freq_*.tsv.gz` (frequency tables)
  - `eval/dcs_dev.jsonl`, `eval/dcs_test.jsonl` (evaluation lines)
  - the last three are built by `tools/build_dcs_resources.py`.
- What was changed: the IAST of the source was transliterated to SLP1 and respelled in the
  conventions of vidyut's kosha; Vedic texts were left out and only classical texts kept;
  occurrences were counted; the data were reformatted into tab-separated and JSON-lines files.
  In the dictionary, damaged characters (a font-encoding fault in the source) were repaired,
  meanings in German or French were separated from English ones, and prefixed verbs were split
  into preverbs and root. In places the text was corrected against the printed edition (see
  `eval/README.md`). No claim is made that the DCS or its author endorses this project.
- A fact to know about the meanings: many English meanings in the DCS lexicon coincide in
  wording with Monier-Williams' dictionary of 1899. Measured against the Cologne digitization,
  44,770 of the 180,270 entries share a run of six or more words with it. They are
  redistributed here as they stand in the DCS, under the licence the DCS states. This project
  took them from the DCS and not from the Cologne files.
- Citation, as the DCS asks:

  Hellwig, Oliver: The Digital Corpus of Sanskrit (DCS), 2010-2024.

  ```bibtex
  @Manual{dcs,
    title  = {{The Digital Corpus of Sanskrit (DCS)}},
    author = {Hellwig, Oliver},
    year   = {2010--2024},
    url    = {https://github.com/OliverHellwig/sanskrit}
  }
  ```

## Monier-Williams Sanskrit-English Dictionary

- M. Monier-Williams, *A Sanskrit-English Dictionary* (1899), digitized by the Cologne Digital
  Sanskrit Dictionaries project, Universität zu Köln. Licence: Creative Commons
  Attribution-NonCommercial-ShareAlike 3.0 (CC BY-NC-SA 3.0).
- Optional. It is not needed to run sktwords. When the user asks for it
  (`sktwords.setup_data.fetch_mw`), the text `mw.txt` is downloaded from the
  `sanskrit-lexicon/csl-orig` repository into `data/mw/` and converted there to `data/mw/mw.sqlite`
  on the user's own machine. When that database is present, `sktwords.lexicon.Lexicon` also reads
  it.
- The Cologne files are never redistributed by this project: nothing is copied from them, or
  from any other Cologne dictionary, into a tracked file, and they exist only under `data/`.
  (The meanings of the DCS lexicon, which is bundled, overlap with this dictionary in wording;
  see the note in the DCS section above.)

## Bundled glosses

- `sktwords/resources/builtin_glosses.tsv`: short English glosses for particles, pronouns, numerals
  and common verbal roots, written for this project in its own words. Same licence as the code
  (Apache-2.0).

## tests/fixtures

- The two gold files in `tests/fixtures` are this project's own word division (padaccheda) of
  public-domain texts: the Bhagavadgita (vulgate text) and the shorter Heart Sutra
  (Prajnaparamitahrdaya), whose Sanskrit follows the readings of Edward Conze and was checked
  against the GRETIL e-text, with Xuanzang's Chinese translation (Taisho T251) as a further
  reference. They are part of the test suite and are licensed with the code (Apache-2.0).
