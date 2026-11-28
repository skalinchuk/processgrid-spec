"""A table of expressions that the CEL prototype type-checks and evaluates."""

from __future__ import annotations

import pytest

from expressions.cel import api
from expressions.cel import celtypes as t
from expressions.common.diagnostics import Json
from expressions.common.jsonequal import json_equal
from expressions.tests.fixtures import SCHEMAS, VALUES

# Expression, expected value, expected type.
VALUES_CASES: list[tuple[str, Json, str]] = [
    ("true", True, "bool"),
    ("null", None, "null"),
    ("1 + 2 * 3", 7, "int"),
    ("(1 + 2) * 3", 9, "int"),
    ("7 / 2", 3, "int"),
    ("-7 / 2", -3, "int"),
    ("-7 % 3", -1, "int"),
    ("7 % -3", 1, "int"),
    ("1.5 * 2.0", 3.0, "double"),
    ("1e3 + 0.5", 1000.5, "double"),
    ("-9223372036854775808", -9223372036854775808, "int"),
    ("--3", 3, "int"),
    ("!!true", True, "bool"),
    ("'a' + \"b\"", "ab", "string"),
    ("'it\\'s'", "it's", "string"),
    ("'tab\\there'", "tab\there", "string"),
    ("'\\u00e9'.size()", 1, "int"),
    ("r'\\d+'", "\\d+", "string"),
    ("'héllo'.size()", 5, "int"),
    ("size('abc')", 3, "int"),
    ("[1, 2] + [3]", [1, 2, 3], "list(int)"),
    ("[]", [], "list(never)"),
    ("[] + [1]", [1], "list(int)"),
    ("size([1, 2, 3])", 3, "int"),
    ("{'a': 1, 'b': 'x'}", {"a": 1, "b": "x"}, "object(a: int, b: string)"),
    ("{'a': 1, 'b': 'x'}.b", "x", "string"),
    ("{input.id: 1}", {"O-17": 1}, "map(string, int)"),
    ("input.id", "O-17", "string"),
    ("input.status == 'open'", True, "bool"),
    ("input.status in ['open', 'pending']", True, "bool"),
    ("input.status", "open", "string"),
    ("input.totalCents > 10000", True, "bool"),
    ("input.totalCents >= 12500 && input.totalCents <= 12500", True, "bool"),
    ("input.weight > 2", True, "bool"),
    ("input.weight == 2.5", True, "bool"),
    ("input.totalCents == 12500.0", True, "bool"),
    ("input.weight * 2.0", 5.0, "double"),
    ("double(input.totalCents) / 100.0", 125.0, "double"),
    ("input.totalCents / 100", 125, "int"),
    ("input.vip || input.totalCents > 1", True, "bool"),
    ("!input.vip", False, "bool"),
    ("'urgent' in input.tags", True, "bool"),
    ("'spam' in input.tags", False, "bool"),
    ("input.tags[1]", "billing", "string"),
    ("input.items[0].sku", "A-1", "string"),
    ("input.items.size()", 2, "int"),
    ("size(input.items) == 0", False, "bool"),
    ("input.items.map(i, i.sku)", ["A-1", "B-2"], "list(string)"),
    ("input.items.map(i, i.quantity * i.priceCents)", [2500, 400], "list(int)"),
    ("input.items.filter(i, i.backordered).map(i, i.sku)", ["B-2"], "list(string)"),
    ("input.items.exists(i, i.backordered)", True, "bool"),
    ("input.items.all(i, i.quantity > 0)", True, "bool"),
    ("input.items.filter(i, i.quantity > 1).size()", 1, "int"),
    ("[1, 2, 3].filter(x, x % 2 == 1)", [1, 3], "list(int)"),
    ("[1, 2, 3].map(x, x * x)", [1, 4, 9], "list(int)"),
    ("[].exists(x, x > 0)", False, "bool"),
    ("[].all(x, x > 0)", True, "bool"),
    ("input.items.exists(i, input.tags.exists(t, t == i.sku))", False, "bool"),
    ("state.rates.filter(k, state.rates[k] > 1.0)", ["EUR"], "list(string)"),
    ("state.rates.map(k, k)", ["EUR", "GBP"], "list(string)"),
    ("state.rates.all(k, k.size() == 3)", True, "bool"),
    ("'EUR' in state.rates", True, "bool"),
    ("state.rates['GBP']", 0.86, "double"),
    ("state.rates.GBP", 0.86, "double"),
    ("has(state.rates.USD)", False, "bool"),
    ("has(input.note)", True, "bool"),
    ("has(input.note) ? input.note : 'none'", "Leave at the door.", "string"),
    ("has(input.note) && input.note.startsWith('Leave')", True, "bool"),
    ("!has(input.note) || input.note.size() > 3", True, "bool"),
    ("input.closedAt == null", True, "bool"),
    ("input.closedAt != null ? input.closedAt : 'open'", "open", "string"),
    ("input.closedAt != null && input.closedAt.size() > 0", False, "bool"),
    ("input.closedAt == null || input.closedAt.size() > 0", True, "bool"),
    ("input.closedAt", None, "string?"),
    ("trigger.previousFireTime", "2026-02-28T06:00:00Z", "string?"),
    ("input.customer.name", "Ann", "string"),
    (
        "has(input.customer.address) ? input.customer.address.city : 'unknown'",
        "Leeds",
        "string",
    ),
    (
        "has(input.customer.address) && has(input.customer.address.postcode) "
        "? input.customer.address.postcode : 'none'",
        "none",
        "string",
    ),
    ("input.payment.method", "card", "string"),
    ("input.payment.method == 'card' ? input.payment.last4 : 'n/a'", "4242", "string"),
    ("input.payment.method != 'bank' ? input.payment.method : 'bank'", "card", "string"),
    (
        "input.payment.method == 'bank' ? input.payment.iban : input.payment.method",
        "card",
        "string",
    ),
    ("input.payment.method in ['card', 'voucher'] && has(input.payment.last4)", True, "bool"),
    ("input.payment.method == 'voucher' && input.payment.code == 'X'", False, "bool"),
    ("input.attributes['colour']", "red", "string"),
    ("'colour' in input.attributes", True, "bool"),
    ("steps.checkout.output.status == 'active'", True, "bool"),
    ("steps['check-stock'].output.available", True, "bool"),
    ("steps.checkout.output.lateFee >= 0.9", True, "bool"),
    ("int(input.code) + 1", 43, "int"),
    ("int(2.9)", 2, "int"),
    ("int(-2.9)", -2, "int"),
    ("double('1.25')", 1.25, "double"),
    ("double(3)", 3.0, "double"),
    ("string(42)", "42", "string"),
    ("string(true)", "true", "string"),
    ("string(0.1 + 0.2)", "0.30000000000000004", "string"),
    ("string(100.0)", "100", "string"),
    ("string(1e21)", "1e+21", "string"),
    ("string(0.000001)", "0.000001", "string"),
    ("string(0.0000001)", "1e-7", "string"),
    ("string(-1.5)", "-1.5", "string"),
    ("'Total: ' + string(input.totalCents)", "Total: 12500", "string"),
    ("timestamp('2026-03-01T10:00:00+02:00') < timestamp('2026-03-01T09:00:00Z')", True, "bool"),
    ("timestamp(input.createdAt) + duration('48h')", "2026-03-03T09:30:00Z", "timestamp"),
    ("string(timestamp(input.createdAt) - duration('1h30m'))", "2026-03-01T08:00:00Z", "string"),
    ("timestamp(trigger.firedAt) - timestamp(input.createdAt)", "-12600s", "duration"),
    ("duration('1.5s') + duration('500ms')", "2s", "duration"),
    ("string(duration('90m'))", "5400s", "string"),
    ("duration('1ms') < duration('1s')", True, "bool"),
    ("-duration('1h')", "-3600s", "duration"),
    ("string(timestamp('2026-03-01T09:30:00.120Z'))", "2026-03-01T09:30:00.120Z", "string"),
    ("input.customer.email.endsWith('@example.org')", True, "bool"),
    ("input.customer.email.contains('@')", True, "bool"),
    ("input.id.matches('^O-[0-9]+$')", True, "bool"),
    ("matches(input.id, '[0-9]')", True, "bool"),
    ("'O-17\\n'.matches('^O-17$')", False, "bool"),
    ("input.vip ? 1 : 2", 1, "int"),
    ("input.vip ? 'x' : null", "x", "string?"),
    ("input.vip ? input.status : 'other'", "open", "string"),
    ("[input.status, 'other']", ["open", "other"], "list(string)"),
    ("[1, 2] == [1, 2]", True, "bool"),
    ("{'a': 1} == {'a': 1}", True, "bool"),
    ("input.tags == ['urgent', 'billing']", True, "bool"),
    ("1 == 1.0", True, "bool"),
    ("2 < 2.5", True, "bool"),
    ("'abc' < 'abd'", True, "bool"),
    ("1 / 0 == 1 || true", True, "bool"),
    ("false && 1 / 0 == 1", False, "bool"),
    ("1 / 0 == 1 && false", False, "bool"),
    ("[0, 1].exists(x, 1 / x == 1)", True, "bool"),
    ("[0, 1].all(x, x > 0 && 1 / x == 1)", False, "bool"),
]

