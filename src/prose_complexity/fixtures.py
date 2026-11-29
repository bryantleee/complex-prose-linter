"""Equivalent local records for hand-verified dependency fixtures."""

from .records import AnalysisError, Sentence, Token, Word, validate_document


class FixtureParser:
    runtime_profile = "hand-verified-ud-v1"

    def __init__(self, fixture: dict):
        try:
            self.text = fixture["text"]
            self.sentences = tuple(
                Sentence(
                    tuple(Token(*span) for span in sentence["tokens"]),
                    tuple(
                        Word(**{**word, "feats": tuple(word.get("feats", []))})
                        for word in sentence["words"]
                    ),
                )
                for sentence in fixture["sentences"]
            )
            validate_document(self.text, self.sentences)
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise AnalysisError("invalid parse tree: malformed fixture records") from exc

    def parse(self, text: str) -> tuple[Sentence, ...]:
        if text != self.text:
            raise AnalysisError("fixture text does not match input")
        return self.sentences
