"""Pure structural measurements; no model, I/O, or editorial scoring."""

from dataclasses import dataclass

from .records import Sentence, Word

RULE_IDS = ("nested_clauses", "subject_predicate_gap", "noun_stack")
SUBORDINATE = frozenset({"acl", "advcl", "ccomp", "csubj", "xcomp"})


@dataclass(frozen=True)
class Evidence:
    value: int
    span: tuple[int, int]


def counted(word: Word) -> bool:
    return word.upos not in {"PUNCT", "SYM"}


def cover(sentence: Sentence, words: list[Word]) -> tuple[int, int]:
    tokens = [sentence.tokens[w.token] for w in words]
    return min(t.start for t in tokens), max(t.end for t in tokens)


def best(candidates: list[Evidence]) -> Evidence | None:
    return min(candidates, key=lambda e: (-e.value, *e.span)) if candidates else None


def measure(sentence: Sentence) -> dict[str, Evidence | None]:
    words = sentence.words
    children: dict[int, list[Word]] = {i: [] for i in range(len(words) + 1)}
    for word in words:
        children[word.head].append(word)
    root = children[0][0]

    def finite(word: Word) -> bool:
        return "VerbForm=Fin" in word.feats or any(
            c.deprel in {"aux", "aux:pass", "cop"} and "VerbForm=Fin" in c.feats
            for c in children[word.id]
        )

    def subtree_span(word: Word) -> tuple[int, int]:
        subtree = []
        pending = [word]
        while pending:
            node = pending.pop()
            if node.upos != "PUNCT":
                subtree.append(node)
            pending.extend(children[node.id])
        return cover(sentence, subtree or [word])

    nested = []
    stack = [(root, 0, None)]
    while stack:
        word, depth, outer = stack.pop()
        if word.deprel.split(":")[0] in SUBORDINATE and finite(word):
            depth += 1
            outer = outer or word
            nested.append(Evidence(depth, subtree_span(outer)))
        stack.extend((child, depth, outer) for child in children[word.id])

    gap = None
    subjects = [c for c in children[root.id] if c.deprel in {"nsubj", "nsubj:pass"}]
    if len(subjects) == 1 and subjects[0].id < root.id:
        subject = subjects[0]
        value = sum(counted(w) for w in words[subject.id : root.id - 1])
        gap = Evidence(value, cover(sentence, [subject, root]))

    neighbors: dict[int, set[int]] = {w.id: set() for w in words if w.upos == "NOUN"}
    for word in words:
        if word.id in neighbors and word.head in neighbors and word.deprel == "compound":
            neighbors[word.id].add(word.head)
            neighbors[word.head].add(word.id)
    seen = set()
    compounds = []
    for start in neighbors:
        if start in seen:
            continue
        component = set()
        pending = [start]
        while pending:
            node = pending.pop()
            if node not in component:
                component.add(node)
                pending.extend(neighbors[node] - component)
        seen.update(component)
        ids = sorted(component)
        if len(ids) >= 2 and ids == list(range(ids[0], ids[-1] + 1)):
            compounds.append(Evidence(len(ids), cover(sentence, [words[i - 1] for i in ids])))
    return {
        "nested_clauses": best(nested),
        "subject_predicate_gap": gap,
        "noun_stack": best(compounds),
    }


def message(rule: str, value: int) -> str:
    return {
        "nested_clauses": (
            f"{value} finite subordinate clauses occur along one dependency path. "
            "Consider giving one embedded idea its own sentence."
        ),
        "subject_predicate_gap": (
            f"{value} words separate the main subject from its predicate. "
            "Consider moving the main predicate closer to its subject."
        ),
        "noun_stack": (
            f"{value} consecutive nouns form a compound. Consider spelling out one "
            "relationship, unless this is an established domain term."
        ),
    }[rule]
