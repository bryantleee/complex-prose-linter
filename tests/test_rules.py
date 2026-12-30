import re
from dataclasses import replace

import pytest

from prose_complexity import AnalysisError, Config, analyze
from prose_complexity.analysis import serialize
from prose_complexity.fixtures import FixtureParser
from prose_complexity.records import Sentence, Token, Word, validate_document
from prose_complexity.rules import measure


def tree(text, heads, relations, tags, finite=()):
    """Explicit, hand-verified trees. Tokenization is only for fixture convenience."""
    matches = list(re.finditer(r"\w+(?:['’]\w+)?|[^\w\s]", text))
    assert len(matches) == len(heads) == len(relations) == len(tags)
    sentence = Sentence(
        tuple(Token(m.start(), m.end()) for m in matches),
        tuple(
            Word(i, m.group(), tag, head, relation, i - 1, ("VerbForm=Fin",) if i in finite else ())
            for i, (m, tag, head, relation) in enumerate(
                zip(matches, tags, heads, relations, strict=True), 1
            )
        ),
    )
    sentence.validate(text)
    return sentence


def rollout():
    text = "The rollout that the team that owns billing approved failed."
    sentence = tree(
        text,
        [2, 10, 9, 5, 9, 7, 5, 7, 2, 0, 10],
        [
            "det",
            "nsubj",
            "obj",
            "det",
            "nsubj",
            "nsubj",
            "acl:relcl",
            "obj",
            "acl:relcl",
            "root",
            "punct",
        ],
        ["DET", "NOUN", "PRON", "DET", "NOUN", "PRON", "VERB", "NOUN", "VERB", "VERB", "PUNCT"],
        [7, 9, 10],
    )
    return text, sentence


class Fixed:
    runtime_profile = "hand-verified-ud-v1"

    def __init__(self, *sentences):
        self.sentences = sentences

    def parse(self, text):
        return self.sentences


def test_handoff_exact_evidence_and_counts():
    text, sentence = rollout()
    result = analyze(text, parser=Fixed(sentence))["sentences"][0]
    assert result["span"] == [0, 60]
    assert result["word_count"] == 10
    assert result["metrics"] == {
        "nested_clauses": 2,
        "subject_predicate_gap": 7,
        "noun_stack": 0,
        "complex_fragment": 0,
        "modifier_distance": 0,
        "modifier_chain": 0,
        "pronoun_density": 2,
        "unmarked_clause": 0,
        "long_sentence": 0,
    }
    assert [(w["rule"], w["span"], w["value"]) for w in result["warnings"]] == [
        ("subject_predicate_gap", [4, 59], 7),
        ("nested_clauses", [12, 52], 2),
    ]
    assert text[12:52] == "that the team that owns billing approved"
    assert (
        analyze(text, {"nested_clauses": 3, "subject_predicate_gap": 8}, parser=Fixed(sentence))[
            "sentences"
        ][0]["warnings"]
        == []
    )


def test_nested_near_miss_and_sibling_clauses():
    s = tree(
        "We know she left and he stayed.",
        [2, 0, 4, 2, 7, 7, 2, 2],
        ["nsubj", "root", "nsubj", "ccomp", "cc", "nsubj", "ccomp", "punct"],
        ["PRON", "VERB", "PRON", "VERB", "CCONJ", "PRON", "VERB", "PUNCT"],
        [2, 4, 7],
    )
    assert measure(s)["nested_clauses"].value == 1
    assert measure(s)["nested_clauses"].span == (8, 16)


def test_nonfinite_bridge_and_finite_auxiliary():
    s = tree(
        "We know she wants to say he has left.",
        [2, 0, 4, 2, 6, 4, 9, 9, 6, 2],
        ["nsubj", "root", "nsubj", "ccomp", "mark", "xcomp", "nsubj", "aux", "ccomp", "punct"],
        ["PRON", "VERB", "PRON", "VERB", "PART", "VERB", "PRON", "AUX", "VERB", "PUNCT"],
        [2, 4, 8],
    )
    assert measure(s)["nested_clauses"].value == 2
    assert measure(s)["nested_clauses"].span == (8, 36)


