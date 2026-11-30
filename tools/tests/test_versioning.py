"""The worked examples of the digest rule in docs/versioning.md, recomputed from the chapter.

The chapter marks each input and each result of its worked examples with an HTML comment
directly before a fenced code block. This test reads the inputs, applies the digest rule
independently of the chapter's results, and compares, so that the chapter cannot drift.
"""

import hashlib
import json
import re
from decimal import Decimal
from pathlib import PurePosixPath

import pytest

from pgspec.documents import JsonValue, load_yaml

from .conftest import REPOSITORY_ROOT

CHAPTER = REPOSITORY_ROOT / "docs" / "versioning.md"
EXAMPLES = (1, 2, 3)
# A marker and the fenced block that follows it: <!-- digest-example-1 manifest -->.
BLOCK = re.compile(
    r"<!-- digest-example-(?P<example>[0-9]+) (?P<part>[a-z-]+)(?: (?P<path>\S+))? -->\n"
    r"```[a-z]*\n(?P<body>.*?)```",
    re.DOTALL,
)


def blocks() -> dict[tuple[int, str], tuple[str | None, str]]:
    """Return every marked block of the chapter by example and part, with its path.

    A part that has a path, a file of the example, is keyed as `file <path>`, so that an
    example can show several files.
    """
    found: dict[tuple[int, str], tuple[str | None, str]] = {}
    for match in BLOCK.finditer(CHAPTER.read_text(encoding="utf-8")):
        part = match["part"] if match["path"] is None else f"{match['part']} {match['path']}"
        key = (int(match["example"]), part)
        assert key not in found, f"the chapter marks {key} twice"
        found[key] = (match["path"], match["body"])
    return found


def canonical_number(value: int | Decimal) -> str:
    """Serialise a number as RFC 8785 does, after checking that it survives the round trip."""
    exact = Decimal(value)
    nearest = float(exact)
    shortest = Decimal(repr(nearest))
    assert shortest == exact, f"{value} has no exact canonical form"
    if nearest == 0:
        return "0"
    sign = "-" if nearest < 0 else ""
    normal = abs(shortest).normalize()
    _, digit_tuple, exponent = normal.as_tuple()
    assert isinstance(exponent, int)
    digits = "".join(str(digit) for digit in digit_tuple)
    count = len(digits)
    point = count + exponent
    if count <= point <= 21:
        text = digits + "0" * (point - count)
    elif 0 < point <= 21:
        text = digits[:point] + "." + digits[point:]
    elif -6 < point <= 0:
        text = "0." + "0" * -point + digits
    else:
        mantissa = digits[0] + ("." + digits[1:] if count > 1 else "")
        power = point - 1
        text = f"{mantissa}e{'+' if power > 0 else '-'}{abs(power)}"
    return sign + text


def canonical(value: JsonValue) -> str:
    """Serialise JSON data by RFC 8785: sorted keys, no whitespace, minimal escapes."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | Decimal):
        return canonical_number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(canonical(item) for item in value) + "]"
    members = sorted(value.items(), key=lambda member: member[0].encode("utf-16-be"))
    return "{" + ",".join(f"{canonical(key)}:{canonical(item)}" for key, item in members) + "}"


def sha256(data: bytes) -> str:
    """Return the digest of bytes in the form `sha256:<hex>`."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def referenced_files(value: JsonValue) -> set[str]:
    """Return the paths of the files that the manifest refers to, as they are written."""
    found: set[str] = set()
    if isinstance(value, list):
        for item in value:
            found |= referenced_files(item)
    elif isinstance(value, dict):
        file = value.get("file")
        # A file reference has the one member `file`; the `source` of a code skill has
        # `include` beside it, whose entries are file references in turn.
        if isinstance(file, str) and set(value) <= {"file", "include"}:
            found.add(file)
        reference = value.get("$ref")
        if isinstance(reference, str) and not reference.startswith("#"):
            found.add(reference.split("#", 1)[0])
        for item in value.values():
            found |= referenced_files(item)
    return found


def test_the_chapter_marks_every_part_of_both_examples() -> None:
    parts = set(blocks())
    for example in EXAMPLES:
        assert {(example, "manifest"), (example, "canonical"), (example, "digest")} <= parts
    assert any(example == 2 and part.startswith("file ") for example, part in parts)
    assert (2, "file-digest") in parts


