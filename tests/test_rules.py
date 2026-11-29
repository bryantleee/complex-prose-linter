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
    assert result["metrics"] == {"nested_clauses": 2, "subject_predicate_gap": 7, "noun_stack": 0}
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
