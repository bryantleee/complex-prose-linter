"""Tune thresholds on development documents and report held-out document splits."""

import argparse
import itertools
import json
from pathlib import Path

from prose_complexity import Config

GRID = {
    "nested_clauses": (2, 3, 4),
    "subject_predicate_gap": (7, 10, 12, 16),
    "noun_stack": (3, 4, 5, 6),
}
# Every complete set of rules that a saved scan can contain. When the rules change,
# append the new set and keep the old ones, so that earlier scans stay comparable.
ORIGINAL = frozenset({"nested_clauses", "subject_predicate_gap", "noun_stack"})
SEVEN = ORIGINAL | {"complex_fragment", "modifier_distance", "modifier_chain", "pronoun_density"}
NINE = SEVEN | {"unmarked_clause", "long_sentence"}
RULE_SETS = (ORIGINAL, SEVEN, NINE)


def reference_thresholds(rows):
    """Accept scans with one complete set of rules, never a mixture."""
    defaults = Config().thresholds()
    keys = rows[0]["metrics"].keys()
    if keys not in RULE_SETS or any(row["metrics"].keys() != keys for row in rows):
        raise ValueError("inconsistent or unsupported scan metrics")
    return {key: value for key, value in defaults.items() if key in keys}


def triggered(row, thresholds):
    return [
        rule
        for rule, threshold in thresholds.items()
        if row["metrics"][rule] is not None and row["metrics"][rule] >= threshold
    ]


def score(rows, predict):
    counts = {"true_positive": 0, "false_positive": 0, "false_negative": 0, "true_negative": 0}
    excluded = 0
    warning_sentences = 0
    warnings = 0
    cases = {"false_positives": [], "misses": []}
    for row in rows:
        hits = predict(row)
        warnings += len(hits)
        warning_sentences += bool(hits)
        if row["label"] == "uncertain":
            excluded += 1
            continue
        actual = row["label"] == "revise"
        name = (
            "true_positive"
            if hits and actual
            else "false_positive"
            if hits
            else "false_negative"
            if actual
            else "true_negative"
        )
        counts[name] += 1
        if name in {"false_positive", "false_negative"}:
            cases["false_positives" if hits else "misses"].append(row["id"])
    tp, fp, fn = (counts[k] for k in ("true_positive", "false_positive", "false_negative"))
    return {
        **counts,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "sentence_count": len(rows),
        "uncertain_excluded": excluded,
        "warning_sentences": warning_sentences,
        "warning_sentences_per_100": 100 * warning_sentences / len(rows) if rows else 0,
        "warnings": warnings,
        "warnings_per_100": 100 * warnings / len(rows) if rows else 0,
        **cases,
    }


def tune(dev):
    defaults = reference_thresholds(dev)
    candidates = []
    for values in itertools.product(*GRID.values()):
        config = {**defaults, **dict(zip(GRID, values, strict=True))}
        stats = score(dev, lambda row, config=config: triggered(row, config))
        tp, fp, fn = (stats[k] for k in ("true_positive", "false_positive", "false_negative"))
        # F0.5 weights precision more heavily than recall, without consulting held-out labels.
        f05 = 1.25 * tp / (1.25 * tp + fp + 0.25 * fn) if tp + fp + fn else 0
        candidates.append(((-f05, stats["warning_sentences"], values), config, stats))
    _, config, stats = min(candidates, key=lambda entry: entry[0])
    # Match sentence warning rate on development data; prefer the higher cutoff on a tie.
    cutoff = min(
        range(1, max(row["word_count"] for row in dev) + 2),
        key=lambda n: (
            abs(sum(row["word_count"] >= n for row in dev) - stats["warning_sentences"]),
            -n,
        ),
    )
    return config, cutoff


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scan", type=Path, required=True)
    cli.add_argument("--labels", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--candidate-config", type=Path, required=True)
    args = cli.parse_args()
    scan = json.loads(args.scan.read_text())
    labels = json.loads(args.labels.read_text())
    if labels["source_revision"] != scan["revision"]:
        raise ValueError("labels refer to a different source revision")
    source = {row["id"]: row for row in scan["sentences"]}
    rows = []
    for label in labels["sentences"]:
        original = source[label["id"]]
        if (
            label.get("text", original["text"]) != original["text"]
            or label.get("document", original["document"]) != original["document"]
        ):
            raise ValueError("label text or document differs from the scanned source")
        rows.append({**original, "label": label["label"], "split": label["split"]})
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("duplicate labeled sentence")
    if any(row["label"] not in {"keep", "revise", "uncertain"} for row in rows):
        raise ValueError("invalid editorial label")
    if any(row["split"] not in {"development", "held_out"} for row in rows):
        raise ValueError("invalid document split")
    dev = [row for row in rows if row["split"] == "development"]
    held = [row for row in rows if row["split"] == "held_out"]
    if not dev or not held:
        raise ValueError("both development and held-out documents are required")
    if {r["document"] for r in dev} & {r["document"] for r in held}:
        raise ValueError("document leakage between evaluation splits")
    defaults = reference_thresholds(rows)
    config, cutoff = tune(dev)
    methods = {
        "reference": lambda row: triggered(row, defaults),
        "development_candidate": lambda row: triggered(row, config),
        "word_count_baseline": lambda row: ["word_count"] if row["word_count"] >= cutoff else [],
    }
    report = {
        "status": labels["status"],
        "runtime_profile": scan["runtime_profile"],
        "source_revision": scan["revision"],
        "reference_thresholds": defaults,
        "candidate_thresholds": config,
        "baseline_word_count_threshold": cutoff,
        "selection": "Tune clause depth, subject gap and noun stack only. "
        "Maximize development F0.5, then fewer flagged sentences, then "
        "lexicographic thresholds. Match baseline warning-sentence count "
        "on development only, choosing the higher cutoff on ties.",
        "results": {
            split: {name: score(sample, predict) for name, predict in methods.items()}
            for split, sample in (("development", dev), ("held_out", held))
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.candidate_config.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    args.candidate_config.write_text(json.dumps(config, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