def test_deeper_nesting_and_root_does_not_count():
    s = tree(
        "I think she knows he said they left.",
        [2, 0, 4, 2, 6, 4, 8, 6, 2],
        ["nsubj", "root", "nsubj", "ccomp", "nsubj", "ccomp", "nsubj", "ccomp", "punct"],
        ["PRON", "VERB", "PRON", "VERB", "PRON", "VERB", "PRON", "VERB", "PUNCT"],
        [2, 4, 6, 8],
    )
    assert measure(s)["nested_clauses"].value == 3


def test_copular_predicate_and_punctuation_exclusion():
    s = tree(
        "The plan, in spite of all the delays, is sound.",
        [2, 12, 2, 5, 2, 9, 9, 9, 5, 2, 12, 0, 12],
        [
            "det",
            "nsubj",
            "punct",
            "case",
            "nmod",
            "case",
            "det",
            "det",
            "nmod",
            "punct",
            "cop",
            "root",
            "punct",
        ],
        [
            "DET",
            "NOUN",
            "PUNCT",
            "ADP",
            "NOUN",
            "ADP",
            "DET",
            "DET",
            "NOUN",
            "PUNCT",
            "AUX",
            "ADJ",
            "PUNCT",
        ],
        [11],
    )
    assert measure(s)["subject_predicate_gap"].value == 7


@pytest.mark.parametrize(
    "text,heads,relations,tags",
    [
        ("Go now.", [0, 1, 1], ["root", "advmod", "punct"], ["VERB", "ADV", "PUNCT"]),
        (
            "Here comes rain.",
            [2, 0, 2, 2],
            ["advmod", "root", "nsubj", "punct"],
            ["ADV", "VERB", "NOUN", "PUNCT"],
        ),
        (
            "Cats dogs run.",
            [3, 3, 0, 3],
            ["nsubj", "nsubj", "root", "punct"],
            ["NOUN", "NOUN", "VERB", "PUNCT"],
        ),
    ],
)
def test_gap_null(text, heads, relations, tags):
    assert measure(tree(text, heads, relations, tags))["subject_predicate_gap"] is None


@pytest.mark.parametrize("heads", [[2, 3, 4, 0, 4], [3, 3, 4, 0, 4]])
def test_compound_chain_and_cluster(heads):
    text = "Deployment approval policy changed."
    s = tree(
        text,
        heads,
        ["compound", "compound", "nsubj", "root", "punct"],
        ["NOUN", "NOUN", "NOUN", "VERB", "PUNCT"],
        [4],
    )
    assert measure(s)["noun_stack"].value == 3
    assert measure(s)["noun_stack"].span == (0, 26)
    assert analyze(text, parser=Fixed(s))["sentences"][0]["warnings"][0]["rule"] == "noun_stack"


def test_compound_near_miss_raw_metric():
    s = tree(
        "Approval policy changed.",
        [2, 3, 0, 3],
        ["compound", "nsubj", "root", "punct"],
        ["NOUN", "NOUN", "VERB", "PUNCT"],
        [3],
    )
    result = analyze("Approval policy changed.", parser=Fixed(s))["sentences"][0]
    assert result["metrics"]["noun_stack"] == 2
    assert result["warnings"] == []


@pytest.mark.parametrize(
    "tags,relations",
    [
        (
            ["PROPN", "PROPN", "PROPN", "VERB", "PUNCT"],
            ["compound", "compound", "nsubj", "root", "punct"],
        ),
        (["NOUN", "NOUN", "NOUN", "VERB", "PUNCT"], ["conj", "conj", "nsubj", "root", "punct"]),
        (
            ["NOUN", "NOUN", "NOUN", "VERB", "PUNCT"],
            ["compound:prt", "compound:prt", "nsubj", "root", "punct"],
        ),
    ],
)
def test_names_lists_and_compound_subtypes_excluded(tags, relations):
    assert (
        measure(tree("New York City changed.", [3, 3, 4, 0, 4], relations, tags))["noun_stack"]
        is None
    )


