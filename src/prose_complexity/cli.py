"""UTF-8 plain-text CLI with one canonical JSON result on stdout."""

import argparse
import json
import sys

from .analysis import analyze, serialize
from .config import Config
from .records import AnalysisError
from .stanza_adapter import StanzaParser


def unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise AnalysisError(f"invalid configuration: duplicate key {key}")
        result[key] = value
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Advisory English sentence-structure linting")
    parser.add_argument("file", nargs="?", default="-", help="UTF-8 text file, or - for stdin")
    parser.add_argument("--config", help="JSON object containing rule thresholds")
    parser.add_argument("--model-dir", help="Directory provisioned with pinned model assets")
    parser.add_argument("--version", action="version", version="%(prog)s 0.1.0")
    args = parser.parse_args(argv)
    try:
        config = Config()
        if args.config:
            with open(args.config, encoding="utf-8", newline="") as handle:
                config = Config.from_mapping(json.load(handle, object_pairs_hook=unique_object))
        if args.file == "-":
            raw = sys.stdin.buffer.read()
        else:
            with open(args.file, "rb") as handle:
                raw = handle.read()
        text = raw.decode("utf-8", errors="strict")
        result = analyze(text, config, parser=StanzaParser(args.model_dir))
        sys.stdout.buffer.write(serialize(result).encode("utf-8"))
        return 0
    except UnicodeError:
        print("complex-prose-linter: invalid UTF-8 input or configuration", file=sys.stderr)
    except json.JSONDecodeError:
        print("complex-prose-linter: invalid configuration: malformed JSON", file=sys.stderr)
    except AnalysisError as exc:
        print(f"complex-prose-linter: {exc}", file=sys.stderr)
    except OSError as exc:
        print(
            f"complex-prose-linter: cannot read or write input/output ({exc.strerror})",
            file=sys.stderr,
        )
    return 2
