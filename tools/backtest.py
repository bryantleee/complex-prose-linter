"""Compare rules on the same sentences, optionally against a previous scan."""

import argparse
import json
from collections import Counter
from pathlib import Path

from prose_complexity import Config
from prose_complexity.cli import unique_object

if __package__:
    from .evaluate import reference_thresholds, triggered
else:
    from evaluate import reference_thresholds, triggered

ORIGINAL = {"nested_clauses", "subject_predicate_gap", "noun_stack"}


def paired_rows(scan, baseline):
    for key in ("revision", "runtime_profile"):
        if baseline[key] != scan[key]:
            raise ValueError(f"baseline {key} differs")
    rows = {row["id"]: row for row in baseline["sentences"]}
    if len(rows) != len(baseline["sentences"]) or len(rows) != len(scan["sentences"]):
        raise ValueError("duplicate or missing baseline sentence")
    seen = set()
    fields = ("document", "context", "text", "span", "word_count")
    for row in scan["sentences"]:
        other = rows.get(row["id"])
        if row["id"] in seen or other is None or any(row[key] != other[key] for key in fields):
            raise ValueError(f"baseline sentence differs: {row['id']}")
        seen.add(row["id"])
    return rows


def compare(scan, config, baseline=None):
    settings = config.thresholds()
    current = reference_thresholds(scan["sentences"]) if scan["sentences"] else settings
    thresholds = {name: settings[name] for name in current}
    if baseline is None:
        previous = ORIGINAL
        before = None
    else:
        before = paired_rows(scan, baseline)
        previous = reference_thresholds(baseline["sentences"]) if before else settings
    old_thresholds = {name: value for name, value in settings.items() if name in previous}
    old_counts = dict.fromkeys(old_thresholds, 0)
    counts = {name: 0 for name in thresholds}
    added = {name: 0 for name in thresholds if before is not None or name not in ORIGINAL}
    original = 0
    new_ids = []
    removed = []
    documents = Counter()
    for row in scan["sentences"]:
        prior = triggered(before[row["id"]] if before is not None else row, old_thresholds)
        hits = triggered(row, thresholds)
        for name in prior:
            old_counts[name] += 1
        for name in hits:
            counts[name] += 1
        if prior:
            original += 1
            if not hits:
                removed.append(row["id"])
        elif hits:
            new_ids.append(row["id"])
            documents[row["document"]] += 1
            for name in hits:
                added[name] += 1

    return {
        "source_revision": scan["revision"],
        "runtime_profile": scan["runtime_profile"],
        "thresholds": thresholds,
        "sentence_count": len(scan["sentences"]),
        "original_flagged_sentences": original,
        "extended_flagged_sentences": original + len(new_ids) - len(removed),
        "original_warnings_by_rule": old_counts,
        "warnings_by_rule": counts,
        "no_longer_flagged_sentences": len(removed),
        "no_longer_flagged_ids": removed,
        "newly_flagged_sentences": len(new_ids),
        "newly_flagged_by_rule": added,
        "newly_flagged_by_document": dict(sorted(documents.items())),
        "newly_flagged_ids": new_ids,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("scan", type=Path, help="Current Markdown or comment scan")
    cli.add_argument("output", type=Path)
    cli.add_argument("--baseline", type=Path, help="Earlier scan of the same text and parser")
    cli.add_argument("--config", type=Path, help="Thresholds applied to both sets of rules")
    args = cli.parse_args()
    try:
        config = Config()
        if args.config:
            values = json.loads(args.config.read_text("utf-8"), object_pairs_hook=unique_object)
            config = Config.from_mapping(values)
        baseline = json.loads(args.baseline.read_text("utf-8")) if args.baseline else None
        result = compare(json.loads(args.scan.read_text("utf-8")), config, baseline)
    except (KeyError, ValueError) as exc:
        cli.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"{result['original_flagged_sentences']} → {result['extended_flagged_sentences']} "
        f"flagged sentences out of {result['sentence_count']} "
        f"({result['newly_flagged_sentences']} added, "
        f"{result['no_longer_flagged_sentences']} removed)."
    )


if __name__ == "__main__":
    main()
