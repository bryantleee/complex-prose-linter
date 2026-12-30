"""Pure structural measurements; no model, I/O, or editorial scoring."""

from collections import deque
from dataclasses import dataclass

from .records import Sentence, Word

RULE_MINIMUMS = {
    "nested_clauses": 1,
    "subject_predicate_gap": 0,
    "noun_stack": 2,
    "complex_fragment": 1,
    "modifier_distance": 1,
    "modifier_chain": 2,
    "pronoun_density": 2,
    "unmarked_clause": 3,
    "long_sentence": 1,
}
RULE_IDS = tuple(RULE_MINIMUMS)
SUBORDINATE = frozenset({"acl", "advcl", "ccomp", "csubj", "xcomp"})
NOUNS = frozenset({"NOUN", "PROPN"})
RELATIVES = frozenset({"that", "which", "who", "whom", "whose", "where"})
PRONOUNS = frozenset("it its they them their this that these those one ones what which".split())
REFERENCES = frozenset(
    "one ones other others thing things something everything anything nothing "
    "it them this that these those".split()
)
WINDOW = 16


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


def pronoun_density(sentence: Sentence) -> Evidence | None:
    window: deque[tuple[int, Word]] = deque()
    candidates = []
    for index, word in enumerate(w for w in sentence.words if counted(w)):
        if word.upos != "PRON" or word.deprel == "expl" or word.text.casefold() not in PRONOUNS:
            continue
        while window and index - window[0][0] >= WINDOW:
            window.popleft()
        window.append((index, word))
        if len({w.text.casefold() for _, w in window}) < len(window):
            candidates.append(Evidence(len(window), cover(sentence, [window[0][1], word])))
    return best(candidates)


def complex_fragment(
    sentence: Sentence, children: dict[int, list[Word]], finite: set[int], clauses: dict[int, int]
) -> Evidence | None:
    root = children[0][0]
    if root.upos not in NOUNS or root.id in finite:
        return None
    # Stay within the nominal phrase. A definition after a label can have its own predicate.
    interrupted = False
    pending = [root]
    while pending:
        head = pending.pop()
        for child in children[head.id]:
            relation = child.deprel.split(":")[0]
            if relation in {"cop", "nsubj", "csubj"}:
                return None
            if child.id in clauses:
                before = sentence.words[root.id : clauses[child.id] - 1]
                interrupted |= any(w.text in {",", ":", "(", "—", "–"} for w in before)
            elif relation in {"parataxis", "conj", "appos", "list"} and (
                child.id in finite or child.upos == "VERB"
            ):
                return None
            if relation in {"nmod", "appos", "conj", "list"} and child.upos in NOUNS:
                pending.append(child)
    if interrupted:
        content = [w for w in sentence.words if counted(w)]
        return Evidence(len(content), cover(sentence, content))
    return None


def modifier_chain(sentence: Sentence) -> Evidence | None:
    # Postmodifiers follow their heads, so the phrase that owns a head is already known.
    owner: dict[int, int] = {}
    groups: dict[int, list[Word]] = {}
    for word in sentence.words:
        if not 0 < word.head < word.id:
            continue
        head = sentence.words[word.head - 1]
        clause = word.deprel.split(":")[0] == "acl"
        if head.upos not in NOUNS or not (clause or word.deprel == "nmod"):
            continue
        start = owner.get(head.id, head.id)
        groups.setdefault(start, []).append(word)
        if not clause:
            owner[word.id] = start
    return best(
        [
            Evidence(len(group), cover(sentence, [sentence.words[start - 1], group[-1]]))
            for start, group in groups.items()
            if len(group) >= 2
        ]
    )


def noun_clauses(
    sentence: Sentence, children: dict[int, list[Word]], finite: set[int]
) -> tuple[dict[int, int], Evidence | None]:
    """Return marked clause starts by predicate ID and the widest noun-to-clause gap."""
    starts = {}
    distances = []
    for word in sentence.words:
        relation = word.deprel.split(":")[0]
        if word.id not in finite or (
            relation not in {"acl", "parataxis"} and word.deprel != "advcl:relcl"
        ):
            continue
        head = sentence.words[word.head - 1]
        if head.upos not in NOUNS:
            continue
        members = subtree(word, children)
        first = min((w for w in members if counted(w)), key=lambda w: w.id, default=None)
        if not first or first.id <= head.id or first.text.casefold() not in RELATIVES:
            continue
        # Stanza sometimes parses a trailing "that ..." as parataxis. A subordinate
        # marker supports a fragment warning, but gives no reliable noun attachment.
        if relation == "parataxis":
            if first.deprel == "mark" and first.head == word.id:
                starts[word.id] = first.id
            continue
        starts[word.id] = first.id
        gap = sum(counted(w) for w in sentence.words[head.id : first.id - 1])
        if gap:
            distances.append(Evidence(gap, cover(sentence, [head, *members])))
    return starts, best(distances)


def subtree(word: Word, children: dict[int, list[Word]]) -> list[Word]:
    members = []
    pending = [word]
    while pending:
        node = pending.pop()
        if node.upos != "PUNCT":
            members.append(node)
        pending.extend(children[node.id])
    return members or [word]


