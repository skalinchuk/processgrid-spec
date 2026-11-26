"""The experiment: can JSONata and JMESPath report a wrong field name before execution?

The libraries have no type checker. The adapters walk the syntax tree of each library and look
names up in the schemas. These tests are the evidence for what that achieves and where it stops.
"""

from __future__ import annotations

import pytest

from expressions.jmespath import adapter as jmespath
from expressions.jsonata import adapter as jsonata
from expressions.tests.fixtures import SCHEMAS, VALUES

# A misspelt name in each position the walkers follow, and the name to suggest.
JSONATA_MISSPELT: list[tuple[str, str]] = [
    ("steps.checkout.output.stauts = 'active'", "status"),
    ("input.itmes[0].sku", "items"),
    ("input.items[quantity > 1].skuu", "sku"),
    ("input.items[quantitty > 1].sku", "quantity"),
    ("$count(input.items[backorderd])", "backordered"),
    ("input.customer.adress.city", "address"),
    ("{'a': input.totlCents}", "totalCents"),
    ("input.vip ? input.idd : 'x'", "id"),
    ("[input.items.priceCent]", "priceCents"),
]
JMESPATH_MISSPELT: list[tuple[str, str]] = [
    ("steps.checkout.output.stauts == 'active'", "status"),
    ("input.itmes[0].sku", "items"),
    ("input.items[?quantity > `1`].skuu", "sku"),
    ("input.items[?quantitty > `1`].sku", "quantity"),
    ("length(input.items[?backorderd])", "backordered"),
    ("input.customer.adress.city", "address"),
    ("{a: input.totlCents}", "totalCents"),
    ("input.items[*].priceCent", "priceCents"),
    ("sort_by(input.items, &priceCent)[0].sku", "priceCents"),
    ("input.items | [0].skuu", "sku"),
]

# Wrong names that a names-only walk cannot see: behind a variable, a lambda or a function.
JSONATA_MISSED = [
    "$map(input.items, function($i) { $i.skuu })",
    "input.items ~> $filter(function($i) { $i.quantitty > 1 })",
    "($items := input.items; $items.skuu)",
]
JMESPATH_MISSED = [
    "map(&skuu, input.items)[0] && to_array(input.customer)[0].nme",
]


@pytest.mark.parametrize(("expression", "suggestion"), JSONATA_MISSPELT)
def test_jsonata_reports_a_misspelt_name(expression: str, suggestion: str) -> None:
    found = jsonata.check_names(expression, SCHEMAS)
    assert [d.code for d in found] == ["PGX202"]
    assert f"'{suggestion}'" in found[0].message


@pytest.mark.parametrize(("expression", "suggestion"), JMESPATH_MISSPELT)
def test_jmespath_reports_a_misspelt_name(expression: str, suggestion: str) -> None:
    found = jmespath.check_names(expression, SCHEMAS)
    assert [d.code for d in found] == ["PGX202"]
    assert f"'{suggestion}'" in found[0].message


@pytest.mark.parametrize("expression", JSONATA_MISSED)
def test_jsonata_names_behind_variables_are_not_seen(expression: str) -> None:
    assert jsonata.check_names(expression, SCHEMAS) == []


@pytest.mark.parametrize("expression", JMESPATH_MISSED)
def test_jmespath_names_behind_functions_are_not_seen(expression: str) -> None:
    found = jmespath.check_names(expression, SCHEMAS)
    assert [d.actual for d in found] == ["skuu"]  # map(&...) is followed; to_array is not


def test_misspelt_names_evaluate_silently() -> None:
    # Without the check, the mistake is not an error at run time either: it is a missing value.
    assert jsonata.evaluate("steps.checkout.output.stauts = 'active'", VALUES) is False
    assert jmespath.evaluate("steps.checkout.output.stauts == 'active'", VALUES) is False


def test_jmespath_selecting_from_a_list_is_reported() -> None:
    found = jmespath.check_names("input.items.sku", SCHEMAS)
    assert [d.code for d in found] == ["PGX202"]
    assert jmespath.evaluate("input.items.sku", VALUES) is None


# Type errors of the profile that a names-only check cannot see: the names all exist.
NOT_DETECTED: list[tuple[str, str]] = [
    ("input.totalCents = '100'", "input.totalCents == '100'"),
    ("$substring(input.totalCents, 0, 1) = '1'", "starts_with(input.totalCents, '1')"),
    ("input.status = 'shiped'", "input.status == 'shiped'"),
    ("$length(input.note) > 0", "length(input.note) > `0`"),
    ("'card ending ' & input.payment.iban", "join('', ['card ending ', input.payment.iban])"),
]


@pytest.mark.parametrize(("in_jsonata", "in_jmespath"), NOT_DETECTED)
def test_type_errors_are_not_seen_by_a_names_check(in_jsonata: str, in_jmespath: str) -> None:
    assert jsonata.check_names(in_jsonata, SCHEMAS) == []
    assert jmespath.check_names(in_jmespath, SCHEMAS) == []


def test_parse_errors_are_reported() -> None:
    assert [d.code for d in jsonata.check_names("input.(", SCHEMAS)] == ["PGX001"]
    assert [d.code for d in jmespath.check_names("input.[", SCHEMAS)] == ["PGX001"]
    with pytest.raises(jsonata.JsonataError):
        jsonata.evaluate("1 < 'a'", VALUES)
    with pytest.raises(jmespath.JmespathError):
        jmespath.evaluate("starts_with(input.totalCents, '1')", VALUES)
