"""The assignability prototype against the pair corpus."""

from __future__ import annotations

from decimal import Decimal, localcontext
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import assignable
import automata
import profile_lint
from assignable import is_assignable, iter_keywords
from canonical import load_json
from instances import pattern_matches, valid
from pairs import Pair, load_pairs
from profile_lint import ANNOTATIONS, PROFILE_KEYWORDS, resolve_local

PAIRS = load_pairs()
IDS = [p.id for p in PAIRS]
# The keywords every pair corpus must exercise in a true and in a false pair.
ASSERTIONS = sorted(
    PROFILE_KEYWORDS - ANNOTATIONS - {"$schema", "$id", "contentEncoding", "contentMediaType"}
)


def test_at_least_150_pairs() -> None:
    assert len(PAIRS) >= 150
    assert len(set(IDS)) == len(IDS)


@pytest.mark.parametrize("pair", PAIRS, ids=IDS)
def test_both_schemas_are_in_profile(pair: Pair) -> None:
    assert profile_lint.lint(pair.source) == []
    assert profile_lint.lint(pair.target) == []


@pytest.mark.parametrize("pair", PAIRS, ids=IDS)
def test_verdict(pair: Pair) -> None:
    verdict = is_assignable(pair.source, pair.target)
    assert bool(verdict) == pair.expected, str(verdict)
    if not verdict:
        assert verdict.reason
        assert resolve_local(pair.source, "#" + verdict.source_pointer) is not None
        assert resolve_local(pair.target, "#" + verdict.target_pointer) is not None


@pytest.mark.parametrize("keyword", ASSERTIONS)
def test_every_keyword_in_a_true_and_a_false_pair(keyword: str) -> None:
    def uses(pair: Pair) -> bool:
        return keyword in set(iter_keywords(pair.source)) | set(iter_keywords(pair.target))

    assert any(uses(p) for p in PAIRS if p.expected), f"{keyword} in no true pair"
    assert any(uses(p) for p in PAIRS if not p.expected), f"{keyword} in no false pair"


def test_conservative_pairs_are_documented() -> None:
    conservative = [p for p in PAIRS if p.conservative]
    assert len(conservative) >= 5
    assert all(not p.expected and p.note for p in conservative)


@pytest.mark.parametrize("pair", PAIRS, ids=IDS)
def test_pattern_witness_separates_the_schemas(pair: Pair) -> None:
    verdict = is_assignable(pair.source, pair.target)
    if (
        verdict
        or not isinstance(verdict.witness, str)
        or "format" in verdict.reason
        or verdict.reason.startswith("keys:")
    ):
        return
    source = resolve_local(pair.source, "#" + verdict.source_pointer)
    target = resolve_local(pair.target, "#" + verdict.target_pointer)
    assert valid(verdict.witness, source, pair.source)
    assert not valid(verdict.witness, target, pair.target)


PATTERNS = [
    "^[a-z]+$",
    "ab|cd",
    "^(a|ab)(c|bcd)$",
    "^x{2,3}$",
    "a.c",
    "^$",
    r"\d\s",
    "^[^ab]*$",
    "b$",
    "^(?:a*)*b",
]


@settings(max_examples=300, derandomize=True, database=None)
@given(st.sampled_from(PATTERNS), st.text(alphabet="abcdx1 \n\r é", max_size=8))
def test_automaton_agrees_with_the_translation(pattern: str, text: str) -> None:
    assert automata.matches(pattern, text) == pattern_matches(pattern, text)


def test_too_complex_patterns_are_answered_conservatively() -> None:
    source = {"type": "string", "pattern": "^a{500}$"}
    target = {"type": "string", "pattern": "^a+$"}
    verdict = is_assignable(source, target)
    assert not verdict
    assert "too complex" in verdict.reason


