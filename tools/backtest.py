"""Compare the original three rules with all rules on the same extracted sentences."""

import argparse
import json
from collections import Counter
from pathlib import Path

from prose_complexity import Config
from prose_complexity.cli import unique_object

ORIGINAL = {"nested_clauses", "subject_predicate_gap", "noun_stack"}


def compare(scan, config):
    thresholds = config.thresholds()
    counts = {name: 0 for name in thresholds}
    added = {name: 0 for name in thresholds if name not in ORIGINAL}
    original = 0
    new_ids = []
    documents = Counter()
    for row in scan["sentences"]:
        metrics = row["metrics"]
        if metrics.keys() != thresholds.keys():
            raise ValueError("rescan with the current rules before comparing thresholds")
        hits = {
            name
            for name, value in metrics.items()
            if value is not None and value >= thresholds[name]
        }
        for name in hits:
            counts[name] += 1
        if hits & ORIGINAL:
            original += 1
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
        "extended_flagged_sentences": original + len(new_ids),
        "warnings_by_rule": counts,
        "newly_flagged_sentences": len(new_ids),
        "newly_flagged_by_rule": added,
        "newly_flagged_by_document": dict(sorted(documents.items())),
        "newly_flagged_ids": new_ids,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("scan", type=Path, help="Current JSON report from pilot_scan.py")
    cli.add_argument("output", type=Path)
    cli.add_argument("--config", type=Path, help="Thresholds applied to both sets of rules")
    args = cli.parse_args()
    try:
        config = Config()
        if args.config:
            values = json.loads(args.config.read_text("utf-8"), object_pairs_hook=unique_object)
            config = Config.from_mapping(values)
        result = compare(json.loads(args.scan.read_text("utf-8")), config)
    except (KeyError, ValueError) as exc:
        cli.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"{result['original_flagged_sentences']} → {result['extended_flagged_sentences']} "
        f"flagged sentences out of {result['sentence_count']} "
        f"({result['newly_flagged_sentences']} additional)."
    )


if __name__ == "__main__":
    main()
