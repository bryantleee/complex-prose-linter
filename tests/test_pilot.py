import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "pilot_scan", Path(__file__).parents[1] / "tools" / "pilot_scan.py"
)
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)


def test_extracts_only_prose_with_block_locations():
    source = (
        "# Heading\n\nA **plain** [link](https://example.com) and `call()`.\n\n"
        "- First item.\n- Second item.\n\n```c\ncode();\n```\n\n"
        "| A | B |\n|---|---|\n| X | Y |\n"
    )
    assert list(pilot.blocks(source)) == [
        ("A plain link and call().", [3, 3]),
        ("First item.", [5, 5]),
        ("Second item.", [6, 6]),
    ]
