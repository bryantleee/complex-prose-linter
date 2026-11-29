"""Validated parser-independent Universal Dependencies records."""

from dataclasses import dataclass


class AnalysisError(ValueError):
    """An input, configuration, asset, or parse failure safe to show to an editor."""


@dataclass(frozen=True)
class Token:
    start: int
    end: int


@dataclass(frozen=True)
class Word:
    id: int
    text: str
    upos: str
    head: int
    deprel: str
    token: int
    feats: tuple[str, ...] = ()


@dataclass(frozen=True)
class Sentence:
    tokens: tuple[Token, ...]
    words: tuple[Word, ...]

    @property
    def span(self) -> tuple[int, int]:
        return self.tokens[0].start, self.tokens[-1].end

    def validate(self, text: str) -> None:
        if not self.tokens or not self.words:
            raise AnalysisError("invalid parse tree: empty sentence")
        last_end = 0
        for token in self.tokens:
            if (
                type(token.start) is not int
                or type(token.end) is not int
                or not (0 <= token.start < token.end <= len(text))
                or token.start < last_end
            ):
                raise AnalysisError("invalid parse tree: overlapping or invalid token offsets")
            if last_end and text[last_end : token.start].strip():
                raise AnalysisError("invalid parse tree: unparsed text between tokens")
            last_end = token.end
        if any(type(w.id) is not int for w in self.words) or [w.id for w in self.words] != list(
            range(1, len(self.words) + 1)
        ):
            raise AnalysisError("invalid parse tree: word IDs must be consecutive from one")
        roots = [w for w in self.words if w.head == 0]
        if len(roots) != 1 or roots[0].deprel != "root":
            raise AnalysisError("invalid parse tree: expected exactly one root")
        previous_token = -1
        used_tokens = set()
        for word in self.words:
            if (
                type(word.head) is not int
                or not (0 <= word.head <= len(self.words))
                or word.head == word.id
            ):
                raise AnalysisError("invalid parse tree: invalid head")
            if (word.deprel == "root") != (word.head == 0):
                raise AnalysisError("invalid parse tree: inconsistent root relation")
            if (
                any(
                    not isinstance(value, str) or not value
                    for value in (word.text, word.upos, word.deprel)
                )
                or not isinstance(word.feats, tuple)
                or not all(isinstance(feature, str) for feature in word.feats)
            ):
                raise AnalysisError("invalid parse tree: missing word annotation")
            if (
                type(word.token) is not int
                or not 0 <= word.token < len(self.tokens)
                or word.token < previous_token
            ):
                raise AnalysisError("invalid parse tree: invalid surface-token mapping")
            previous_token = word.token
            used_tokens.add(word.token)
        for word in self.words:
            visited = set()
            current = word.id
            while current:
                if current in visited:
                    raise AnalysisError("invalid parse tree: dependency cycle")
                visited.add(current)
                current = self.words[current - 1].head
        if used_tokens != set(range(len(self.tokens))):
            raise AnalysisError("invalid parse tree: surface token without words")


def validate_document(text: str, sentences: tuple[Sentence, ...]) -> None:
    end = 0
    for sentence in sentences:
        sentence.validate(text)
        start, stop = sentence.span
        if start < end or text[end:start].strip():
            raise AnalysisError("invalid parse tree: overlapping sentences or unparsed input")
        end = stop
    if text[end:].strip():
        raise AnalysisError("invalid parse tree: unparsed input")