def unmarked_clause(
    sentence: Sentence, children: dict[int, list[Word]], predicates: set[int]
) -> Evidence | None:
    """Find a generic reference immediately followed by a new subject and predicate."""
    candidates = []
    for verb in sentence.words:
        if verb.id not in predicates:
            continue
        subjects = [
            w for w in children[verb.id] if w.deprel in {"nsubj", "nsubj:pass"} and w.id < verb.id
        ]
        if not subjects:
            continue
        # A short relative like "the one we chose" is usually clear.
        relative = verb.deprel in {"acl", "acl:relcl", "advcl:relcl"} and len(predicates) >= 3
        if len(subjects) == 1 and not relative and verb.deprel != "parataxis":
            continue
        first = min(subtree(subjects[-1], children), key=lambda w: w.id)
        if first.id < 2 or first.text.casefold() in RELATIVES:
            continue
        previous = sentence.words[first.id - 2]
        if (
            previous.token == first.token
            or previous.text.casefold() not in REFERENCES
            or previous.upos not in {"NOUN", "PRON"}
        ):
            continue
        if len(subjects) > 1:
            # The parser sometimes gives the same predicate both subjects.
            # Require an article starting a fresh noun phrase after the earlier one.
            if first.text.casefold() not in {"a", "an", "the"} or previous not in subtree(
                subjects[-2], children
            ):
                continue
        else:
            if relative and verb.head != previous.id:
                continue
            if any(w.id < first.id for w in subtree(verb, children)):
                continue
        width = sum(counted(w) for w in sentence.words[previous.id - 1 : verb.id])
        candidates.append(Evidence(width, cover(sentence, [previous, verb])))
    return best(candidates)


def long_sentence(sentence: Sentence, predicates: set[int]) -> Evidence | None:
    """Limit length warnings to sentences with multiple clauses and punctuation breaks."""
    if len(predicates) < 3:
        return None
    separators = [w.text for w in sentence.words if w.text in {",", ":", ";"}]
    if len(separators) < 4 or not (":" in separators or ";" in separators):
        return None
    content = [w for w in sentence.words if counted(w)]
    return Evidence(len(content), cover(sentence, content))


def measure(sentence: Sentence) -> dict[str, Evidence | None]:
    words = sentence.words
    children: dict[int, list[Word]] = {i: [] for i in range(len(words) + 1)}
    for word in words:
        children[word.head].append(word)
    root = children[0][0]
    finite = {
        w.id
        for w in words
        if "VerbForm=Fin" in w.feats
        or any(
            c.deprel in {"aux", "aux:pass", "cop"} and "VerbForm=Fin" in c.feats
            for c in children[w.id]
        )
    }

    nested = []
    stack = [(root, 0, None)]
    while stack:
        word, depth, outer = stack.pop()
        if word.deprel.split(":")[0] in SUBORDINATE and word.id in finite:
            depth += 1
            outer = outer or cover(sentence, subtree(word, children))
            nested.append(Evidence(depth, outer))
        stack.extend((child, depth, outer) for child in children[word.id])

    gap = None
    subjects = [c for c in children[root.id] if c.deprel in {"nsubj", "nsubj:pass"}]
    if len(subjects) == 1 and subjects[0].id < root.id:
        subject = subjects[0]
        value = sum(counted(w) for w in words[subject.id : root.id - 1])
        gap = Evidence(value, cover(sentence, [subject, root]))

    # The parser can split a backtick-delimited identifier into multiple nouns.
    neighbors: dict[int, set[int]] = {
        w.id: set() for w in words if w.upos == "NOUN" and "`" not in w.text
    }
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
    starts, distance = noun_clauses(sentence, children, finite)
    predicates = {
        w.id for w in words if w.id in finite and w.deprel.split(":")[0] not in {"aux", "cop"}
    }
    return {
        "nested_clauses": best(nested),
        "subject_predicate_gap": gap,
        "noun_stack": best(compounds),
        "complex_fragment": complex_fragment(sentence, children, finite, starts),
        "modifier_distance": distance,
        "modifier_chain": modifier_chain(sentence),
        "pronoun_density": pronoun_density(sentence),
        "unmarked_clause": unmarked_clause(sentence, children, predicates),
        "long_sentence": long_sentence(sentence, predicates),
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
        "complex_fragment": (
            f"This {value}-word noun phrase contains a clause but may lack a main verb. "
            "If this is an instruction, start with the action."
        ),
        "modifier_distance": (
            f"{value} {'word separates' if value == 1 else 'words separate'} a noun "
            "from a clause that may describe it. "
            "Move the clause closer or repeat the noun in a new sentence."
        ),
        "modifier_chain": (
            f"{value} modifiers follow the nouns in this phrase. "
            "Consider stating one detail separately."
        ),
        "pronoun_density": (
            f"{value} pronouns occur within {WINDOW} words. "
            "If the reference changes, repeat the noun."
        ),
        "unmarked_clause": (
            "A new subject follows a pronoun or a general noun. "
            "Consider naming the object or starting a new sentence."
        ),
        "long_sentence": (
            f"This {value}-word sentence has several clauses. "
            "Consider splitting it at a colon or semicolon."
        ),
    }[rule]
