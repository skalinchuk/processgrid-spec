"""Versions and version ranges, by the rules of docs/manifests/common.md."""

import pytest

from pgspec.versions import parse_version, satisfies


@pytest.mark.parametrize(
    ("version", "version_range", "expected"),
    [
        ("1.4.0", "1.4.0", True),
        ("1.4.0+build.7", "=1.4.0", True),
        ("1.4.1", "1.4.0", False),
        ("1.9.0", "=1", True),
        ("2.0.0", "=1", False),
        ("1.2.9", "=1.2", True),
        ("1.3.0", "=1.2", False),
        ("1.9.9", "^1.2", True),
        ("2.0.0", "^1.2", False),
        ("1.1.9", "^1.2", False),
        ("0.3.5", "^0.3.1", True),
        ("0.4.0", "^0.3.1", False),
        ("0.0.3", "^0.0.3", True),
        ("0.0.4", "^0.0.3", False),
        ("0.9.0", "^0", True),
        ("1.0.0", "^0", False),
        ("0.0.9", "^0.0", True),
        ("0.1.0", "^0.0", False),
        ("1.9.0", "~1", True),
        ("1.2.5", "~1.2", True),
        ("1.3.0", "~1.2.3", False),
        ("1.2.2", "~1.2.3", False),
        ("2.0.0", ">1", True),
        ("1.9.0", ">1", False),
        ("1.3.0", ">1.2", True),
        ("1.2.4", ">1.2.3", True),
        ("1.9.9", "<=1", True),
        ("2.0.0", "<=1", False),
        ("1.2.3", "<=1.2.3", True),
        ("2.5.0", ">=2.1.0 <3", True),
        ("3.0.0", ">=2.1.0 <3", False),
        ("1.3.0-beta.1", "^1.2", False),
        ("2.0.0-rc.2", ">=2.0.0-rc.1 <2.0.0", True),
        ("2.0.0-rc.1", "^2.0.0-rc.1", True),
        ("2.0.0-rc.1", "^2.0.0-rc.2", False),
        ("2.0.0-rc.10", ">2.0.0-rc.9", True),
        ("2.0.0-alpha", ">=2.0.0-1 <2.0.0", True),
        ("1.0.0", "^x", False),
    ],
)
def test_a_version_satisfies_a_range_as_the_chapter_says(
    version: str, version_range: str, expected: bool
) -> None:
    parsed = parse_version(version)
    assert parsed is not None
    assert satisfies(parsed, version_range) is expected


@pytest.mark.parametrize("text", ["1.4", "v1.4.0", "01.4.0", "1.4.0-"])
def test_a_string_that_is_not_a_version_does_not_parse(text: str) -> None:
    assert parse_version(text) is None