# Expression and the code of the static error.
TYPE_ERRORS: list[tuple[str, str]] = [
    ("input.totalCents == '100'", "PGX203"),
    ("input.totalCents < 'x'", "PGX203"),
    ("steps.checkout.output.stauts", "PGX202"),
    ("input.id.foo", "PGX202"),
    ("inptu.id", "PGX201"),
    ("input.totalCents.startsWith('1')", "PGX204"),
    ("size(1)", "PGX204"),
    ("input.id.trimmed()", "PGX204"),
    ("lower(input.id)", "PGX204"),
    ("input.items.exists_one(i, i.backordered)", "PGX204"),
    ("input.note.size()", "PGX205"),
    ("input.customer.address.city", "PGX205"),
    ("input.closedAt.size()", "PGX206"),
    ("input.closedAt + 'x'", "PGX206"),
    ("input.status == 'shiped'", "PGX207"),
    ("input.status in ['open', 'shiped']", "PGX207"),
    ("input.vip ? 1 : 'one'", "PGX208"),
    ("[1, 'a']", "PGX208"),
    ("{input.id: 1, 'b': 'x'}", "PGX208"),
    ("input.payment.iban", "PGX209"),
    ("input.payment.method == 'voucher' ? input.payment.iban : ''", "PGX209"),
    ("has(input)", "PGX210"),
    ("has(input.id.size)", "PGX210"),
    ("input.items.map(input, input.sku)", "PGX211"),
    ("input.items.map(i, j, i)", "PGX211"),
    ("input.items.all(i)", "PGX211"),
    ("input.items.exists(1, true)", "PGX211"),
    ("input.id.matches(input.code)", "PGX212"),
    ("input.id.matches('(?i)o')", "PGX212"),
    ("input.id.matches('\\\\bO')", "PGX212"),
    ("input.id.matches('(a)\\\\1')", "PGX212"),
    ("input.id.matches('[')", "PGX212"),
    ("input.tags['x']", "PGX213"),
    ("input.id[0]", "PGX213"),
    ("state.rates[1]", "PGX213"),
    ("input.customer[input.id]", "PGX213"),
    ("1 in 2", "PGX214"),
    ("'id' in input", "PGX214"),
    ("input.id == null", "PGX215"),
    ("input.anything", "PGX217"),
    ("timestamp('yesterday')", "PGX218"),
    ("duration('2 days')", "PGX218"),
    ("2.5 % 2.0", "PGX203"),
    ("-'x'", "PGX203"),
    ("input.vip + 1", "PGX203"),
    ("timestamp(input.createdAt) < duration('1h')", "PGX203"),
    ("input.items.filter(i, i.sku)", "PGX117"),
    ("input.customer.all(k, true)", "PGX204"),
]

