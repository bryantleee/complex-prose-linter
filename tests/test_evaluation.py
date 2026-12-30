import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from prose_complexity import Config

SCRIPT = Path(__file__).parents[1] / "tools" / "evaluate.py"
spec = importlib.util.spec_from_file_location("evaluation", SCRIPT)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


def test_uncertain_cases_count_for_rates_but_not_confusion_matrix():
    rows = [
        {"id": str(i), "label": label, "hits": hits}
        for i, (label, hits) in enumerate(
            [
                ("revise", ["a", "b"]),
                ("keep", ["a"]),
                ("revise", []),
                ("keep", []),
                ("uncertain", ["a"]),
            ]
        )
    ]
    result = evaluation.score(rows, lambda row: row["hits"])
    assert [
        result[key]
        for key in ("true_positive", "false_positive", "false_negative", "true_negative")
    ] == [1, 1, 1, 1]
    assert result["precision"] == result["recall"] == 0.5
    assert result["warnings_per_100"] == 80
    assert result["warning_sentences_per_100"] == 60
    assert result["uncertain_excluded"] == 1


def test_document_leakage_rejected(tmp_path):
    scan = {
        "revision": "v1",
        "sentences": [
            {"id": str(i), "document": "same.txt", "text": text}
            for i, text in enumerate(["Go.", "Stop."])
        ],
    }
    labels = {
        "source_revision": "v1",
        "sentences": [
            {"id": "0", "split": "development", "label": "keep"},
            {"id": "1", "split": "held_out", "label": "keep"},
        ],
    }
    for name, data in (("scan", scan), ("labels", labels)):
        (tmp_path / f"{name}.json").write_text(json.dumps(data))
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--scan",
            str(tmp_path / "scan.json"),
            "--labels",
            str(tmp_path / "labels.json"),
            "--output",
            str(tmp_path / "out.json"),
            "--candidate-config",
            str(tmp_path / "config.json"),
        ],
        capture_output=True,
        check=False,
    )
    assert proc.returncode != 0
    assert b"document leakage" in proc.stderr
    assert not (tmp_path / "out.json").exists()


def test_no_predictions_means_undefined_precision():
    result = evaluation.score([{"id": "x", "label": "revise"}], lambda row: [])
    assert result["precision"] is None
    assert result["recall"] == 0


def test_tuning_uses_new_rules_when_available_and_accepts_historical_scans():
    metrics = dict.fromkeys(Config().thresholds(), 0)
    metrics["modifier_chain"] = 4
    current = {"id": "a", "label": "revise", "word_count": 15, "metrics": metrics}
    config, _ = evaluation.tune([current])
    assert evaluation.triggered(current, config) == ["modifier_chain"]
    original = {**current, "metrics": dict.fromkeys(evaluation.GRID, 0)}
    old_config, _ = evaluation.tune([original])
    assert old_config.keys() == evaluation.GRID.keys()
    with pytest.raises(ValueError, match="inconsistent"):
        evaluation.reference_thresholds([original, current])


def test_backtest_counts_sentences_once_and_reapplies_thresholds(tmp_path):
    scan = {
        "revision": "v1",
        "runtime_profile": "test",
        "sentences": [
            {
                "id": str(i),
                "document": "guide.md",
                "metrics": {**dict.fromkeys(Config().thresholds(), 0), **values},
            }
            for i, values in enumerate(
                [
                    {"complex_fragment": 16, "modifier_chain": 4, "subject_predicate_gap": None},
                    {"nested_clauses": 2, "modifier_distance": 8},
                    {"noun_stack": 4},
                    {"modifier_chain": 2},
                ]
            )
        ],
    }
    path = tmp_path / "scan.json"
    path.write_text(json.dumps(scan))
    output = tmp_path / "report.json"
    command = [sys.executable, str(SCRIPT.with_name("backtest.py")), str(path), str(output)]
    subprocess.run(command, check=True)
    result = json.loads(output.read_text())
    assert result["original_flagged_sentences"] == 2
    assert result["extended_flagged_sentences"] == 3
    assert result["newly_flagged_by_document"] == {"guide.md": 1}
    assert result["newly_flagged_ids"] == ["0"]
    assert result["newly_flagged_by_rule"]["modifier_distance"] == 0
    assert sum(result["newly_flagged_by_rule"].values()) == 2
    config = tmp_path / "high.json"
    config.write_text('{"nested_clauses": 3}')
    subprocess.run([*command, "--config", str(config)], check=True)
    assert json.loads(output.read_text())["newly_flagged_ids"] == ["0", "1"]
