# Rule contract

`analyze(text, config)` returns a dictionary. `config` is a `Config` instance or
a flat mapping of threshold names to integers. Missing thresholds use defaults;
unknown keys, booleans, floats, and values below each rule's minimum are rejected.
JSON configuration also rejects duplicate keys.

The parser adapter returns immutable `Sentence`, `Token`, and `Word` records.
Validation requires consecutive one-based word IDs, valid heads, one root, no
cycles, ordered surface-token mappings, and valid nonoverlapping offsets. Only
whitespace may fall between tokens or sentences. Unaccounted input is an error.

## Finite clauses

A predicate is finite if it has `VerbForm=Fin`, or a direct dependent with that
feature and an exact `aux`, `aux:pass`, or `cop` relation. Subordinate relations
are `acl`, `advcl`, `ccomp`, `csubj`, and `xcomp`, including subtypes. This is an
operational definition for this linter.

Follow every edge from the root. Count finite subordinate heads along each path,
preserving counts through nonfinite heads and noun attachments. Siblings do not
add together. Evidence covers the outermost counted subordinate head's subtree,
from its first to last nonpunctuation word, through parent surface tokens.
A raw zero means no eligible clause.

## Subject–predicate gap

The root must have exactly one direct `nsubj` or `nsubj:pass` dependent whose ID
precedes the root. Count non-`PUNCT`, non-`SYM` words strictly between those IDs.
The root can be a noun or adjective in a copular clause. Evidence includes both
endpoints. The raw measurement is null when eligibility fails, and can be zero.

## Noun stack

Make an undirected graph of `NOUN` words joined by exact `compound` edges. Each
maximal component qualifies only if all its word IDs are consecutive and it has
at least two nouns. Proper nouns, coordinated lists, and `compound` subtypes do
not qualify. A nonconsecutive component is not split into smaller runs. The raw
metric reports the largest qualifying component, even below threshold; zero
means none exists.

## Complex fragments and modifier distance

Both rules look for a finite clause attached to a common or proper noun. The
first counted word of the clause must follow the noun and be `that`, `which`,
`who`, `whom`, `whose`, or `where` (case insensitive). The clause relation
can be `acl` including subtypes, or `advcl:relcl`.

**Modifier distance** counts words strictly between the noun and this first
word. The evidence runs from the noun through the clause's last nonpunctuation
word. Measuring to the opening word avoids counting a long subject inside
a clause as an interruption. This rule uses the parser's choice of noun.
A wrong attachment can give a misleading distance. The minimum threshold is 1.

**Complex fragment** measures the length of a possible fragment in counted
words. The sentence root must be a common or proper noun without finite marking.
Starting at the root, follow noun dependents through `nmod`, `appos`, `conj`,
or `list`, including subtypes. At least one of those nouns or the root must
have a marked clause. A comma, colon, opening parenthesis, en dash, or em dash
must intervene between the root and the start of that clause.

A subject or copula on any visited noun rules out a fragment. So does a
verb or finite predicate attached by `parataxis`, `appos`, `conj`, or `list`.
There is one exception. Stanza sometimes attaches a trailing “that …” clause
as `parataxis`. When its opening word is one of the markers above and is a
direct `mark` dependent of that predicate, it qualifies for the fragment rule
alone. Evidence covers the first through last counted words of the sentence.
The minimum threshold is 1.

## Modifier chains

Group rightward `nmod` and `acl` edges from common or proper nouns. Count
exact `nmod` edges and all `acl` subtypes, including nonfinite clauses.
Modifiers of the same noun belong together. Continue through a modified noun
to count its own modifiers, stopping at clause boundaries. For example,
“maps of towns on rivers near roads with bridges” has four links. Possessives
(`nmod:poss`), appositions and conjunctions contribute no links.

The measurement is the largest group of at least two links. Evidence spans
the starting noun through the final modifier head in source order. The minimum
threshold is 2.

## Pronoun density

In each window of at most 16 counted words, count `PRON` tokens with one of
these case-insensitive forms. Exclude expletives (exact `expl`).

- `it`, `its`, `they`, `them`, `their`
- `this`, `that`, `these`, `those`, `one`, `ones`, `what`, `which`

At least one form must recur in the window. The measurement is the largest
count, and the evidence runs from the first matching pronoun to the last.
The minimum threshold is 2. A threshold above 16 suppresses this warning.
The rule cannot tell whether the pronouns refer to different things.

All four measurements return zero when there is no qualifying structure.

## Selection and offsets

For each rule and sentence, choose the largest measurement, then the earliest
evidence start, then earliest evidence end. Emit at most one warning per rule.
Sort warnings by evidence start, evidence end, then rule ID. Return every
sentence, including those with no warnings, and all raw metrics before thresholds.

Word counts exclude `PUNCT` and `SYM`. Sentence spans cover the first through last
surface token, including end punctuation. Evidence is a contiguous cover, so
internal punctuation can remain visible even when not counted. Offsets refer to
unchanged Unicode code points, preserving CRLF and contractions.

Canonical JSON uses sorted keys, compact separators, literal Unicode, no
nonfinite numbers, and exactly one trailing newline.

The fixture adapter accepts equivalent local JSON records. In the hand-annotated
`tests/fixtures/hand-rollout.json`, evidence spans are `[4,59)` for the seven-word
gap and `[12,52)` for two nested finite clauses. Sentence span is `[0,60)` and
word count is ten. This fixture is independent of the observed parser output.

References: [UD relations](https://universaldependencies.org/en/dep/),
[verb forms](https://universaldependencies.org/en/feat/VerbForm.html),
[Stanza objects](https://stanfordnlp.github.io/stanza/data_objects.html).
