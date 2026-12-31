"""Pure structural measurements; no model, I/O, or editorial scoring."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from .records import Sentence, Word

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


@dataclass(frozen=True)
class Context:
    """One sentence and the structure its rules share."""

    sentence: Sentence
    children: dict[int, list[Word]]
    finite: set[int]
    # Finite words without auxiliaries and copulas, which belong to another predicate.
    predicates: set[int]
    # First word ID of each clause that follows a noun and opens with a relative word.
    clauses: dict[int, int]

    @property
    def root(self) -> Word:
        return self.children[0][0]


@dataclass(frozen=True)
class Rule:
    id: str
    default: int
    minimum: int
    find: Callable[[Context], Evidence | None]
    message: Callable[[int], str]


def counted(word: Word) -> bool:
    return word.upos not in {"PUNCT", "SYM"}


def cover(sentence: Sentence, words: list[Word]) -> tuple[int, int]:
    tokens = [sentence.tokens[w.token] for w in words]
    return min(t.start for t in tokens), max(t.end for t in tokens)


def best(candidates: list[Evidence]) -> Evidence | None:
    return min(candidates, key=lambda e: (-e.value, *e.span)) if candidates else None


def subtree(word: Word, children: dict[int, list[Word]]) -> list[Word]:
    members = []
    pending = [word]
    while pending:
        node = pending.pop()
        if node.upos != "PUNCT":
            members.append(node)
        pending.extend(children[node.id])
    return members or [word]


def noun_clauses(
    sentence: Sentence, children: dict[int, list[Word]], finite: set[int]
) -> dict[int, int]:
    """Return marked clause starts by predicate ID."""
    starts = {}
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
        if relation == "parataxis" and (first.deprel != "mark" or first.head != word.id):
            continue
        starts[word.id] = first.id
    return starts


def build_context(sentence: Sentence) -> Context:
    words = sentence.words
    children: dict[int, list[Word]] = {i: [] for i in range(len(words) + 1)}
    for word in words:
        children[word.head].append(word)
    finite = {
        w.id
        for w in words
        if "VerbForm=Fin" in w.feats
        or any(
            c.deprel in {"aux", "aux:pass", "cop"} and "VerbForm=Fin" in c.feats
            for c in children[w.id]
        )
    }
    predicates = {
        w.id for w in words if w.id in finite and w.deprel.split(":")[0] not in {"aux", "cop"}
    }
    return Context(sentence, children, finite, predicates, noun_clauses(sentence, children, finite))


def nested_clauses(context: Context) -> Evidence | None:
    candidates = []
    stack = [(context.root, 0, None)]
    while stack:
        word, depth, outer = stack.pop()
        if word.deprel.split(":")[0] in SUBORDINATE and word.id in context.finite:
            depth += 1
            outer = outer or cover(context.sentence, subtree(word, context.children))
            candidates.append(Evidence(depth, outer))
        stack.extend((child, depth, outer) for child in context.children[word.id])
    return best(candidates)


def subject_predicate_gap(context: Context) -> Evidence | None:
    root = context.root
    subjects = [c for c in context.children[root.id] if c.deprel in {"nsubj", "nsubj:pass"}]
    if len(subjects) != 1 or subjects[0].id > root.id:
        return None
    subject = subjects[0]
    value = sum(counted(w) for w in context.sentence.words[subject.id : root.id - 1])
    return Evidence(value, cover(context.sentence, [subject, root]))


def noun_stack(context: Context) -> Evidence | None:
    words = context.sentence.words
    # The parser can split a backtick-delimited identifier into multiple nouns.
    neighbors: dict[int, set[int]] = {
        w.id: set() for w in words if w.upos == "NOUN" and "`" not in w.text
    }
    for word in words:
        if word.id in neighbors and word.head in neighbors and word.deprel == "compound":
            neighbors[word.id].add(word.head)
            neighbors[word.head].add(word.id)
    seen = set()
    candidates = []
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
            candidates.append(
                Evidence(len(ids), cover(context.sentence, [words[i - 1] for i in ids]))
            )
    return best(candidates)


def complex_fragment(context: Context) -> Evidence | None:
    sentence, root = context.sentence, context.root
    if root.upos not in NOUNS or root.id in context.finite:
        return None
    # Stay within the nominal phrase. A definition after a label can have its own predicate.
    interrupted = False
    pending = [root]
    while pending:
        head = pending.pop()
        for child in context.children[head.id]:
            relation = child.deprel.split(":")[0]
            if relation in {"cop", "nsubj", "csubj"}:
                return None
            if child.id in context.clauses:
                before = sentence.words[root.id : context.clauses[child.id] - 1]
                interrupted |= any(w.text in {",", ":", "(", "—", "–"} for w in before)
            elif relation in {"parataxis", "conj", "appos", "list"} and (
                child.id in context.finite or child.upos == "VERB"
            ):
                return None
            if relation in {"nmod", "appos", "conj", "list"} and child.upos in NOUNS:
                pending.append(child)
    if interrupted:
        content = [w for w in sentence.words if counted(w)]
        return Evidence(len(content), cover(sentence, content))
    return None


def modifier_distance(context: Context) -> Evidence | None:
    words = context.sentence.words
    candidates = []
    for predicate, first in context.clauses.items():
        word = words[predicate - 1]
        if word.deprel.split(":")[0] == "parataxis":
            continue
        head = words[word.head - 1]
        gap = sum(counted(w) for w in words[head.id : first - 1])
        if gap:
            members = subtree(word, context.children)
            candidates.append(Evidence(gap, cover(context.sentence, [head, *members])))
    return best(candidates)


def modifier_chain(context: Context) -> Evidence | None:
    sentence = context.sentence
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


def pronoun_density(context: Context) -> Evidence | None:
    sentence = context.sentence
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


def unmarked_clause(context: Context) -> Evidence | None:
    """Find a generic reference immediately followed by a new subject and predicate."""
    sentence, children, predicates = context.sentence, context.children, context.predicates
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


def long_sentence(context: Context) -> Evidence | None:
    """Limit length warnings to sentences with multiple clauses and punctuation breaks."""
    sentence = context.sentence
    if len(context.predicates) < 3:
        return None
    separators = [w.text for w in sentence.words if w.text in {",", ":", ";"}]
    if len(separators) < 4 or not (":" in separators or ";" in separators):
        return None
    content = [w for w in sentence.words if counted(w)]
    return Evidence(len(content), cover(sentence, content))


# Configuration, measurement and warnings all follow this table and its order.
RULES = (
    Rule(
        "nested_clauses",
        default=2,
        minimum=1,
        find=nested_clauses,
        message=lambda value: (
            f"{value} finite subordinate clauses occur along one dependency path. "
            "Consider giving one embedded idea its own sentence."
        ),
    ),
    Rule(
        "subject_predicate_gap",
        default=7,
        minimum=0,
        find=subject_predicate_gap,
        message=lambda value: (
            f"{value} words separate the main subject from its predicate. "
            "Consider moving the main predicate closer to its subject."
        ),
    ),
    Rule(
        "noun_stack",
        default=3,
        minimum=2,
        find=noun_stack,
        message=lambda value: (
            f"{value} consecutive nouns form a compound. Consider spelling out one "
            "relationship, unless this is an established domain term."
        ),
    ),
    Rule(
        "complex_fragment",
        default=12,
        minimum=1,
        find=complex_fragment,
        message=lambda value: (
            f"This {value}-word noun phrase contains a clause but may lack a main verb. "
            "If this is an instruction, start with the action."
        ),
    ),
    Rule(
        "modifier_distance",
        default=4,
        minimum=1,
        find=modifier_distance,
        message=lambda value: (
            f"{value} {'word separates' if value == 1 else 'words separate'} a noun "
            "from a clause that may describe it. "
            "Move the clause closer or repeat the noun in a new sentence."
        ),
    ),
    Rule(
        "modifier_chain",
        default=4,
        minimum=2,
        find=modifier_chain,
        message=lambda value: (
            f"{value} modifiers follow the nouns in this phrase. "
            "Consider stating one detail separately."
        ),
    ),
    Rule(
        "pronoun_density",
        default=5,
        minimum=2,
        find=pronoun_density,
        message=lambda value: (
            f"{value} pronouns occur within {WINDOW} words. "
            "If the reference changes, repeat the noun."
        ),
    ),
    Rule(
        "unmarked_clause",
        default=4,
        minimum=3,
        find=unmarked_clause,
        message=lambda value: (
            "A new subject follows a pronoun or a general noun. "
            "Consider naming the object or starting a new sentence."
        ),
    ),
    Rule(
        "long_sentence",
        default=35,
        minimum=1,
        find=long_sentence,
        message=lambda value: (
            f"This {value}-word sentence has several clauses. "
            "Consider splitting it at a colon or semicolon."
        ),
    ),
)


def measure(sentence: Sentence) -> dict[str, Evidence | None]:
    context = build_context(sentence)
    return {rule.id: rule.find(context) for rule in RULES}