def test_nonconsecutive_component_excluded():
    s = tree(
        "Deployment and approval policy changed.",
        [4, 3, 4, 5, 0, 5],
        ["compound", "cc", "compound", "nsubj", "root", "punct"],
        ["NOUN", "CCONJ", "NOUN", "NOUN", "VERB", "PUNCT"],
        [5],
    )
    assert measure(s)["noun_stack"] is None


def test_contraction_unicode_crlf_and_multiple_sentences():
    text = "Éva can't go.\r\nWe left."
    first = Sentence(
        (Token(0, 3), Token(4, 9), Token(10, 12), Token(12, 13)),
        (
            Word(1, "Éva", "PROPN", 4, "nsubj", 0),
            Word(2, "ca", "AUX", 4, "aux", 1, ("VerbForm=Fin",)),
            Word(3, "n't", "PART", 4, "advmod", 1),
            Word(4, "go", "VERB", 0, "root", 2),
            Word(5, ".", "PUNCT", 4, "punct", 3),
        ),
    )
    second = Sentence(
        (Token(15, 17), Token(18, 22), Token(22, 23)),
        (
            Word(1, "We", "PRON", 2, "nsubj", 0),
            Word(2, "left", "VERB", 0, "root", 1, ("VerbForm=Fin",)),
            Word(3, ".", "PUNCT", 2, "punct", 2),
        ),
    )
    result = analyze(text, {"subject_predicate_gap": 2}, parser=Fixed(first, second))
    assert [s["span"] for s in result["sentences"]] == [[0, 13], [15, 23]]
    assert result["sentences"][0]["word_count"] == 4
    assert result["sentences"][0]["warnings"][0]["span"] == [0, 12]
    assert "Éva" in serialize(result)


def test_empty_and_whitespace():
    assert analyze(" \r\n\t", parser=Fixed())["sentences"] == []


@pytest.mark.parametrize(
    "config",
    [
        {"noun_stack": 1},
        {"nested_clauses": True},
        {"subject_predicate_gap": -1},
        {"complex_fragment": False},
        {"complex_fragment": 0},
        {"modifier_distance": 0},
        {"modifier_chain": 1},
        {"pronoun_density": 1},
        {"unmarked_clause": 2},
        {"long_sentence": 0},
        {"bad": 1},
        [],
        {"nested_clauses": 2.0},
    ],
)
def test_invalid_configuration(config):
    with pytest.raises(AnalysisError, match="configuration"):
        analyze("", config, parser=Fixed())


def test_invalid_trees():
    text, s = rollout()
    bad_words = list(s.words)
    bad_words[0] = replace(bad_words[0], head=5)
    bad_words[4] = replace(bad_words[4], head=1)
    with pytest.raises(AnalysisError, match="cycle"):
        replace(s, words=tuple(bad_words)).validate(text)
    with pytest.raises(AnalysisError, match="IDs"):
        replace(s, words=(replace(s.words[0], id=5), *s.words[1:])).validate(text)
    with pytest.raises(AnalysisError, match="offsets"):
        replace(s, tokens=(Token(-1, 3), *s.tokens[1:])).validate(text)
    with pytest.raises(AnalysisError, match="unparsed"):
        validate_document("lost " + text, (s,))


def test_fixture_adapter():
    fixture = {
        "text": "Go!",
        "sentences": [
            {
                "tokens": [[0, 2], [2, 3]],
                "words": [
                    {
                        "id": 1,
                        "text": "Go",
                        "head": 0,
                        "deprel": "root",
                        "upos": "VERB",
                        "token": 0,
                    },
                    {
                        "id": 2,
                        "text": "!",
                        "head": 1,
                        "deprel": "punct",
                        "upos": "PUNCT",
                        "token": 1,
                    },
                ],
            }
        ],
    }
    assert (
        analyze("Go!", Config(), parser=FixtureParser(fixture))["sentences"][0]["word_count"] == 1
    )
    with pytest.raises(AnalysisError, match="malformed"):
        FixtureParser({})


