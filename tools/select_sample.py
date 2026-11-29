"""Select a repeatable, document-stratified corpus before editorial labeling."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--scan", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--development-document", action="append", required=True)
    cli.add_argument("--per-document", type=int, default=20)
    args = cli.parse_args()
    if args.per_document < 1:
        cli.error("--per-document must be positive")
    scan = json.loads(args.scan.read_text())
    groups = defaultdict(list)
    for row in scan["sentences"]:
        groups[row["document"]].append(row)
    dev = set(args.development_document)
    if not dev <= groups.keys() or not groups.keys() - dev:
        cli.error("development documents must exist and leave held-out documents")
    selected = []
    for document, rows in sorted(groups.items()):
        chosen = sorted(
            rows, key=lambda row: hashlib.sha256(("pilot-v1:" + row["id"]).encode()).hexdigest()
        )[: args.per_document]
        for row in sorted(chosen, key=lambda row: rows.index(row)):
            selected.append(
                {
                    **{
                        key: row[key]
                        for key in ("id", "document", "source_lines", "context", "text", "span")
                    },
                    "split": "development" if document in dev else "held_out",
                    "label": "uncertain",
                    "troublesome_spans": [],
                    "reason": "Pending review.",
                }
            )
    report = {
        "status": "Unreviewed; do not report evaluation metrics yet.",
        "source_revision": scan["revision"],
        "sentences": selected,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
