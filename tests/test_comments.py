import importlib.util
from pathlib import Path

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
