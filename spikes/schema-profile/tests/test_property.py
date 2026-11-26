"""Property test: sampled instances of the source never contradict a true verdict."""

from __future__ import annotations

import itertools
import json
from typing import cast

import pytest

from assignable import finite_values, literal_values
from evidence import SAMPLES, counterexample, sample
from pairs import Pair, load_pairs
from profile_lint import as_schema, declared_types

PAIRS = load_pairs()
CHECKED = [p for p in PAIRS if p.expected or p.conservative]
FALSE = [p for p in PAIRS if not p.expected and not p.conservative]


def _all_values(schema: object) -> list[object] | None:
    """Every instance of a source with few instances, or None."""
    node = as_schema(schema)
    if node is None:
        return None
    values = literal_values(node)
    if values is not None:
        return values
    types = declared_types(node) or []
    found: list[object] = []
    for name in types:
        part: list[object] | None
        if name == "array":
            part = _finite_array(node)
        elif name == "object":
            closed = node.get("additionalProperties") is False
            part = [{}] if closed and not node.get("properties") else None
        elif name == "number" and "minimum" in node and node.get("minimum") == node.get("maximum"):
            part = [node["minimum"]]
        else:
            part = finite_values(node, name)
        if part is None:
            return None
        found += part
    return found


def _finite_array(node: dict[str, object]) -> list[object] | None:
    """The instances of a tuple of fixed length whose items have few instances."""
    if node.get("maxItems") == 0:
        return [[]]
    prefix = node.get("prefixItems")
    if node.get("items") is not False or not isinstance(prefix, list):
        return None
    if node.get("minItems") != len(cast("list[object]", prefix)):
        return None
    options = [_all_values(item) for item in cast("list[object]", prefix)]
    if any(o is None for o in options):
        return None
    return [list(c) for c in itertools.product(*cast("list[list[object]]", options))]


@pytest.mark.parametrize("pair", CHECKED, ids=[p.id for p in CHECKED])
def test_no_sampled_instance_is_rejected(pair: Pair) -> None:
    result = sample(pair)
    assert result.rejected == [], json.dumps(result.rejected[:3], default=str)
    if result.drawn < SAMPLES:
        # Hypothesis stops early only when it has drawn every instance there is.
        values = _all_values(pair.source)
        assert values is not None, result.drawn
        assert result.distinct == len(values)


@pytest.mark.parametrize("pair", FALSE, ids=[p.id for p in FALSE])
def test_false_verdict_has_a_counterexample(pair: Pair) -> None:
    found, _instance = counterexample(pair)
    assert found
