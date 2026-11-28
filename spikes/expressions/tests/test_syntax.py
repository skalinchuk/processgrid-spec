"""Syntax errors, limits and the `${ ... }` embedding."""

from __future__ import annotations

import pytest

from expressions.cel import api
from expressions.cel.nodes import Binary, Cond, is_plain_path, path_of, path_text
from expressions.cel.parser import MAX_DEPTH, MAX_LENGTH, ParseError, parse
from expressions.common.diagnostics import Json
from expressions.common.embedding import EmbeddingError, split
from expressions.tests.fixtures import SCHEMAS, VALUES

SYNTAX_ERRORS: list[tuple[str, str]] = [
    ("input.id #", "PGX001"),
    ("input.", "PGX003"),
    ("(1 + 2", "PGX003"),
    ("1 +", "PGX003"),
    ("'open", "PGX002"),
    ("'line\nbreak'", "PGX002"),
    ("input.true", "PGX004"),
    ("if", "PGX004"),
    ("b'bytes'", "PGX006"),
    ("1u", "PGX006"),
    ("0x1F", "PGX006"),
    ("'''triple'''", "PGX006"),
    ("input.id // comment", "PGX006"),
    ("Order{id: 1}", "PGX006"),
    (".input", "PGX006"),
    ("'\\x41'", "PGX008"),
    ("'\\ud800'", "PGX008"),
    ("9223372036854775808", "PGX009"),
    ("1 2", "PGX001"),
    ("a ? b", "PGX003"),
]


@pytest.mark.parametrize(("expression", "code"), SYNTAX_ERRORS)
def test_syntax_error(expression: str, code: str) -> None:
    checked = api.check(expression, SCHEMAS)
    assert [d.code for d in checked.diagnostics][:1] == [code], [
        (d.code, d.message) for d in checked.diagnostics
    ]


def test_length_limit() -> None:
    with pytest.raises(ParseError) as raised:
        parse("1 + " * (MAX_LENGTH // 4) + "1")
    assert raised.value.diagnostic.code == "PGX005"


def test_depth_limit() -> None:
    parse("(" * (MAX_DEPTH - 2) + "1" + ")" * (MAX_DEPTH - 2))
    with pytest.raises(ParseError) as raised:
        parse("[" * (MAX_DEPTH + 1) + "]" * (MAX_DEPTH + 1))
    assert raised.value.diagnostic.code == "PGX005"


def test_precedence() -> None:
    node = parse("a || b && c ? 1 : 2").node
    assert isinstance(node, Cond)
    assert isinstance(node.cond, Binary)
    assert node.cond.op == "||"
    assert isinstance(node.cond.right, Binary)
    assert node.cond.right.op == "&&"


def test_conditional_followed_by_a_fraction_is_not_optional_chaining() -> None:
    assert parse("true ?.5 : 1.0").diagnostics == ()


def test_paths() -> None:
    items = path_of(parse("input.items[0].sku").node)
    assert items == ("input", (("field", "items"), ("index", 0), ("field", "sku")))
    assert items is not None
    assert path_text(items) == "input.items[0].sku"
    assert path_of(parse("state.rates['EUR']").node) == path_of(parse("state.rates.EUR").node)
    dotted = path_of(parse("input['a.b']").node)
    assert dotted == ("input", (("field", "a.b"),))
    assert dotted is not None
    assert dotted != path_of(parse("input.a.b").node)
    assert path_text(dotted) == "input['a.b']"
    assert path_of(parse("input['items[0]']").node) != path_of(parse("input.items[0]").node)
    assert path_text(("x", (("field", "it's"),))) == "x['it\\'s']"
    assert path_of(parse("f(x).y").node) is None
    assert is_plain_path(parse("steps['check-stock'].output").node)
    assert not is_plain_path(parse("input.items[i]").node)
    assert not is_plain_path(parse("size(input.items)").node)


# Embedding.


def test_whole_value_keeps_the_type() -> None:
    checked = api.check_manifest_string("${ input.items.size() > 1 }", SCHEMAS)
    assert checked.whole
    assert checked.schema == {"type": "boolean"}
    assert api.run_manifest_string(checked, SCHEMAS, VALUES).value is True


def test_whole_value_plain_path_keeps_the_source_schema() -> None:
    checked = api.check_manifest_string("${ input.status }", SCHEMAS)
    status: Json = {"type": "string", "enum": ["open", "pending", "shipped", "closed"]}
    assert checked.schema == status
    item = api.check_manifest_string("${ input.items[0] }", SCHEMAS)
    properties = item.schema
    assert isinstance(properties, dict)
    assert properties["required"] == ["sku", "quantity", "priceCents", "backordered"]


def test_template() -> None:
    checked = api.check_manifest_string(
        "Order ${ input.id } of ${input.totalCents} cents, vip ${ input.vip }, "
        "weight ${ input.weight }",
        SCHEMAS,
    )
    assert not checked.whole
    assert checked.schema == {"type": "string"}
    outcome = api.run_manifest_string(checked, SCHEMAS, VALUES)
    assert outcome.value == "Order O-17 of 12500 cents, vip true, weight 2.5"


def test_literal_and_escape() -> None:
    checked = api.check_manifest_string("Costs $5, write $${ x } for an expression", SCHEMAS)
    assert checked.schema == {"type": "string", "const": checked.value}
    outcome = api.run_manifest_string(checked, SCHEMAS, VALUES)
    assert outcome.value == "Costs $5, write ${ x } for an expression"


def test_braces_and_strings_inside_an_embedded_expression() -> None:
    parts = split("${ {'a': '}'}.a }")
    assert parts.whole
    checked = api.check_manifest_string("${ {'a': '}'}.a }", SCHEMAS)
    assert api.run_manifest_string(checked, SCHEMAS, VALUES).value == "}"


def test_space_outside_makes_a_template() -> None:
    assert not split(" ${ input.id }").whole


@pytest.mark.parametrize("value", ["${ input.id", "${   }", "x ${ 'a}"])
def test_embedding_errors(value: str) -> None:
    with pytest.raises(EmbeddingError) as raised:
        split(value)
    assert raised.value.diagnostic.code == "PGX007"
    checked = api.check_manifest_string(value, SCHEMAS)
    assert [d.code for d in checked.diagnostics] == ["PGX007"]


@pytest.mark.parametrize(
    "value", ["List ${ input.tags }", "Customer ${ input.customer }", "Closed ${ input.closedAt }"]
)
def test_template_rejects_values_that_are_not_text(value: str) -> None:
    checked = api.check_manifest_string(value, SCHEMAS)
    assert [d.code for d in checked.diagnostics] == ["PGX216"]


def test_template_evaluation_error() -> None:
    checked = api.check_manifest_string("Item ${ input.items[9].sku }", SCHEMAS)
    outcome = api.run_manifest_string(checked, SCHEMAS, VALUES)
    assert outcome.error is not None
    assert outcome.error.code == "PGX303"


def test_scope_value_that_does_not_match_its_schema() -> None:
    checked = api.check("input.totalCents", SCHEMAS)
    original = VALUES["input"]
    assert isinstance(original, dict)
    broken: dict[str, Json] = {**VALUES, "input": {**original, "totalCents": 1.5}}
    outcome = api.run(checked, SCHEMAS, broken)
    assert outcome.error is not None
    assert outcome.error.code == "PGX306"
