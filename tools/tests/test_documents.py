"""Loading JSON and YAML into the JSON data model."""

from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from pgspec.documents import (
    DocumentError,
    JsonValue,
    json_equal,
    load_document,
    load_json,
    load_yaml,
    nodes_to_value,
    pointer_of,
    raw_to_value,
    whole_number,
)
from pgspec.findings import Code

from .conftest import Repo


def test_json_loads_plain_data() -> None:
    assert load_json('{"a": [1, 2.5, "x", true, null], "b": {}}') == {
        "a": [1, 2.5, "x", True, None],
        "b": {},
    }


def test_json_duplicate_key_reports_the_object_pointer() -> None:
    with pytest.raises(DocumentError) as caught:
        load_json('{"a": {"b/c": [{"k": 1, "k": 2}]}}')
    assert caught.value.code is Code.DUPLICATE_KEY
    assert caught.value.pointer == "/a/b~1c/0"


def test_json_syntax_error_reports_the_line() -> None:
    with pytest.raises(DocumentError) as caught:
        load_json('{\n  "a": 1,\n  oops\n}')
    assert caught.value.code is Code.JSON_SYNTAX
    assert caught.value.line == 3


@pytest.mark.parametrize("text", ["NaN", "[Infinity]", "-Infinity"])
def test_json_rejects_non_finite_constants(text: str) -> None:
    with pytest.raises(DocumentError) as caught:
        load_json(text)
    assert caught.value.code is Code.JSON_SYNTAX


def test_yaml_follows_the_1_2_core_schema() -> None:
    text = (
        "a: yes\nb: on\nc: true\nd: FALSE\ne: 010\nf: 0o17\ng: 0x1F\nh: 1.5e3\n"
        "i: ~\nj:\nk: 2024-01-01\nl: '1'\nm: -3\nn: .5\no: null\n"
    )
    assert load_yaml(text) == {
        "a": "yes",
        "b": "on",
        "c": True,
        "d": False,
        "e": 10,
        "f": 15,
        "g": 31,
        "h": 1500.0,
        "i": None,
        "j": None,
        "k": "2024-01-01",
        "l": "1",
        "m": -3,
        "n": 0.5,
        "o": None,
    }


@pytest.mark.parametrize(
    ("scalar", "value"),
    [
        ("true", True),
        ("True", True),
        ("TRUE", True),
        ("false", False),
        ("False", False),
        ("FALSE", False),
        ("tRUE", "tRUE"),
        ("fALSE", "fALSE"),
        ("yes", "yes"),
        ("Off", "Off"),
    ],
)
def test_yaml_plain_booleans_have_three_spellings_each(scalar: str, value: bool | str) -> None:
    loaded = load_yaml(f"a: {scalar}\n")
    assert loaded == {"a": value}
    assert isinstance(loaded, dict)
    assert type(loaded["a"]) is type(value)


def test_yaml_explicit_tags_of_the_core_schema_are_honoured() -> None:
    assert load_yaml("a: !!float 3\nb: !!str 4\nc: !!int 0x10\n") == {
        "a": 3.0,
        "b": "4",
        "c": 16,
    }


@pytest.mark.parametrize(
    ("scalar", "value"),
    [
        ("!!null", None),
        ("!!null ~", None),
        ("!!null null", None),
        ("!!null Null", None),
        ("!!null NULL", None),
        ("!!bool true", True),
        ("!!bool True", True),
        ("!!bool TRUE", True),
        ("!!bool false", False),
        ("!!bool False", False),
        ("!!bool FALSE", False),
        ("!!int 12", 12),
        ("!!int -3", -3),
        ("!!int +4", 4),
        ("!!int 0o17", 15),
        ("!!int 0x1F", 31),
        ("!!float 3", 3),
        ("!!float -2.", -2),
        ("!!float .5", 0.5),
        ("!!float 1.5e3", 1500),
        ("!!str ~", "~"),
        ("!!str true", "true"),
        ("!!str 12", "12"),
        ("!!str", ""),
    ],
)
def test_yaml_explicit_core_tag_accepts_the_forms_of_its_type(scalar: str, value: object) -> None:
    loaded = load_yaml(f"x: {scalar}\n")
    assert loaded == {"x": value}
    assert isinstance(loaded, dict)
    assert isinstance(loaded["x"], bool) is isinstance(value, bool)


@pytest.mark.parametrize(
    "scalar",
    [
        "!!null apple",
        "!!null 0",
        "!!null nULL",
        "!!null false",
        "!!bool yes",
        "!!bool tRuE",
        "!!bool 1",
        "!!bool",
        "!!int nope",
        "!!int 1.0",
        "!!int 1e3",
        "!!int 0b11",
        "!!int -0x1F",
        "!!int",
        "!!float 0x10",
        "!!float 0o17",
        "!!float abc",
        "!!float 1_000",
        "!!float .inf",
        "!!float",
    ],
)
def test_yaml_explicit_core_tag_rejects_any_other_form(scalar: str) -> None:
    with pytest.raises(DocumentError) as caught:
        load_yaml(f"a: 1\nx: {scalar}\n")
    assert caught.value.code is Code.NOT_JSON_DATA
    assert caught.value.line == 2


def test_yaml_empty_stream_is_null() -> None:
    assert load_yaml("") is None
    assert load_yaml("# only a comment\n") is None