def test_distant_invalid_head_is_an_explicit_parse_error():
    text, sentence = rollout()
    words = list(sentence.words)
    words[1] = replace(words[1], head=999)
    with pytest.raises(AnalysisError, match="invalid head"):
        replace(sentence, words=tuple(words)).validate(text)


def test_missing_token_text_is_rejected():
    sentence = Sentence(
        (Token(0, 2), Token(6, 7)),
        (Word(1, "Go", "VERB", 0, "root", 0), Word(2, ".", "PUNCT", 1, "punct", 1)),
    )
    with pytest.raises(AnalysisError, match="unparsed"):
        sentence.validate("Go xxx.")


def test_largest_compound_wins_before_earliest_span():
    text = "Risk policy met data access review policy."
    s = tree(
        text,
        [2, 3, 0, 7, 7, 7, 3, 3],
        ["compound", "nsubj", "root", "compound", "compound", "compound", "obj", "punct"],
        ["NOUN", "NOUN", "VERB", "NOUN", "NOUN", "NOUN", "NOUN", "PUNCT"],
        [3],
    )
    assert measure(s)["noun_stack"].value == 4
    assert measure(s)["noun_stack"].span == (16, 41)


def test_finite_cop_and_passive_aux_are_counted_in_subordinate_clauses():
    text = "I know she is sure he was chosen."
    s = tree(
        text,
        [2, 0, 5, 5, 2, 8, 8, 5, 2],
        ["nsubj", "root", "nsubj", "cop", "ccomp", "nsubj:pass", "aux:pass", "ccomp", "punct"],
        ["PRON", "VERB", "PRON", "AUX", "ADJ", "PRON", "AUX", "VERB", "PUNCT"],
        [2, 4, 7],
    )
    assert measure(s)["nested_clauses"].value == 2


def test_interrupted_fragment_and_modifier_gap_have_distinct_spans():
    text = "A price, in whole units of currency, that no other product has."
    s = tree(
        text,
        [2, 0, 6, 6, 6, 2, 8, 6, 14, 14, 13, 13, 14, 2, 2],
        "det root punct case amod nmod case nmod punct obj det amod nsubj acl:relcl punct".split(),
        "DET NOUN PUNCT ADP ADJ NOUN ADP NOUN PUNCT PRON DET ADJ NOUN VERB PUNCT".split(),
        [14],
    )
    row = analyze(text, parser=Fixed(s))["sentences"][0]
    assert row["metrics"]["modifier_chain"] == 3
    assert [(w["rule"], w["value"], text[slice(*w["span"])]) for w in row["warnings"]] == [
        ("complex_fragment", 12, text[:-1]),
        ("modifier_distance", 5, text[2:-1]),
    ]
    override = {"complex_fragment": 13, "modifier_distance": 6, "modifier_chain": 3}
    row = analyze(text, override, parser=Fixed(s))["sentences"][0]
    assert [w["rule"] for w in row["warnings"]] == ["modifier_chain"]
    assert row["metrics"]["complex_fragment"] == 12


def test_clause_gap_ends_at_first_word_even_with_a_late_predicate():
    text = "The guide, which the whole review team approved, arrived."
    s = tree(
        text,
        [2, 11, 9, 9, 8, 8, 8, 9, 2, 9, 0, 11],
        "det nsubj punct obj det amod compound nsubj acl:relcl punct root punct".split(),
        "DET NOUN PUNCT PRON DET ADJ NOUN NOUN VERB PUNCT VERB PUNCT".split(),
        [9, 11],
    )
    assert measure(s)["modifier_distance"] is None
    assert measure(s)["complex_fragment"] is None