def _chain(references: int, end: dict[str, object]) -> dict[str, object]:
    """A schema that reaches `end` through `references` references."""
    defs: dict[str, object] = {
        f"N{i}": {"$ref": f"#/$defs/N{i + 1}"} for i in range(references - 1)
    }
    defs[f"N{references - 1}"] = end
    return {"$ref": "#/$defs/N0", "$defs": defs}


@pytest.mark.parametrize("references", [1, 63, 64, 65, 67, 500])
def test_a_chain_of_references_of_any_length_ends_at_its_definition(references: int) -> None:
    chain = _chain(references, {"type": "string"})
    assert profile_lint.lint(chain) == []
    assert valid("sample", chain, chain)
    assert not is_assignable(chain, {"type": "integer"})
    assert not is_assignable({"type": "integer"}, chain)
    assert is_assignable(chain, {"type": "string"})
    assert is_assignable({"type": "string"}, chain)


@pytest.mark.parametrize(
    "schema",
    [
        {"$ref": "#/$defs/a", "$defs": {"a": {"$ref": "#/$defs/b"}, "b": {"$ref": "#/$defs/a"}}},
        {"$ref": "#/$defs/missing"},
        {"$ref": "#/$defs/a", "$defs": {"a": {"$ref": "#/$defs/missing"}}},
    ],
)
def test_references_that_name_no_schema_are_never_assignable(schema: dict[str, object]) -> None:
    for source, target in ((schema, {"type": "integer"}), ({"type": "integer"}, schema)):
        verdict = is_assignable(source, target)
        assert not verdict
        assert verdict.reason.startswith("not decided:"), verdict.reason


def test_a_source_without_a_usable_type_is_not_assignable() -> None:
    assert not is_assignable({"type": 5}, {"type": "integer"})


ABOVE_ONE = "1.00000000000000000000000000001"
BELOW_ONE = "0.99999999999999999999999999999"
# (point of the source, bound of the target, kind of bound, expected verdict)
BOUNDARY = [
    (point, bound, kind, Decimal(point) <= Decimal(bound) if kind == "maximum" else
     Decimal(point) >= Decimal(bound))
    for point, bound in [(ABOVE_ONE, "1"), ("1", "1"), (BELOW_ONE, "1"),
                         ("1", ABOVE_ONE), ("1", BELOW_ONE)]
    for kind in ("maximum", "minimum")
]  # fmt: skip


def _point_pair(point: str, bound: str, kind: str) -> tuple[str, str]:
    source = f'{{"type": "number", "minimum": {point}, "maximum": {point}}}'
    target = f'{{"type": "number", "{kind}": {bound}}}'
    return source, target


@pytest.mark.parametrize(("point", "bound", "kind", "expected"), BOUNDARY)
def test_decimal_bounds_are_compared_exactly(
    point: str, bound: str, kind: str, *, expected: bool
) -> None:
    source = {"type": "number", "minimum": Decimal(point), "maximum": Decimal(point)}
    target = {"type": "number", kind: int(bound) if bound == "1" else Decimal(bound)}
    assert profile_lint.lint(source) == []
    assert profile_lint.lint(target) == []
    for precision in (5, 28, 100):
        with localcontext() as context:
            context.prec = precision
            assert bool(is_assignable(source, target)) == expected, precision


@pytest.mark.parametrize(("point", "bound", "kind", "expected"), BOUNDARY)
def test_the_command_line_reads_decimal_bounds_exactly(
    tmp_path: Path, point: str, bound: str, kind: str, *, expected: bool
) -> None:
    source_text, target_text = _point_pair(point, bound, kind)
    source, target = tmp_path / "source.json", tmp_path / "target.json"
    source.write_text(source_text, encoding="utf-8")
    target.write_text(target_text, encoding="utf-8")
    assert load_json(source) == {
        "type": "number", "minimum": Decimal(point), "maximum": Decimal(point)
    }  # fmt: skip
    status = assignable.main(["assignable.py", str(source), str(target)])
    assert status == (0 if expected else 1)
