import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location(
    "comment_scan", Path(__file__).parents[1] / "tools" / "comment_scan.py"
)
comments = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comments)


def test_comment_markers_in_strings_are_not_prose():
    source = (
        'String url = "https://example.com/* not prose */";\n'
        'String block = """\n// still a string\n""";\n'
        "/** Returns {@code {subject}}, or {@link World#name a name}.\n"
        " * Keeps <b>the label</b>.\n * @return label\n */\n"
        "// Real comment.\n"
    )
    assert list(comments.comments(source)) == [
        ("Returns {subject}, or a name.\nKeeps the label.", [5, 8]),
        ("Real comment.", [9, 9]),
    ]


def test_unclosed_javadoc_tag_is_preserved():
    assert comments.inline_tags("Read {@code value") == "Read {@code value"


def test_multiline_inline_code_and_generic_type():
    assert comments.inline_tags("Use {@code\n Actor<T>}.") == "Use Actor<T>."


def test_c_header_glob_excludes_generated_files(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "manual.h").write_text('#define URL "https://host"\n/* First\n * line. */')
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "auto.h").write_text("/* Generated. */")
    output = tmp_path / "scan.json"
    monkeypatch.setattr(
        sys,
        "argv",
        ["scan", str(tmp_path), str(output), "--include", "**/*.h", "--exclude", "generated/*"],
    )
    monkeypatch.setattr(comments.subprocess, "check_output", lambda *args, **kwargs: "revision")
    monkeypatch.setattr(comments, "StanzaParser", lambda: SimpleNamespace(runtime_profile="test"))
    monkeypatch.setattr(comments, "analyze", lambda text, parser: {"sentences": [{"text": text}]})
    comments.main()
    result = json.loads(output.read_text())
    assert result["candidate_comments"] == 1
    (row,) = result["sentences"]
    assert row["document"] == "src/manual.h"
    assert row["text"] == "First\nline."
    assert row["source_lines"] == [2, 3]