def test_yaml_duplicate_key_reports_the_line() -> None:
    with pytest.raises(DocumentError) as caught:
        load_yaml("a: 1\nb:\n  c: 1\n  c: 2\n")
    assert caught.value.code is Code.DUPLICATE_KEY
    assert caught.value.line == 4


def test_yaml_syntax_error_reports_the_line() -> None:
    with pytest.raises(DocumentError) as caught:
        load_yaml("a: 1\nb: [1, 2\n")
    assert caught.value.code is Code.YAML_SYNTAX
    assert caught.value.line is not None


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("1: a\n", 1),
        ("a: 1\n? [x, y]\n: 2\n", 2),
        ("a: .inf\n", 1),
        ("a: .nan\n", 1),
        ("a: !custom 1\n", 1),
        ("a: !!set {x}\n", 1),
        ("a: !!int nope\n", 1),
        ("a: 1\n---\nb: 2\n", 3),
        ("a: &loop\n  - *loop\n", 1),
    ],
)
def test_yaml_rejects_what_json_cannot_hold(text: str, line: int) -> None:
    with pytest.raises(DocumentError) as caught:
        load_yaml(text)
    assert caught.value.code is Code.NOT_JSON_DATA
    assert caught.value.line == line


def test_yaml_alias_used_twice_is_expanded() -> None:
    assert load_yaml("a: &x {k: 1}\nb: *x\nc: [*x]\n") == {
        "a": {"k": 1},
        "b": {"k": 1},
        "c": [{"k": 1}],
    }


def test_yaml_merge_key_is_an_ordinary_key() -> None:
    assert load_yaml("a: &x {k: 1}\nb:\n  <<: *x\n") == {"a": {"k": 1}, "b": {"<<": {"k": 1}}}


def test_json_equality_is_equality_of_json_data() -> None:
    assert json_equal(load_json("1.0"), 1)
    assert json_equal(
        load_json('{"a": [1, {"b": null}], "c": 2.50}'),
        load_json('{"c": 25e-1, "a": [1.0, {"b": null}]}'),
    )
    assert json_equal("a", "a")
    assert not json_equal(True, 1)
    assert not json_equal(0, False)
    assert not json_equal("1", 1)
    assert not json_equal([1, 2], [2, 1])
    assert not json_equal([1], [1, 1])
    assert not json_equal({"a": 1}, {"a": 1, "b": 1})
    assert not json_equal({"a": 1}, {"a": 2})
    assert not json_equal([], {})
    assert not json_equal(None, [])


def test_pointer_escapes_tilde_and_slash() -> None:
    assert pointer_of([]) == ""
    assert pointer_of(["a/b", 0, "c~d"]) == "/a~1b/0/c~0d"


def test_load_document_picks_the_parser_by_suffix(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text("k: yes\n", encoding="utf-8")
    (tmp_path / "a.yml").write_text("- 1\n", encoding="utf-8")
    (tmp_path / "a.json").write_text('{"k": 1}\n', encoding="utf-8")
    assert load_document(tmp_path / "a.yaml") == {"k": "yes"}
    assert load_document(tmp_path / "a.yml") == [1]
    assert load_document(tmp_path / "a.json") == {"k": 1}


def test_load_document_rejects_bytes_that_are_not_utf8(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_bytes(b'{"k": "\xff"}')
    with pytest.raises(DocumentError) as caught:
        load_document(tmp_path / "a.json")
    assert caught.value.code is Code.UNREADABLE


def test_load_document_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(DocumentError) as caught:
        load_document(tmp_path / "absent.json")
    assert caught.value.code is Code.UNREADABLE


def test_nesting_too_deep_for_the_loader_is_a_finding_not_a_crash() -> None:
    nested: list[object] = []
    node = yaml.SequenceNode("tag:yaml.org,2002:seq", [], yaml.Mark("", 0, 0, 0, None, 0))
    innermost, innermost_node = nested, node
    for _ in range(20000):
        deeper: list[object] = []
        innermost.append(deeper)
        innermost = deeper
        deeper_node = yaml.SequenceNode("tag:yaml.org,2002:seq", [], node.start_mark)
        innermost_node.value.append(deeper_node)
        innermost_node = deeper_node
    with pytest.raises(DocumentError) as json_error:
        raw_to_value(cast("Any", nested))
    assert json_error.value.code is Code.JSON_SYNTAX
    with pytest.raises(DocumentError) as yaml_error:
        nodes_to_value([node])
    assert yaml_error.value.code is Code.YAML_SYNTAX


@pytest.mark.parametrize("depth", [600, 5000])
def test_deeply_nested_files_are_findings_not_crashes(repo: Repo, depth: int) -> None:
    repo.write("deep.json", "[" * depth + "]" * depth + "\n")
    repo.write("deep.yaml", "[" * depth + "]" * depth + "\n")
    repo.write("deep-block.yaml", "".join("  " * level + "a:\n" for level in range(depth)))
    findings = repo.codes()
    assert "deep.json: PGD002 invalid JSON: nested too deeply" in findings
    assert {line.split(" ")[1] for line in findings} <= {"PGD002", "PGD003"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (750, 750),
        (Decimal("750.0"), 750),
        (Decimal("7.5E+2"), 750),
        (0, 0),
        (Decimal("0.0"), 0),
        (Decimal("750.5"), None),
        (-1, None),
        (Decimal("-1.0"), None),
        (True, None),
        ("750", None),
        (None, None),
    ],
)
def test_a_whole_number_is_read_however_it_is_written(
    value: JsonValue, expected: int | None
) -> None:
    assert whole_number(value) == expected
