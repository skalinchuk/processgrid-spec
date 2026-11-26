"""The pattern of `matches`: the portable subset of the type profile, and its meaning.

The cases are shared with the schema-profile spike, whose tests read the same file, so that
the two spikes accept and reject the same patterns and give them the same meaning.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from expressions.cel import api
from expressions.cel.checker import pattern_problem
from expressions.cel.evaluator import portable_regex
from expressions.tests.fixtures import SCHEMAS

CASES = Path(__file__).resolve().parents[2] / "regex-subset-cases.yaml"
SHARED: dict[str, Any] = yaml.safe_load(CASES.read_text(encoding="utf-8"))


@pytest.mark.parametrize("pattern", SHARED["accepted"])
def test_shared_accepted(pattern: str) -> None:
    assert pattern_problem(pattern) is None


@pytest.mark.parametrize("pattern", SHARED["rejected"])
def test_shared_rejected(pattern: str) -> None:
    assert pattern_problem(pattern) is not None


@pytest.mark.parametrize(
    "case", SHARED["meaning"], ids=[f"{c['pattern']}-{c['text']!a}" for c in SHARED["meaning"]]
)
def test_shared_meaning(case: dict[str, Any]) -> None:
    pattern, text = str(case["pattern"]), str(case["text"])
    assert (portable_regex(pattern).search(text) is not None) is case["matches"]


def test_shared_list_is_large_enough() -> None:
    assert len(SHARED["accepted"]) + len(SHARED["rejected"]) >= 30
    assert set(SHARED["accepted"]).isdisjoint(SHARED["rejected"])


def test_a_pattern_outside_the_subset_is_reported_with_its_reason() -> None:
    result = api.check("input.id.matches('x{,3}')", SCHEMAS)
    assert [d.code for d in result.diagnostics] == ["PGX212"]
    assert "followed by a number" in result.diagnostics[0].message
