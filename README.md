# Complex Prose Linter

A local English prose linter that highlights grammatical structures
that can make a sentence harder to follow, with exact evidence spans and raw
measurements. Warnings are suggestions for an editor, not a writing-quality score.

The linter measures clause nesting, subject–predicate gaps, compound nouns,
complex fragments, distant modifiers, modifier chains, pronoun density,
and clauses with unclear boundaries. It reports word count separately
and checks long sentences for several clauses and punctuation breaks.
These measurements can suggest where to
reread a sentence. They cannot establish what a pronoun refers to or whether
a sentence is correct.

## Install

The supported profile uses **Python 3.12.14 on Linux x86_64**, Stanza 1.11.0,
PyTorch 2.9.1 CPU, and English EWT models without character language models.
The reference system is Debian 13. Other operating systems and Python versions
need separate qualification; the adapter rejects unsupported runtimes.

Install [uv](https://docs.astral.sh/uv/), then:

```sh
git clone https://github.com/bryantleee/complex-prose-linter.git
cd complex-prose-linter
uv sync --frozen
.venv/bin/python -m prose_complexity.provision
```

Setup downloads dependencies and about 242 MiB of parser assets into `.models/`.
Every model and the resource manifest are checked against committed SHA-256
hashes. Existing verified assets are reused. Analysis never downloads anything.

## Use

```sh
.venv/bin/complex-prose-linter essay.txt
printf '%s' 'The security policy review process failed.' | .venv/bin/complex-prose-linter
.venv/bin/complex-prose-linter --config examples/technical-candidate.json essay.txt
```

Input is UTF-8 plain text. Omit the filename or use `-` for stdin. The command
prints one compact JSON object and a newline. Warnings leave the exit status at
zero. Invalid text, configuration, assets, runtime, or parse trees produce an
error on stderr, no JSON, and exit status 2.

The model directory defaults to `.models` in the current directory. To use the
command elsewhere, set `PROSE_MODEL_DIR` to an absolute model directory or pass
`--model-dir`. Provisioning also accepts `--model-dir`.

```python
from prose_complexity import analyze

result = analyze("The security policy review process failed.", {"noun_stack": 4})
sentence = result["sentences"][0]
print(sentence["metrics"]["noun_stack"])
# 4
print(sentence["warnings"][0]["span"])
# [4, 34]
```

For many documents, construct a `prose_complexity.stanza_adapter.StanzaParser`
once and pass it as `analyze(text, config, parser=parser)`. The parser configures
process-wide numerical thread counts and random seeds; use a dedicated process
if other code needs different Torch settings.

## Rules and output

| Rule | Default threshold | Measurement |
| --- | ---: | --- |
| `nested_clauses` | 2 | Finite subordinate heads along one dependency path, including paths through nouns and nonfinite clauses |
| `subject_predicate_gap` | 7 | Words strictly between a unique direct nominal subject and its following root predicate |
| `noun_stack` | 3 | Consecutive nouns connected by exact noun-to-noun `compound` edges |
| `complex_fragment` | 12 | Words in a possible noun phrase fragment interrupted before a marked clause |
| `modifier_distance` | 4 | Words between a noun and the start of an attached clause such as “which …” |
| `modifier_chain` | 4 | Connected modifiers that follow the nouns in one phrase |
| `pronoun_density` | 5 | Selected pronouns in up to 16 words, with at least one repeated form |
| `unmarked_clause` | 4 | Words from a pronoun or general noun through a following predicate when a new subject starts without a clear break |
| `long_sentence` | 35 | Words in a sentence with at least three finite predicates and four separators, including a colon or semicolon |

Consider this entry in a list of instructions.

> A price, in whole units of currency, that no other product has.

The fragment warning suggests starting with the action.

> Choose a unique price. Use whole units of currency.

Each sentence contains its original text and span, word count, raw metrics, and
warnings. A warning has `rule`, `span`, `value`, and an editing suggestion.
Every offset is a zero-based, half-open Unicode code-point offset over the
unchanged input. Line endings are preserved; text is not normalized. These are
not byte offsets or JavaScript UTF-16 indices. Expanded contractions map back
through their parent surface tokens. [Full rule contract](docs/rules.md).

The top-level object includes `schema_version`, the effective `thresholds`, and
`runtime_profile`. The profile contains a digest of the asset and runtime
manifest. JSON contains no paths, timestamps, or timings.

## Check

```sh
.venv/bin/ruff check src tests tools
.venv/bin/ruff format --check src tests tools
.venv/bin/pytest -q
```

Provision assets first to run the complete suite. Without them, parser tests are
skipped. CI provisions assets before running all checks. The suite separates
hand-verified trees from observed Stanza parses and checks byte-identical JSON in
three fresh processes with network connections disabled.
[Reproducibility details](docs/reproducibility.md).

## Evidence and limits

The initial three-rule pilot reviewed 180 sentences from nine technical documents, with
whole documents assigned to development or held-out splits. Labels are
provisional editorial judgments; 19 uncertain cases are excluded from precision
and recall. Only nine sentences were marked for revision.

At a matched development warning rate, the tuned rules did **not** outperform a
word-count baseline. Noun stacks often flag ordinary technical terminology. The
parser also misreads `The rollout that the team that owns billing approved failed.`:
the hand-verified tree triggers two warnings, while this pinned parser triggers none.

The optional technical candidate sets the first three thresholds to 3, 7, and 4.
Both presets use the same defaults for the other six rules. In a
[backtest against the previous seven rules](docs/evaluation.md#clause-boundaries-and-long-sentences),
the two latest rules surfaced 22 additional sentences in C comments and 335
in Markdown. Clear lists and short references can trigger false positives.
The linter can also miss confusing wording in a simple sentence.

Pilot tools extract Markdown paragraphs and list items, Java comments, and
simple C-style comments for review. They record source block lines separately
from extracted-text offsets. To [scan C comments](docs/evaluation.md#repeat-the-comparison),
pass the source paths to `tools/comment_scan.py` with `--include`. The main
CLI always treats its input as plain text.

## License

MIT, copyright Bryant Lee. Stanza, PyTorch, and downloaded language assets retain
their own licenses. Model files and third-party source code are not included here.
