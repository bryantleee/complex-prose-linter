# Reproducibility

The supported runtime is Python 3.12.14 on Linux x86_64, tested on Debian 13.
`uv.lock` pins the complete dependency graph and distribution hashes.
`src/prose_complexity/profile.json` records every runtime dependency version and
SHA-256 hashes of `resources.json` and all six model files loaded by the pipeline.
Development tools are locked but do not affect the runtime profile.

The English package is EWT: `ewt` tokenization and multiword-token expansion,
`ewt_nocharlm` POS/lemma/dependency models, and `conll17` pretraining. Resources
version is 1.11.0. An upstream replacement with different bytes fails verification
instead of silently changing the profile.

Stanza's `download_method=None` disables runtime downloads. Each parser instance
verifies its assets before loading; unknown model files are rejected. Analysis
uses CPU inference, one numerical thread, one Torch interop thread, deterministic
Torch algorithms, fixed seeds, and disabled MKLDNN. Initialize before other
parallel Torch work.

Run setup online, then use the installed executable directly offline. Avoid an
unqualified `uv run` in an offline release check: a package manager may try to
resolve or install dependencies first.

```sh
uv sync --frozen
.venv/bin/python -m prose_complexity.provision
.venv/bin/pytest -q
```

The fresh-process test blocks socket connections before importing the parser,
changes `PYTHONHASHSEED`, and starts with a conflicting thread environment value.
Three processes must produce the exact bytes in `tests/fixtures/parser-output.json`
with empty stderr. Another test compares complete trees with `parser-trees.json`.

These checks establish repeatability for the tested profile and inputs, not
parser correctness or cross-platform numerical identity. Runtime, model, and
architecture upgrades require a new profile, reviewed parser fixtures,
fresh-process checks, and another corpus evaluation.

`tools/capture_parser_fixtures.py` explicitly records observed parses during
profile maintenance. Do not accept changed golden output just to make a test
pass. The hand-verified fixture must never be replaced by parser output.
