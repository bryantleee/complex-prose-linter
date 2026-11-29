"""Extract Markdown prose blocks for the pilot; this is not native Markdown linting.

Locations refer to the containing original source block. Analysis offsets refer
to extracted plain text. Never apply these offsets to the Markdown source.
"""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from markdown_it import MarkdownIt

from prose_complexity import analyze
from prose_complexity.stanza_adapter import StanzaParser


def blocks(source: str):
    tokens = MarkdownIt("commonmark").enable("table").parse(source)
    for i, token in enumerate(tokens):
        if token.type != "inline" or i == 0 or tokens[i - 1].type != "paragraph_open":
            continue
        text = "".join(
            child.content
            if child.type in {"text", "code_inline"}
            else "\n"
            if child.type in {"softbreak", "hardbreak"}
            else ""
            for child in token.children or []
        )
        if text.strip():
            yield text, [token.map[0] + 1, token.map[1]]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("repository", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--include", action="append", default=[], help="Relative Markdown path or glob"
    )
    args = cli.parse_args()
    parser = StanzaParser()
    revision = subprocess.check_output(
        ["git", "-C", str(args.repository), "rev-parse", "HEAD"], text=True
    ).strip()
    records = []
    documents = []
    paths = sorted(
        {
            path
            for pattern in (args.include or ["**/README.md", "docs/**/*.md"])
            for path in args.repository.glob(pattern)
            if path.is_file()
        }
    )
    for path in paths:
        relative = path.relative_to(args.repository).as_posix()
        if path.name == "NOTICE.md" or (
            any(part in {".git", "vendor", "build"} for part in path.parts)
        ):
            continue
        raw = path.read_bytes()
        documents.append({"path": relative, "sha256": hashlib.sha256(raw).hexdigest()})
        for block_id, (text, lines) in enumerate(blocks(raw.decode("utf-8"))):
            for sentence_id, sentence in enumerate(analyze(text, parser=parser)["sentences"]):
                records.append(
                    {
                        "id": f"{relative}:{block_id}:{sentence_id}",
                        "document": relative,
                        "source_lines": lines,
                        "context": text,
                        **sentence,
                    }
                )
    report = {
        "repository": args.repository.name,
        "revision": revision,
        "runtime_profile": parser.runtime_profile,
        "documents": documents,
        "sentences": records,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Scanned {len(records)} sentences in {len(documents)} documents.")


if __name__ == "__main__":
    main()
