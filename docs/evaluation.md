# Evaluation

## Original three-rule pilot

The pilot has 180 sampled sentences from nine technical documents in one
repository. Twenty per document were chosen by SHA-256 ordering of
`pilot-v1:<sentence-id>`. Complete documents were assigned to development
(100 sentences) or held-out evaluation (80) before tuning.

The question was: “Would I revise this sentence for clarity in its surrounding
paragraph?” Labels are `keep`, `revise`, or `uncertain`, with troublesome spans
and reasons. They are provisional single-pass editorial judgments, not
independent or blinded validation, and await owner review. No saved reply corpus
or broader genre comparison was available.

Nineteen cases are uncertain, often navigation labels or parser splits inside
filenames. They are excluded from precision and recall, but included in operational
warning rates. Development has five revision labels; held-out has four. A few
examples therefore move the percentages substantially.

## Selection and results

Development search considers nested depths 2/3/4, subject gaps 7/10/12/16, and
noun stacks 3/4/5/6. It maximizes F0.5, prioritizing precision, then favors fewer
flagged sentences and lexicographic thresholds. It selects **3, 7, 4**, saved in
`examples/technical-candidate.json`. Those three defaults remain **2, 7, 3**.

The word-count baseline chooses a cutoff to match the candidate's flagged
sentence count on development, preferring the higher cutoff on ties. It selects
**28 words**. Both flag 2/100 development sentences. Held-out rates are reported
as observed, without adjusting either method.

| Split and method | TP | FP | FN | TN | Precision | Recall | Flagged sentences / 100 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development, reference | 3 | 11 | 2 | 75 | 21.4% | 60% | 15 |
| Development, candidate | 1 | 0 | 4 | 86 | 100% | 20% | 2 |
| Development, word count | 2 | 0 | 3 | 86 | 100% | 40% | 2 |
| Held-out, reference | 4 | 7 | 0 | 59 | 36.4% | 100% | 13.75 |
| Held-out, candidate | 2 | 1 | 2 | 65 | 66.7% | 50% | 3.75 |
| Held-out, word count | 2 | 0 | 2 | 66 | 100% | 50% | 2.5 |

The reference emits 15 warnings per 100 held-out sentences because one sentence
can trigger multiple rules. Candidate and baseline rates are 3.75 and 2.5.
Machine-readable counts are in `evaluation/aggregate.json`.

The baseline matches or exceeds the candidate here. Sentence-level true positives
do not prove the evidence identifies the editor's actual reason. Some dense
comments get no warning. Keep the tool advisory.

## Review findings

- Technical noun compounds often name familiar things and need no expansion.
- Useful lists can trigger subject-gap warnings without obscuring the predicate.
- Filename tokenization and code identifiers can damage sentence boundaries.
- Vague pronouns, missing complements, and awkward wording can be hard to read
  even with short sentences and no eligible structural warning.
- The nested-relative example exposes a parser miss independently of the rules.

Prioritize exact source mappings and inline-code handling, then compare parsers
on the same hand-verified and real examples. Investigate object relatives with
omitted relativizers and long dependencies against recurring misses.

## Markdown backtest

A separate comparison used all 62 Markdown files in one game's documentation.
The extractor produced 4,965 paragraphs and list items. It omitted headings,
tables and fenced code. The pinned parser split the text into 14,164 sentences.
The original linter and the extended rules processed the same trees. The
original three measurements and their default warnings matched on every
sentence, including the evidence spans.

| Settings | Original flagged sentences | Extended flagged sentences | Additional |
| --- | ---: | ---: | ---: |
| Default | 1,860 | 2,013 | 153 |
| Technical candidate | 835 | 1,063 | 228 |

The technical candidate has fewer initial warnings, so more of the new rules'
hits are additional. Each row counts a sentence only once.

Ten documents informed rule development. A single editorial pass reviewed
all 83 additional default hits in the other 52 documents. Of these, 49 were
worth revising, 26 were acceptable, and 8 were uncertain because the parser
split file names or identifiers. The reviewer could see the warnings.
These provisional labels cover only newly flagged sentences. They cannot
establish recall or overall accuracy.

| Rule | All warnings | On additional sentences | Review in the 52 documents (revise / keep / uncertain) |
| --- | ---: | ---: | ---: |
| `complex_fragment` | 43 | 25 | 2 / 6 / 3 |
| `modifier_distance` | 58 | 29 | 9 / 3 / 4 |
| `modifier_chain` | 43 | 36 | 6 / 9 / 1 |
| `pronoun_density` | 135 | 70 | 34 / 8 / 1 |

Rule counts overlap. A sentence can trigger multiple warnings and receives
one editorial judgment. Pronoun density often exposed a change of referent.
It also flagged clear repetition about the same object. The fragment rule
caught instructions hidden in lists of fields, but often flagged reasonable
checklists or a main verb that the parser tagged as a noun.

### Repeat the comparison

Run from a provisioned checkout with a local Git repository as input.
The scan reads the current files, including working tree edits. Each document
has a content hash in the scan. The Git revision alone does not capture edits.

```sh
.venv/bin/python tools/pilot_scan.py /path/to/repo evaluation/local/scan.json --include 'docs/**/*.md'
.venv/bin/python tools/backtest.py evaluation/local/scan.json evaluation/local/default.json
.venv/bin/python tools/backtest.py evaluation/local/scan.json evaluation/local/technical.json \
  --config examples/technical-candidate.json
```

The comparison applies the supplied thresholds to the scan's raw metrics.
It counts the original three rules first, then includes the four additions.
Use `newly_flagged_ids` to find the corresponding sentences in the scan.
To test another preset, rerun only the comparison. Changes to parsing, rule
definitions or source text require a fresh scan.

The labeled evaluation below accepts original three-rule scans and current
seven-rule scans. It tunes the original three thresholds and holds the four
new ones at their defaults whenever those measurements are available.

## Run another evaluation

Raw excerpts are from private repositories and are not distributed here. Their
owner receives the snapshots, labels, and detailed reports separately.

```sh
.venv/bin/python tools/pilot_scan.py /path/to/repo evaluation/scan.json
.venv/bin/python tools/select_sample.py --scan evaluation/scan.json \
  --output evaluation/labels.json --development-document README.md
```

Choose complete development documents and leave others held out. Review every
selected sentence with its `context`. Set the label, reason, and
`troublesome_spans` (sentence-relative code-point offsets). Describe review and
adjudication in the corpus status. Have another editor review disputed and
uncertain cases before making release claims.

```sh
.venv/bin/python tools/evaluate.py --scan evaluation/scan.json \
  --labels evaluation/labels.json --output evaluation/metrics.json \
  --candidate-config evaluation/candidate.json
```

The evaluator rejects duplicates, mismatched revisions, invalid labels, and
document overlap between splits. It reports counts, precision, recall, warning
rates, false positives, and misses. It never sends text anywhere.

For comments, `tools/comment_scan.py REPO OUTPUT --include '**/*.java' --sample 200`
creates a deterministic exploratory sample. It skips Java strings and text
blocks and renders common Javadoc tags. It does not implement Java Unicode-escape
preprocessing. Both extractors report containing source block lines; lint spans
refer to extracted text, never the original Markdown or Java source.
