"""Record observed parser behavior when intentionally qualifying a new profile."""

import json
from dataclasses import asdict
from pathlib import Path

from prose_complexity import analyze
from prose_complexity.analysis import serialize
from prose_complexity.stanza_adapter import StanzaParser

root = Path(__file__).resolve().parents[1]
fixtures = root / "tests" / "fixtures"
text = (fixtures / "parser-input.txt").read_bytes().decode("utf-8")
parser = StanzaParser()
sentences = parser.parse(text)
(fixtures / "parser-trees.json").write_text(
    json.dumps(
        {"runtime_profile": parser.runtime_profile, "sentences": [asdict(s) for s in sentences]},
        indent=2,
        ensure_ascii=False,
    )
    + "\n",
    encoding="utf-8",
)
(fixtures / "parser-output.json").write_text(
    serialize(analyze(text, parser=parser)), encoding="utf-8"
)
print("Recorded observed parser output; review tree changes before accepting this profile.")
