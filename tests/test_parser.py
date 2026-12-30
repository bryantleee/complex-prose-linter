import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from prose_complexity import AnalysisError, analyze
from prose_complexity.analysis import serialize
from prose_complexity.fixtures import FixtureParser
from prose_complexity.stanza_adapter import StanzaParser, default_model_dir, verify_assets

FIXTURES = Path(__file__).parent / "fixtures"
ASSETS_AVAILABLE = (default_model_dir() / "resources.json").is_file()
needs_assets = pytest.mark.skipif(
    not ASSETS_AVAILABLE, reason="provision pinned model assets first"
)


@pytest.mark.parser
@needs_assets
def test_observed_parser_trees():
    text = (FIXTURES / "parser-input.txt").read_bytes().decode("utf-8")
    parser = StanzaParser()
    observed = json.loads(
        json.dumps(
            {
                "runtime_profile": parser.runtime_profile,
                "sentences": [asdict(s) for s in parser.parse(text)],
            }
        )
    )
    assert observed == json.loads((FIXTURES / "parser-trees.json").read_text())
    assert serialize(analyze(text, parser=parser)) == (FIXTURES / "parser-output.json").read_text()


@pytest.mark.parser
@needs_assets
def test_byte_identical_offline_fresh_processes():
    # Refuse network connections, including those attempted indirectly by libraries.
    entrypoint = """
import socket
def offline(*args, **kwargs):
    raise AssertionError('network connection attempted during analysis')
socket.socket.connect = offline
socket.socket.connect_ex = offline
socket.create_connection = offline
from prose_complexity.cli import main
raise SystemExit(main())
"""
    expected = (FIXTURES / "parser-output.json").read_bytes()
    for seed in ("1", "98765", "random"):
        proc = subprocess.run(
            [sys.executable, "-c", entrypoint],
            input=(FIXTURES / "parser-input.txt").read_bytes(),
            capture_output=True,
            check=False,
            env={**os.environ, "PYTHONHASHSEED": seed, "OMP_NUM_THREADS": "8"},
        )
        assert proc.returncode == 0, proc.stderr.decode()
        assert proc.stdout == expected
        assert proc.stderr == b""


@pytest.mark.parametrize(
    "raw,expected", [(b"\xff", b"invalid UTF-8"), (b"Hello.", b"unavailable model assets")]
)
def test_cli_explicit_errors_without_stdout(raw, expected, tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "prose_complexity", "--model-dir", str(tmp_path)],
        input=raw,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 2
    assert proc.stdout == b""
    assert expected in proc.stderr


@pytest.mark.parametrize(
    "value",
    ['{"noun_stack": true}', '{"surprise": 2}', "[]", '{"noun_stack": 2, "noun_stack": 3}', "{"],
)
def test_cli_configuration_errors(value, tmp_path):
    path = tmp_path / "config.json"
    path.write_text(value)
    proc = subprocess.run(
        [sys.executable, "-m", "prose_complexity", "--config", str(path)],
        input=b"",
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 2
    assert proc.stdout == b""
    assert b"configuration" in proc.stderr


def test_corrupt_assets_rejected(tmp_path):
    path = tmp_path / "model.pt"
    path.write_bytes(b"broken")
    with pytest.raises(AnalysisError, match="SHA-256 mismatch"):
        verify_assets(tmp_path, {"assets": {"model.pt": "0" * 64}})


def test_saved_hand_tree_is_independent_of_parser_output():
    fixture = json.loads((FIXTURES / "hand-rollout.json").read_text())
    result = analyze(fixture["text"], parser=FixtureParser(fixture))
    assert result["sentences"][0]["metrics"]["nested_clauses"] == 2
    assert result["sentences"][0]["metrics"]["subject_predicate_gap"] == 7


@pytest.mark.parser
@needs_assets
def test_interrupted_fields_and_clear_instructions():
    parser = StanzaParser()
    for text, expected in [
        (
            "A row for each tool, in order of priority, that the editor can load.",
            {"complex_fragment", "modifier_distance"},
        ),
        (
            "A list of steps for the user, in the order shown, that describes the process.",
            {"complex_fragment", "modifier_chain"},
        ),
        ("A price, in whole units of currency, that no other product has.", {"complex_fragment"}),
        ("It opens it when it sees it and closes it again.", {"pronoun_density"}),
        ("Choose a unique value in points of armor.", set()),
    ]:
        (row,) = analyze(text, parser=parser)["sentences"]
        assert {w["rule"] for w in row["warnings"]} == expected