def test_copular_definition_is_not_a_fragment():
    text = "This is a form, in the kit, that nobody else can use."
    s = tree(
        text,
        [4, 4, 4, 0, 8, 8, 8, 4, 14, 14, 14, 11, 14, 4, 4],
        "nsubj cop det root punct case det nmod punct obj nsubj advmod aux acl:relcl punct".split(),
        "PRON AUX DET NOUN PUNCT ADP DET NOUN PUNCT PRON PRON ADV AUX VERB PUNCT".split(),
        [2, 13],
    )
    assert measure(s)["complex_fragment"] is None
    assert measure(s)["modifier_distance"].value == 3


def test_simple_label_and_unmarked_independent_clause_do_not_count():
    text = "Size, in meters."
    s = tree(
        text,
        [0, 4, 4, 1, 1],
        "root punct case nmod punct".split(),
        "NOUN PUNCT ADP NOUN PUNCT".split(),
    )
    assert measure(s)["complex_fragment"] is None
    text = "Size, in meters, that is adjustable."
    s = tree(
        text,
        [0, 4, 4, 1, 8, 8, 8, 1, 1],
        "root punct case nmod punct nsubj cop parataxis punct".split(),
        "NOUN PUNCT ADP NOUN PUNCT PRON AUX ADJ PUNCT".split(),
        [7],
    )
    assert measure(s)["complex_fragment"] is None
    assert measure(s)["modifier_distance"] is None


def test_modifier_chain_counts_connected_postmodifiers_only():
    text = "Maps of towns on rivers near roads with bridges cover miles of coast."
    s = tree(
        text,
        [10, 3, 1, 5, 3, 7, 5, 9, 7, 0, 10, 13, 11, 10],
        "nsubj case nmod case nmod case nmod case nmod root obj case nmod punct".split(),
        "NOUN ADP NOUN ADP NOUN ADP NOUN ADP NOUN VERB NOUN ADP NOUN PUNCT".split(),
        [10],
    )
    evidence = measure(s)["modifier_chain"]
    assert evidence.value == 4
    assert text[slice(*evidence.span)] == "Maps of towns on rivers near roads with bridges"


def test_lists_and_possessives_do_not_form_a_chain():
    s = tree(
        "Their cats and dogs with collars.",
        [2, 0, 4, 2, 6, 4, 2],
        "nmod:poss root cc conj case nmod punct".split(),
        "PRON NOUN CCONJ NOUN ADP NOUN PUNCT".split(),
    )
    assert measure(s)["modifier_chain"] is None


@pytest.mark.parametrize("padding, count", [(14, 2), (15, 0)])
def test_pronoun_window_ignores_punctuation_and_excludes_expletives(padding, count):
    text = "It, " + "then " * padding + "it it."
    # The last pronoun is an expletive. Only the first two can form a repetition.
    s = tree(
        text,
        [0, 1] + [1] * (padding + 3),
        ["root", "punct"] + ["advmod"] * padding + ["obj", "expl", "punct"],
        ["PRON", "PUNCT"] + ["ADV"] * padding + ["PRON", "PRON", "PUNCT"],
    )
    result = analyze(text, {"pronoun_density": 2}, parser=Fixed(s))["sentences"][0]
    assert result["metrics"]["pronoun_density"] == count
    if count:
        assert result["warnings"][0]["span"] == [0, len(text) - 4]
    else:
        assert not result["warnings"]


def test_pronoun_density_requires_repetition():
    text = "It helps them."
    s = tree(
        text,
        [2, 0, 2, 2],
        ["nsubj", "root", "obj", "punct"],
        ["PRON", "VERB", "PRON", "PUNCT"],
        [2],
    )
    assert measure(s)["pronoun_density"] is None


