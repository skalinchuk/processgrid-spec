"""Each catalogued mistake carried over from other languages produces its diagnostic and fix."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest
from jsonschema import Draft202012Validator

from expressions.cel import api
from expressions.common.diagnostics import Json
from expressions.tests.fixtures import SCHEMAS

DIAGNOSTIC_SCHEMA = (
    Path(__file__).resolve().parents[3] / "schemas" / "common" / "diagnostic.schema.json"
)

# The manifest string as written, the code, and the corrected manifest string offered as the
# replacement, or None when the catalogue offers no replacement.
CATALOGUE: list[tuple[str, str, str | None]] = [
    ("${ input.status === 'open' }", "PGX101", "${ input.status == 'open' }"),
    ("${ input.status !== 'open' }", "PGX102", "${ input.status != 'open' }"),
    ("${ input.customer?.email }", "PGX103", None),
    ("${ input.note ?? 'none' }", "PGX104", "${ has(input.note) ? input.note : 'none' }"),
    (
        "${ input.closedAt ?? 'open' }",
        "PGX104",
        "${ input.closedAt != null ? input.closedAt : 'open' }",
    ),
    ("${ input.items.length > 0 }", "PGX105", "${ input.items.size() > 0 }"),
    ("${ input.id.length() }", "PGX105", "${ input.id.size() }"),
    (
        "${ input.items.filter(i => i.quantity > 1) }",
        "PGX106",
        "${ input.items.filter(i, i.quantity > 1) }",
    ),
    ("${ `Order ${input.id}` }", "PGX107", None),
    ("${ input.note !== undefined }", "PGX108", "${ has(input.note) }"),
    ("${ input.note === undefined }", "PGX108", "${ !has(input.note) }"),
    ("${ input.status = 'open' }", "PGX109", "${ input.status == 'open' }"),
    (
        "${ input.vip and input.totalCents > 100 }",
        "PGX110",
        "${ input.vip && input.totalCents > 100 }",
    ),
    (
        "${ input.vip or input.totalCents > 100 }",
        "PGX110",
        "${ input.vip || input.totalCents > 100 }",
    ),
    ("${ not input.vip }", "PGX110", "${ ! input.vip }"),
    ("${ input.vip & true }", "PGX110", "${ input.vip && true }"),
    ("${ input.vip | true }", "PGX110", "${ input.vip || true }"),
    ("${ input.tags.includes('urgent') }", "PGX111", "${ 'urgent' in input.tags }"),
    ("${ input.id.includes('O') }", "PGX111", "${ input.id.contains('O') }"),
    ("${ input.tags.contains('urgent') }", "PGX111", "${ 'urgent' in input.tags }"),
    (
        "${ input.items.some(i, i.backordered) }",
        "PGX111",
        "${ input.items.exists(i, i.backordered) }",
    ),
    (
        "${ input.items.every(i, i.quantity > 0) }",
        "PGX111",
        "${ input.items.all(i, i.quantity > 0) }",
    ),
    (
        "${ input.items.find(i, i.backordered) }",
        "PGX111",
        "${ input.items.filter(i, i.backordered)[0] }",
    ),
    ("${ input.totalCents.toString() }", "PGX111", "${ string(input.totalCents) }"),
    ("${ input.id.toLowerCase() }", "PGX111", None),
    ("${ 'Total: ' + input.totalCents }", "PGX112", "${ 'Total: ' + string(input.totalCents) }"),
    ("${ input.totalCents + ' cents' }", "PGX112", "${ string(input.totalCents) + ' cents' }"),
    ("${ parseInt(input.code) > 3 }", "PGX113", "${ int(input.code) > 3 }"),
    ("${ len(input.tags) }", "PGX113", "${ size(input.tags) }"),
    ("${ Math.max(1, 2) }", "PGX113", None),
    ("${ input.note == null }", "PGX114", "${ !has(input.note) }"),
    ("${ input.note != null }", "PGX114", "${ has(input.note) }"),
    ("${ input.weight * 2 }", "PGX115", "${ input.weight * 2.0 }"),
    ("${ input.weight + input.totalCents }", "PGX115", None),
    (
        "${ 0 < input.totalCents < 10 }",
        "PGX116",
        "${ 0 < input.totalCents && input.totalCents < 10 }",
    ),
    (
        "${ input.items ? 'some' : 'none' }",
        "PGX117",
        "${ size(input.items) > 0 ? 'some' : 'none' }",
    ),
    (
        "${ input.note ? input.note : 'none' }",
        "PGX117",
        "${ has(input.note) ? input.note : 'none' }",
    ),
    ("${ input.closedAt && true }", "PGX117", "${ input.closedAt != null && true }"),
    ("${ typeof input.code === 'string' }", "PGX118", None),
    (
        "${ steps.check-stock.output.available }",
        "PGX119",
        "${ steps['check-stock'].output.available }",
    ),
]


def _validator() -> Draft202012Validator:
    schema = cast("dict[str, Json]", json.loads(DIAGNOSTIC_SCHEMA.read_text(encoding="utf-8")))
    return Draft202012Validator(schema)


@pytest.mark.parametrize(("written", "code", "replacement"), CATALOGUE)
def test_mistake(written: str, code: str, replacement: str | None) -> None:
    checked = api.check_manifest_string(written, SCHEMAS)
    found = [d for d in checked.diagnostics if d.code == code]
    assert found, [(d.code, d.message) for d in checked.diagnostics]
    first = found[0]
    assert first.fix is not None
    assert first.replacement == replacement
    rendered = first.to_json("/spec/steps/0/when")
    errors = _validator().iter_errors(rendered)  # pyright: ignore[reportUnknownMemberType]
    assert [str(error.message) for error in errors] == []
    if replacement is not None:
        fix = cast("dict[str, Json]", rendered["fix"])
        assert fix["replacement"] == {"pointer": "/spec/steps/0/when", "value": replacement}


def test_every_catalogued_code_is_exercised() -> None:
    codes = {code for _, code, _ in CATALOGUE}
    assert codes == {f"PGX{n}" for n in range(101, 120)}


def test_replacements_are_well_typed_where_offered() -> None:
    # A replacement may still contain other mistakes, but for these it is the whole fix.
    for written, _, replacement in CATALOGUE:
        if replacement is None or "Math" in written:
            continue
        checked = api.check_manifest_string(replacement, SCHEMAS)
        remaining = [d.code for d in checked.diagnostics if d.code not in ("PGX205", "PGX111")]
        assert remaining == [], (written, replacement, remaining)


def test_the_offset_is_counted_in_the_manifest_string() -> None:
    checked = api.check_manifest_string("Hi ${ steps.checkout.output.stauts }", SCHEMAS)
    (found,) = checked.diagnostics
    assert found.code == "PGX202"
    assert found.start == len("Hi ${ steps.checkout.output.")
    assert found.replacement == "Hi ${ steps.checkout.output.status }"
