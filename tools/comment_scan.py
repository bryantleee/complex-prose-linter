"""Extract Java comments or simple C-style comments for review.

Skip strings, chars, and text blocks; render common Javadoc inline tags as text.
Report original comment line ranges and extracted-text spans separately. This
pilot extractor does not implement Java's pre-lexing Unicode escape expansion.
"""

import argparse
import hashlib
import html
import json
import re
import subprocess
from pathlib import Path

from prose_complexity import analyze
from prose_complexity.stanza_adapter import StanzaParser

LEXEMES = re.compile(
    r'"""(?:\\.|(?!""").)*"""|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    r"|(?P<block>/\*.*?\*/)|(?P<line>//[^\r\n]*)",
    re.DOTALL,
)


def inline_tags(text):
    while "{@" in text:
        start = text.index("{@")
        depth = 1
        end = start + 2
        while end < len(text) and depth:
            depth += (text[end] == "{") - (text[end] == "}")
            end += 1
        if depth:
            break
        parts = text[start + 2 : end - 1].split(None, 1)
        tag = parts[0] if parts else ""
        body = parts[1].strip() if len(parts) > 1 else ""
        if tag in {"link", "linkplain"}:
            target, _, label = body.partition(" ")
            body = label or target.lstrip("#")
        text = text[:start] + body + text[end:]
    return html.unescape(
        re.sub(
            r"</?(?:a|b|p|i|br|ul|li|ol|pre|code|em|strong|table|thead|tr|td|hr)\b[^>]*>",
            "",
            text,
            flags=re.IGNORECASE,
        )
    )


def comments(source):
    for match in LEXEMES.finditer(source):
        if match.lastgroup not in {"block", "line"}:
            continue
        raw = match.group()
        text = raw[2:-2] if match.lastgroup == "block" else raw[2:]
        text = re.sub(r"(?m)^\s*\* ?", "", text).strip()
        text = inline_tags(text)
        # Javadoc metadata is not an English sentence; keep description only.
        text = re.split(r"(?m)^\s*@(param|return|throws|see|since|author|deprecated)\b", text)[0]
        if text.strip():
            yield (
                text.strip(),
                [source.count("\n", 0, match.start()) + 1, source.count("\n", 0, match.end()) + 1],
            )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("repository", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--include", action="append", default=[], help="Relative path or glob (default **/*.java)"
    )
    cli.add_argument("--exclude", action="append", default=[], help="Relative path or glob to skip")
    cli.add_argument(
        "--sample", type=int, default=0, help="Deterministic comment sample; 0 means all"
    )
    args = cli.parse_args()
    excluded = {path for pattern in args.exclude for path in args.repository.glob(pattern)}
    paths = sorted(
        {
            path
            for pattern in (args.include or ["**/*.java"])
            for path in args.repository.glob(pattern)
            if path.is_file() and path not in excluded
        }
    )
    candidates = []
    for path in paths:
        if any(part in {"build", ".gradle", "node_modules"} for part in path.parts):
            continue
        raw = path.read_bytes()
        for text, lines in comments(raw.decode("utf-8")):
            relative = path.relative_to(args.repository).as_posix()
            candidates.append(
                {
                    "id": f"{relative}:{lines[0]}",
                    "document": relative,
                    "source_lines": lines,
                    "source_sha256": hashlib.sha256(raw).hexdigest(),
                    "context": text,
                }
            )
    if args.sample < 0:
        cli.error("--sample must be nonnegative")
    selected = sorted(candidates, key=lambda row: hashlib.sha256(row["id"].encode()).hexdigest())
    if args.sample:
        selected = selected[: args.sample]
    selected.sort(key=lambda row: (row["document"], row["source_lines"]))
    parser = StanzaParser()
    records = []
    for i, block in enumerate(selected):
        for sentence_id, sentence in enumerate(
            analyze(block["context"], parser=parser)["sentences"]
        ):
            records.append({**block, "id": f"{block['id']}:{sentence_id}", **sentence})
        if (i + 1) % 50 == 0:
            print(f"Analyzed {i + 1}/{len(selected)} comments.", flush=True)
    revision = subprocess.check_output(
        ["git", "-C", str(args.repository), "rev-parse", "HEAD"], text=True
    ).strip()
    report = {
        "repository": args.repository.name,
        "revision": revision,
        "runtime_profile": parser.runtime_profile,
        "candidate_comments": len(candidates),
        "selected_comments": len(selected),
        "sentences": records,
        "selection": {
            "include": args.include,
            "exclude": args.exclude,
            "sample": args.sample,
            "ordering": "SHA-256 of relative path and source start line",
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Scanned {len(records)} sentences from {len(selected)} comments.")


if __name__ == "__main__":
    main()