def test_unmarked_clause_with_article_and_separate_predicate():
    text = "Use the older one the client reads."
    s = tree(
        text,
        [0, 4, 4, 1, 6, 7, 1, 1],
        "root det amod obj det nsubj parataxis punct".split(),
        "VERB DET ADJ NOUN DET NOUN VERB PUNCT".split(),
        [7],
    )
    row = analyze(text, parser=Fixed(s))["sentences"][0]
    assert row["metrics"]["unmarked_clause"] == 4
    (warning,) = row["warnings"]
    assert text[slice(*warning["span"])] == "one the client reads"
    stricter = analyze(text, {"unmarked_clause": 5}, parser=Fixed(s))["sentences"][0]
    assert stricter["warnings"] == []
    assert stricter["metrics"] == row["metrics"]
    # When attached as an ordinary short relative, this is below the complexity guard.
    attached = replace(s.words[6], deprel="acl:relcl", head=4)
    assert (
        measure(replace(s, words=(*s.words[:6], attached, s.words[7])))["unmarked_clause"] is None
    )


def test_unmarked_relative_needs_a_generic_head_and_immediate_subject():
    text = "Keep the one the printer reads when it starts."
    s = tree(
        text,
        [0, 3, 1, 5, 6, 3, 9, 9, 6, 1],
        "root det obj det nsubj acl:relcl mark nsubj advcl punct".split(),
        "VERB DET NOUN DET NOUN VERB SCONJ PRON VERB PUNCT".split(),
        [1, 6, 9],
    )
    result = measure(s)["unmarked_clause"]
    assert text[slice(*result.span)] == "one the printer reads"
    explicit = replace(s.words[2], text="file")
    assert (
        measure(replace(s, words=(*s.words[:2], explicit, *s.words[3:])))["unmarked_clause"] is None
    )
    marked = tree(
        "Keep the one that the printer reads when it starts.",
        [0, 3, 1, 7, 6, 7, 3, 10, 10, 7, 1],
        "root det obj obj det nsubj acl:relcl mark nsubj advcl punct".split(),
        "VERB DET NOUN PRON DET NOUN VERB SCONJ PRON VERB PUNCT".split(),
        [1, 7, 10],
    )
    assert measure(marked)["unmarked_clause"] is None


def test_long_sentence_requires_separators_and_distinct_predicates():
    text = "We know: A, B, C, and D are ready when we arrive."
    s = tree(
        text,
        [2, 0, 13, 13, 6, 4, 8, 4, 11, 11, 4, 13, 2, 16, 16, 13, 2],
        (
            "nsubj root punct nsubj punct conj punct conj punct cc conj cop "
            "parataxis mark nsubj advcl punct"
        ).split(),
        (
            "PRON VERB PUNCT NOUN PUNCT NOUN PUNCT NOUN PUNCT CCONJ NOUN AUX "
            "ADJ SCONJ PRON VERB PUNCT"
        ).split(),
        [2, 12, 16],
    )
    row = analyze(text, {"long_sentence": 12}, parser=Fixed(s))["sentences"][0]
    assert row["metrics"]["long_sentence"] == row["word_count"] == 12
    warning = next(w for w in row["warnings"] if w["rule"] == "long_sentence")
    assert text[slice(*warning["span"])] == text[:-1]
    assert not any(
        w["rule"] == "long_sentence"
        for w in analyze(text, parser=Fixed(s))["sentences"][0]["warnings"]
    )
    # The finite copula and its predicate count only once.
    fewer = replace(s.words[15], feats=())
    assert measure(replace(s, words=(*s.words[:15], fewer, s.words[16])))["long_sentence"] is None
    comma = replace(s.words[2], text=",")
    assert measure(replace(s, words=(*s.words[:2], comma, *s.words[3:])))["long_sentence"] is None


def test_backtick_fragments_do_not_turn_one_identifier_into_a_noun_stack():
    text = "object `$fn`"
    s = Sentence(
        (Token(0, 6), Token(7, 9), Token(9, 12)),
        (
            Word(1, "object", "NOUN", 3, "compound", 0),
            Word(2, "`$", "NOUN", 3, "compound", 1),
            Word(3, "fn`", "NOUN", 0, "root", 2),
        ),
    )
    assert analyze(text, parser=Fixed(s))["sentences"][0]["metrics"]["noun_stack"] == 0