# Expression and the code of the evaluation error.
EVALUATION_ERRORS: list[tuple[str, str]] = [
    ("1 / 0", "PGX301"),
    ("input.totalCents % 0", "PGX301"),
    ("9223372036854775807 + 1", "PGX302"),
    ("-9223372036854775808 - 1", "PGX302"),
    ("-9223372036854775808 / -1", "PGX302"),
    ("input.items[5]", "PGX303"),
    ("input.tags[-1]", "PGX303"),
    ("state.rates['USD']", "PGX304"),
    ("input.attributes.size", "PGX304"),
    ("int(input.id)", "PGX305"),
    ("int(1e19)", "PGX305"),
    ("double('1,5')", "PGX305"),
    ("1.0 / 0.0", "PGX307"),
    ("timestamp(input.id)", "PGX308"),
    ("timestamp('9999-12-31T23:59:59Z') + duration('1s')", "PGX308"),
    ("[0].exists(x, 1 / x == 1)", "PGX301"),
    ("[0, 1].filter(x, 1 / x == 1)", "PGX301"),
]


@pytest.mark.parametrize(("expression", "value", "type_name"), VALUES_CASES)
def test_value(expression: str, value: Json, type_name: str) -> None:
    checked = api.check(expression, SCHEMAS)
    assert checked.ok, [d.message for d in checked.diagnostics]
    assert t.name(checked.type) == type_name
    outcome = api.run(checked, SCHEMAS, VALUES)
    assert outcome.error is None, outcome.error.message
    assert json_equal(outcome.value, value), outcome.value