@pytest.mark.parametrize("example", EXAMPLES)
def test_a_worked_example_gives_the_digest_the_chapter_shows(example: int) -> None:
    marked = blocks()
    manifest = load_yaml(marked[(example, "manifest")][1])
    contents = {
        path: body.encode("utf-8")
        for (number, part), (path, body) in marked.items()
        if number == example and part.startswith("file ") and path is not None
    }
    files: dict[str, JsonValue] = {}
    for path in sorted(referenced_files(manifest)):
        assert path in contents, f"example {example} refers to {path} but does not show it"
        files[str(PurePosixPath(path))] = sha256(contents[path])
    if (example, "file-digest") in marked:
        shown = marked[(example, "file-digest")][1].strip()
        assert shown in files.values()
    document: JsonValue = {"manifest": manifest, "files": files}
    text = canonical(document)
    assert text == marked[(example, "canonical")][1].strip()
    assert sha256(text.encode("utf-8")) == marked[(example, "digest")][1].strip()


def manifest_digest(manifest: JsonValue, contents: dict[str, bytes]) -> str:
    """Return the digest of ``manifest`` by the rule, with the bytes of the files it names."""
    files: dict[str, JsonValue] = {
        path: sha256(contents[path]) for path in sorted(referenced_files(manifest))
    }
    return sha256(canonical({"manifest": manifest, "files": files}).encode("utf-8"))


def example_three() -> tuple[JsonValue, dict[str, bytes]]:
    """Return the code skill of the third worked example with the bytes of its files."""
    marked = blocks()
    contents = {
        path: body.encode("utf-8")
        for (number, part), (path, body) in marked.items()
        if number == 3 and part.startswith("file ") and path is not None
    }
    return load_yaml(marked[(3, "manifest")][1]), contents


def test_every_file_of_the_source_of_a_code_skill_enters_its_digest() -> None:
    manifest, _ = example_three()
    assert referenced_files(manifest) == {"../src/bench/tare.py", "../src/bench/units.py"}


@pytest.mark.parametrize("path", ["../src/bench/tare.py", "../src/bench/units.py"])
def test_changing_only_the_bytes_of_the_code_changes_the_digest(path: str) -> None:
    manifest, contents = example_three()
    before = manifest_digest(manifest, contents)
    changed = {**contents, path: contents[path].replace(b'"g"', b'"kg"').replace(b"zero", b"tare")}
    assert changed[path] != contents[path]
    assert manifest_digest(manifest, changed) != before


def test_changing_only_the_digest_of_the_artifact_changes_the_digest() -> None:
    manifest, _ = example_three()
    assert isinstance(manifest, dict)
    spec = manifest["spec"]
    assert isinstance(spec, dict)

    def with_artifact(digit: str) -> JsonValue:
        implementation: JsonValue = {
            "kind": "code",
            "runtime": "python",
            "function": "tare",
            "artifact": {
                "digest": "sha256:" + digit * 64,
                "name": "lab-bench",
                "version": "1.0.0",
                "module": "bench.tare",
            },
        }
        return {**manifest, "spec": {**spec, "implementation": implementation}}

    first, second = with_artifact("a"), with_artifact("b")
    assert referenced_files(first) == set()
    assert manifest_digest(first, {}) != manifest_digest(second, {})


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (Decimal("0.50"), "0.5"),
        (Decimal("1.0"), "1"),
        (Decimal("1e2"), "100"),
        (Decimal("1e21"), "1e+21"),
        (Decimal("0.000001"), "0.000001"),
        (Decimal("1e-7"), "1e-7"),
        (Decimal("-2.5e-8"), "-2.5e-8"),
        (Decimal("123.456"), "123.456"),
        (0, "0"),
        (-17, "-17"),
    ],
)
def test_numbers_are_serialised_as_rfc_8785_requires(value: int | Decimal, text: str) -> None:
    assert canonical_number(value) == text


def test_a_number_that_does_not_survive_the_round_trip_has_no_canonical_form() -> None:
    with pytest.raises(AssertionError):
        canonical_number(9007199254740993)


def test_keys_are_sorted_by_utf_16_code_units() -> None:
    # U+FF61 sorts before U+1F600 by code point, but after it by UTF-16 code unit.
    assert canonical({"\U0001f600": 1, "｡": 2, "a": 3}) == '{"a":3,"\U0001f600":1,"｡":2}'


def test_strings_escape_only_what_rfc_8785_escapes() -> None:
    assert canonical('a"b\\c\n\u0001\u007f/é') == '"a\\"b\\\\c\\n\\u0001\u007f/é"'
