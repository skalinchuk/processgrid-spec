"""The portable regular-expression subset: what it accepts, and that it is portable.

The differential test runs every pattern of a table against a set of awkward inputs in
two ways: the Python translation with `re.search`, and the ECMA-262 translation in
Node.js with the `u` flag. The two must agree, and must agree with the meaning the profile
gives. It also records where the patterns, compiled natively without translation, differ
between the two engines: that is the evidence for the translation rules.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

import regex_subset
from shapes import HERE

TS = HERE / "ts"
# The patterns that the expression spike must treat alike: one subset for both profiles.
SHARED = yaml.safe_load((HERE.parent / "regex-subset-cases.yaml").read_text(encoding="utf-8"))

ACCEPTED = [
    "",
    "abc",
    "^[a-z][a-z0-9-]*$",
    "^(?:[0-9]{3})?-[A-Z]{2,}$",
    "a|b|",
    "()*",
    r"^\d+(\.\d+)?$",
    r"\w\W\s\S\D",
    r"[\d\w\s]",
    r"[\-a]",
    r"[a-]",
    r"[-a]",
    r"[^\]\\]",
    r"\x41é",
    r"\/\.\*",
    "a+?b*?c??d{2}?",
    "[.*+?(){}|$]",
    "é+",
    "😀",
    "^.$",
    r"^$|^(?:[0-9a-zA-Z+/]{4})*(?:(?:[0-9a-zA-Z+/]{2}==)|(?:[0-9a-zA-Z+/]{3}=))?$",
]

REJECTED = {
    r"\p{L}": "Unicode property",
    r"\P{L}": "Unicode property",
    "(?=a)": "lookaround",
    "(?!a)": "lookaround",
    "(?<=a)b": "lookaround",
    "(?<!a)b": "lookaround",
    "(?<n>a)": "named groups",
    "(?P<n>a)": "named groups",
    "(?i)a": "inline flags",
    r"(a)\1": "backreferences",
    r"\k<n>": "named backreferences",
    r"\bword": "word boundaries",
    r"\Aa": "specific to Python",
    r"a\Z": "specific to Python",
    r"\0": "octal",
    r"\cA": "control escapes",
    r"\q": "not an escape",
    r"\-": "not an escape",
    "x{,3}": "followed by a number",
    "x{3": "unterminated",
    "a{2,1}": "out of order",
    "{": "must be escaped",
    "}": "must be escaped",
    "]": "must be escaped",
    "*a": "nothing to repeat",
    "a**": "cannot follow a quantifier",
    "a*+": "cannot follow a quantifier",
    "^*": "anchor cannot be repeated",
    "(a": "missing ')'",
    "a)": "unbalanced",
    "[]": "empty character class",
    "[]a]": "empty character class",
    "[a": "missing ']'",
    "[[a]]": "'[' must be escaped",
    "[a&&b]": "set operations",
    "[a-z-0]": "'-' must be first or last",
    r"[\d-z]": "between two single characters",
    "[а-я]": "ASCII",
    "[z-a]": "out of order",
    r"[\S]": "not allowed inside a character class",
    r"\ud800": "surrogate",
    "\\": "ends with a backslash",
}


@pytest.mark.parametrize("pattern", ACCEPTED)
def test_accepted(pattern: str) -> None:
    assert regex_subset.check(pattern) is None
    re.compile(regex_subset.to_python(pattern))


@pytest.mark.parametrize(("pattern", "reason"), REJECTED.items())
def test_rejected(pattern: str, reason: str) -> None:
    message = regex_subset.check(pattern)
    assert message is not None
    assert reason in message


@pytest.mark.parametrize("pattern", SHARED["accepted"])
def test_shared_accepted(pattern: str) -> None:
    assert regex_subset.check(pattern) is None


@pytest.mark.parametrize("pattern", SHARED["rejected"])
def test_shared_rejected(pattern: str) -> None:
    assert regex_subset.check(pattern) is not None


@pytest.mark.parametrize(
    "case", SHARED["meaning"], ids=[f"{c['pattern']}-{c['text']!a}" for c in SHARED["meaning"]]
)
def test_shared_meaning(case: dict[str, str | bool]) -> None:
    pattern, text = str(case["pattern"]), str(case["text"])
    assert (re.search(regex_subset.to_python(pattern), text) is not None) is case["matches"]


def test_shared_list_is_large_enough() -> None:
    assert len(SHARED["accepted"]) + len(SHARED["rejected"]) >= 30
    assert set(SHARED["accepted"]).isdisjoint(SHARED["rejected"])


INPUTS = [
    "",
    "a",
    "abc",
    "abc\n",
    "a\nb",
    "a\rb",
    "a b",
    "a\u0085b",
    "123",
    "١٢٣",  # Arabic-Indic digits
    "é",
    "😀",
    "x😀y",
    "a b",
    "a b",  # no-break space
    "a\x1cb",  # information separator: whitespace for Python's str.isspace
    "a﻿b",  # BOM: whitespace for ECMA-262
    "Ünïcödé",
    "ß",
    "-",
    "x" * 5,
]

DIFFERENTIAL = [
    "^abc$",
    "abc$",
    "^a.b$",
    "^.$",
    r"^\d+$",
    r"\d",
    r"^\w+$",
    r"\s",
    r"^a\sb$",
    r"^\S+$",
    r"^[\s]+$",
    r"^[^a]$",
    "^x{2,4}$",
    "^(a|ab)(c|bcd)$",
    "^[a-z]+$",
    "é",
    "^😀$",
    "^.{1,3}$",
    "^$",
]


def _node(entries: list[dict[str, object]]) -> list[list[bool | str]]:
    node = shutil.which("node")
    assert node is not None, "Node.js is needed for the differential test"
    result = subprocess.run(
        [node, "src/regex-check.ts"],
        input=json.dumps(entries),
        capture_output=True,
        text=True,
        cwd=TS,
        check=True,
    )
    return json.loads(result.stdout)  # type: ignore[no-any-return]


def test_translations_agree_with_each_other() -> None:
    entries: list[dict[str, object]] = [
        {"pattern": regex_subset.to_ecma(p), "flags": "u", "inputs": INPUTS} for p in DIFFERENTIAL
    ]
    ecma = _node(entries)
    for pattern, outcomes in zip(DIFFERENTIAL, ecma, strict=True):
        python = re.compile(regex_subset.to_python(pattern))
        for text, outcome in zip(INPUTS, outcomes, strict=True):
            assert outcome == (python.search(text) is not None), (pattern, text)


def test_meaning_of_the_translations() -> None:
    def matches(pattern: str, text: str) -> bool:
        return re.search(regex_subset.to_python(pattern), text) is not None

    assert not matches("^abc$", "abc\n")  # $ is the end of the input
    assert not matches("^a.b$", "a\rb")  # . does not match line terminators
    assert not matches("^a.b$", "a b")
    assert matches("^a.b$", "a\u0085b")
    assert matches("^.$", "😀")  # one code point
    assert not matches(r"^\d+$", "١٢٣")  # \d is ASCII
    assert not matches(r"^\w+$", "é")  # \w is ASCII
    assert not matches(r"\s", "a b")  # \s is ASCII
    assert not matches(r"\s", "a﻿b")
    assert not matches(r"\s", "a\x1cb")
    assert matches(r"\s", "a\x0bb")


def _native_divergences() -> list[tuple[str, str]]:
    """Pattern and input pairs on which native Python re and native ECMA-262 (u) differ."""
    entries: list[dict[str, object]] = [
        {"pattern": p, "flags": "u", "inputs": INPUTS} for p in DIFFERENTIAL
    ]
    ecma = _node(entries)
    found: list[tuple[str, str]] = []
    for pattern, outcomes in zip(DIFFERENTIAL, ecma, strict=True):
        python = re.compile(pattern)
        for text, outcome in zip(INPUTS, outcomes, strict=True):
            if outcome != (python.search(text) is not None):
                found.append((pattern, text))
    return found


def test_native_engines_differ_where_the_profile_says() -> None:
    divergent = set(_native_divergences())
    # Each translation rule of the profile exists because of one of these.
    assert ("^abc$", "abc\n") in divergent  # $ before a final newline in Python
    assert ("^a.b$", "a\rb") in divergent  # . and \r
    assert ("^a.b$", "a b") in divergent  # . and U+2028
    assert (r"^\d+$", "١٢٣") in divergent  # Unicode digits in Python
    assert (r"^\w+$", "Ünïcödé") in divergent  # Unicode word characters in Python
    assert (r"\s", "a﻿b") in divergent  # BOM is whitespace in ECMA-262
    assert (r"\s", "a\x1cb") in divergent  # U+001C is whitespace in Python
    # Without the u flag ECMA-262 would also see 😀 as two characters; with it, both agree.
    assert ("^.$", "😀") not in divergent


def test_meta_schema_token_pattern_is_itself_portable() -> None:
    meta = json.loads(
        (HERE.parent.parent / "profiles" / "json-schema-profile.schema.json").read_text(
            encoding="utf-8"
        )
    )
    for pattern in (
        meta["$defs"]["portablePattern"]["pattern"],
        meta["$defs"]["reference"]["properties"]["$ref"]["pattern"],
        meta["properties"]["$defs"]["propertyNames"]["pattern"],
    ):
        assert regex_subset.check(pattern) is None, pattern


def test_ts_project_exists() -> None:
    assert Path(TS / "src" / "regex-check.ts").is_file()
