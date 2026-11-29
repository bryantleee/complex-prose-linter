import importlib.util
import json
import subprocess
import sys
from pathlib import Path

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
