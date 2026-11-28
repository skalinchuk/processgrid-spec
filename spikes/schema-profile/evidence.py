"""Sampled evidence for the verdicts of the pair corpus.

For every pair, instances of the source are drawn with Hypothesis and validated against the
target with the profile's meaning (`instances.valid`):

- `sample(pair)` draws at least `SAMPLES` instances (or every instance, for a source with
  fewer) and returns how many it drew, how many of them were distinct, and those the
  target rejects. For a pair with verdict true, or a conservative pair, there must be none.
- `counterexample(pair)` searches for one instance of the source that the target rejects;
  Hypothesis shrinks it to a small one.

`python evidence.py` writes `pairs-report.md` with the numbers.
"""

from __future__ import annotations

import itertools
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from hypothesis import HealthCheck, Phase, find, given, settings
from hypothesis import strategies as st
from hypothesis.errors import NoSuchExample, Unsatisfiable

from assignable import finite_values, is_assignable, literal_values
from canonical import compact
from instances import Json, strategy, valid
from pairs import HERE, Pair, load_pairs
from profile_lint import as_schema, declared_types

SAMPLES = 200
PER_EXAMPLE = 10
SEARCH = 1000

QUIET = settings(
    database=None,
    derandomize=True,
    deadline=None,
    suppress_health_check=cast("list[HealthCheck]", list(HealthCheck)),
)


@dataclass(frozen=True)
class Sample:
    drawn: int
    distinct: int
    rejected: list[Json]


def sample(pair: Pair) -> Sample:
    """Draw instances of the source; return how many, and those the target rejects."""
    drawn: list[Json] = []
    rejected: list[Json] = []
    source = strategy(pair.source, pair.source)
    if source.is_empty:
        return Sample(0, 0, [])  # the source has no instance at all

    @settings(QUIET, max_examples=SAMPLES // PER_EXAMPLE + 5, phases=[Phase.generate])
    @given(st.lists(source, min_size=PER_EXAMPLE, max_size=PER_EXAMPLE))
    def run(batch: list[Json]) -> None:
        for instance in batch:
            if not valid(instance, pair.source, pair.source):
                msg = f"the generator produced an instance the source rejects: {instance!r}"
                raise AssertionError(msg)
            drawn.append(instance)
            if not valid(instance, pair.target, pair.target):
                rejected.append(instance)

    run()
    distinct = {compact(_sorted(i)) for i in drawn}
    return Sample(len(drawn), len(distinct), rejected)


def _sorted(value: object) -> object:
    """The value with the members of every object in key order, to compare instances."""
    if isinstance(value, dict):
        members = cast("dict[str, object]", value)
        return {k: _sorted(members[k]) for k in sorted(members)}
    if isinstance(value, list):
        return [_sorted(v) for v in cast("list[object]", value)]
    return value


def all_values(schema: object) -> list[object] | None:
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
    options = [all_values(item) for item in cast("list[object]", prefix)]
    if any(o is None for o in options):
        return None
    return [list(c) for c in itertools.product(*cast("list[list[object]]", options))]


def counterexample(pair: Pair) -> tuple[bool, Json]:
    """(found, instance): an instance of the source that the target rejects, if found."""
    source = strategy(pair.source, pair.source)
    try:
        found = find(
            source,
            lambda i: not valid(i, pair.target, pair.target),
            settings=settings(QUIET, max_examples=SEARCH),
        )
    except (NoSuchExample, Unsatisfiable):
        return False, None
    return True, found


def render() -> str:
    pairs = load_pairs()
    true_pairs = [p for p in pairs if p.expected]
    false_pairs = [p for p in pairs if not p.expected and not p.conservative]
    conservative = [p for p in pairs if p.conservative]
    rows: list[str] = []
    found_count = 0
    for pair in false_pairs:
        found, instance = counterexample(pair)
        found_count += found
        verdict = is_assignable(pair.source, pair.target)
        shown = compact(instance, ensure_ascii=False) if found else "none found"
        rows.append(f"| `{pair.id}` | {shown.replace('|', '\\|')} | {verdict.reason} |")
    con_rows: list[str] = []
    for pair in conservative:
        found, _ = counterexample(pair)
        con_rows.append(f"| `{pair.id}` | {'found' if found else 'none'} | {pair.note} |")
    sample_rows: list[str] = []
    full = exhausted = empty = rejected = 0
    for pair in [p for p in pairs if p.expected or p.conservative]:
        result = sample(pair)
        values = all_values(pair.source)
        rejected += bool(result.rejected)
        if result.drawn >= SAMPLES:
            full += 1
        else:
            exhausted += values is not None and result.distinct == len(values)
            empty += values == []
        known = str(len(values)) if values is not None else "not enumerated"
        sample_rows.append(f"| `{pair.id}` | {result.drawn} | {result.distinct} | {known} |")
    sampled = len(sample_rows)
    lines = [
        "# Pair evidence",
        "",
        "Generated by [`evidence.py`](evidence.py); do not edit by hand. Instances are drawn "
        "from the source of each pair with Hypothesis (derandomised, so the numbers repeat) "
        "and validated against the target with the profile's meaning.",
        "",
        "## Summary",
        "",
        f"- Pairs: {len(pairs)}; verdict true: {len(true_pairs)}; verdict false: "
        f"{len(false_pairs) + len(conservative)}, of which {len(conservative)} conservative.",
        f"- False verdicts (not conservative) with a counterexample found: {found_count} of "
        f"{len(false_pairs)}, searching up to {SEARCH} instances each.",
        f"- Conservative pairs with a counterexample found: "
        f"{sum(r.split('|')[2].strip() == 'found' for r in con_rows)} of {len(conservative)} "
        "(none is expected: the inclusion holds).",
        f"- Pairs with verdict true and conservative pairs, sampled in "
        f"`tests/test_property.py`: {sampled}. {full} of them with at least {SAMPLES} draws "
        f"from the source; the other {sampled - full} have a source with fewer instances than "
        f"that, and Hypothesis stopped once it had drawn them: every instance was drawn for "
        f"{exhausted} of them (sources with no instance at all: {empty}). Pairs with an "
        f"instance the target rejects: {rejected} (none may have one).",
        "",
        "## Counterexamples to the false verdicts",
        "",
        "| Pair | Instance of the source that the target rejects | Reason the algorithm gives |",
        "| --- | --- | --- |",
        *rows,
        "",
        "## Conservative pairs",
        "",
        "| Pair | Counterexample | Why the algorithm answers false |",
        "| --- | --- | --- |",
        *con_rows,
        "",
        "## Sampling",
        "",
        "For each pair with verdict true and each conservative pair: the instances drawn from "
        "the source, how many of them were distinct, and how many instances the source has "
        "when there are few enough to list.",
        "",
        "| Pair | Draws | Distinct | Instances of the source |",
        "| --- | --- | --- | --- |",
        *sample_rows,
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else HERE / "pairs-report.md"
    out.write_text(render(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
