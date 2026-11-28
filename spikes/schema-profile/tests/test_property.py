"""Property test: sampled instances of the source never contradict a true verdict."""

from __future__ import annotations

import json

import pytest

from evidence import SAMPLES, all_values, counterexample, sample
from pairs import Pair, load_pairs

PAIRS = load_pairs()
CHECKED = [p for p in PAIRS if p.expected or p.conservative]
FALSE = [p for p in PAIRS if not p.expected and not p.conservative]


@pytest.mark.parametrize("pair", CHECKED, ids=[p.id for p in CHECKED])
def test_no_sampled_instance_is_rejected(pair: Pair) -> None:
    result = sample(pair)
    assert result.rejected == [], json.dumps(result.rejected[:3], default=str)
    if result.drawn < SAMPLES:
        # Hypothesis stops early only when it has drawn every instance there is.
        values = all_values(pair.source)
        assert values is not None, result.drawn
        assert result.distinct == len(values)


@pytest.mark.parametrize("pair", FALSE, ids=[p.id for p in FALSE])
def test_false_verdict_has_a_counterexample(pair: Pair) -> None:
    found, _instance = counterexample(pair)
    assert found