@pytest.mark.parametrize(("expression", "code"), TYPE_ERRORS)
def test_type_error(expression: str, code: str) -> None:
    checked = api.check(expression, SCHEMAS)
    codes = [d.code for d in checked.diagnostics]
    assert codes[:1] == [code], [(d.code, d.message) for d in checked.diagnostics]


@pytest.mark.parametrize(("expression", "code"), EVALUATION_ERRORS)
def test_evaluation_error(expression: str, code: str) -> None:
    checked = api.check(expression, SCHEMAS)
    assert checked.ok, [d.message for d in checked.diagnostics]
    outcome = api.run(checked, SCHEMAS, VALUES)
    assert outcome.error is not None, outcome.value
    assert outcome.error.code == code, outcome.error.message


def test_the_table_has_at_least_a_hundred_expressions() -> None:
    assert len(VALUES_CASES) + len(TYPE_ERRORS) + len(EVALUATION_ERRORS) >= 100


def test_a_template_with_a_value_outside_its_schema_reports_a_diagnostic() -> None:
    checked = api.check_manifest_string("Order ${ input.id }", SCHEMAS)
    assert not checked.diagnostics
    outcome = api.run_manifest_string(checked, SCHEMAS, {**VALUES, "input": {"id": 3}})
    assert outcome.error is not None
    assert outcome.error.code == "PGX306"


def test_a_missing_value_of_a_scope_reports_a_diagnostic() -> None:
    checked = api.check("input.id", SCHEMAS)
    values = {name: value for name, value in VALUES.items() if name != "state"}
    outcome = api.run(checked, SCHEMAS, values)
    assert outcome.error is not None
    assert outcome.error.code == "PGX306"
    template = api.check_manifest_string("Order ${ input.id }", SCHEMAS)
    outcome = api.run_manifest_string(template, SCHEMAS, values)
    assert outcome.error is not None
    assert outcome.error.code == "PGX306"
