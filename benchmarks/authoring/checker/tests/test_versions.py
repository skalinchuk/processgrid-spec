"""Versions and ranges."""

from __future__ import annotations

import pytest

from authoring_checker.versions import parse_range, parse_version, split_reference

CASES = [
    ("^1.2", "1.2.0", True),
    ("^1.2", "1.9.9", True),
    ("^1.2", "2.0.0", False),
    ("^1.2", "1.3.0-beta.1", False),
    ("^0.3.1", "0.3.5", True),
    ("^0.3.1", "0.4.0", False),
    ("^0.0.3", "0.0.4", False),
    ("^0", "0.9.0", True),
    ("^0.0", "0.1.0", False),
    ("^2.0.0-rc.1", "2.0.0-rc.2", True),
    ("~1", "1.9.0", True),
    ("~1.2", "1.3.0", False),
    ("~1.2.3", "1.2.9", True),
    ("1.4.0", "1.4.0", True),
    ("=1.4.0", "1.4.1", False),
    ("=1", "1.5.0", True),
    ("=1.2", "1.3.0", False),
    (">1.2.3", "1.2.4", True),
    (">1.2.3", "1.2.3", False),
    (">1.2", "1.2.9", False),
    (">1.2", "1.3.0", True),
    ("<=1.2.3", "1.2.3", True),
    ("<=1", "1.9.9", True),
    ("<=1", "2.0.0", False),
    (">=2.0.0-rc.1 <2.0.0", "2.0.0-rc.2", True),
    (">=2.1.0 <3", "2.5.0", True),
    ("<2", "2.0.0", False),
    ("1.2.3-alpha", "1.2.3-alpha", True),
    (">1.2.3-alpha", "1.2.3-alpha.1", True),
    ("<=1.2.3-alpha", "1.2.3-alpha", True),
]


@pytest.mark.parametrize(("text", "version", "admitted"), CASES)
def test_ranges(text: str, version: str, admitted: bool) -> None:
    found = parse_range(text)
    parsed = parse_version(version)
    assert found is not None and parsed is not None
    assert found.admits(parsed) is admitted


def test_order_of_pre_releases() -> None:
    order = [
        "1.0.0-alpha",
        "1.0.0-alpha.1",
        "1.0.0-alpha.beta",
        "1.0.0-beta.2",
        "1.0.0-beta.11",
        "1.0.0",
    ]
    keys = [parse_version(v) for v in order]
    assert all(k is not None for k in keys)
    assert sorted(order, key=lambda v: parse_version(v).key()) == order  # type: ignore[union-attr]


def test_what_is_not_a_version_or_range() -> None:
    assert parse_version("1.4") is None
    assert parse_range("1.2") is None
    assert parse_range("^x") is None
    assert parse_range(">=2.0.0 <1.0.0").empty  # type: ignore[union-attr]
    assert not parse_range("^1").empty  # type: ignore[union-attr]
    assert split_reference("name") is None
    assert split_reference("name@^1") == ("name", "^1")


@pytest.mark.parametrize(
    ("text", "empty"),
    [
        (">=2.0.0 <1.0.0", True),
        # No version without a pre-release lies between, and the range names no pre-release.
        (">1.0.0 <1.0.1", True),
        ("<0.0.0", True),
        (">=1.0.0 <1.0.0", True),
        ("<=1.0.0 >1.0.0", True),
        (">1.0.0 <1.0.2", False),
        (">=1.0.0 <1.0.1", False),
        ("<0.0.1", False),
        ("<0.0.0-alpha", False),
        (">=1.0.1-rc.1 <1.0.1", False),
        (">1.0.0-rc.1 <1.0.0-rc.2", False),
        (">=1.0.0-rc.2 <1.0.0-rc.1", True),
        (">=1.0.0-rc.1 <1.0.0", False),
        ("^1", False),
        ("<1.0.0", False),
    ],
)
def test_a_range_is_empty_when_no_admissible_version_lies_in_it(text: str, empty: bool) -> None:
    found = parse_range(text)
    assert found is not None
    assert found.empty is empty
