"""Numbers keep their exact value from the file to the verdict of the validator."""

from collections.abc import Callable
from typing import Any

import pytest

from pgspec.diagnostics import DiagnosticTable, load_table
from pgspec.documents import DocumentError, JsonValue, exact_number, load_json, load_yaml
from pgspec.findings import Code
from pgspec.schemas import SchemaSet, is_multiple

from .conftest import REPOSITORY_ROOT, Repo

type Loader = Callable[[str], Any]

LIMIT = 9007199254740992  # 2**53: the next integer is not a binary float


@pytest.fixture(scope="module")
def table() -> DiagnosticTable:
    return load_table(REPOSITORY_ROOT)


def codes(schema: str, instance: JsonValue, table: DiagnosticTable) -> list[str]:
    loaded: Any = load_json(schema)
    schemas = SchemaSet.of({"s.schema.json": loaded})
    return [d.code for d in schemas.diagnose("s.schema.json", instance, table)]


@pytest.mark.parametrize("load", [load_json, load_yaml], ids=["json", "yaml"])
def test_adjacent_large_integers_written_with_a_fraction_stay_distinct(load: Loader) -> None:
    assert load("9007199254740993.0") == LIMIT + 1
    assert load("9007199254740993.0") != LIMIT
    assert load("9007199254740992.0") == LIMIT
    assert load("9007199254740993.0") != load("9007199254740992.0")
    assert load("0.1") != load("0.1000000000000000055511151231257827")


@pytest.mark.parametrize("load", [load_json, load_yaml], ids=["json", "yaml"])
def test_finite_number_with_a_huge_exponent_keeps_its_value(load: Loader) -> None:
    assert load("1e400") == 10**400
    assert load("-1E+400") == -(10**400)
    assert load("1e400") != load("2e400")
    assert load("1e-400") != 0
    assert load("1e-400") * 10**400 == 1


@pytest.mark.parametrize("lexeme", ["1e400", "-2.5E-7", "9007199254740993.0", "0.30", "12"])
def test_json_and_yaml_read_the_same_number(lexeme: str) -> None:
    assert load_json(lexeme) == load_yaml(lexeme)
    assert type(load_json(lexeme)) is type(load_yaml(lexeme))


@pytest.mark.parametrize("load", [load_json, load_yaml], ids=["json", "yaml"])
def test_integer_with_more_digits_than_python_converts_by_default_is_exact(load: Loader) -> None:
    digits = "9" * 5000
    assert load(digits) + 1 == 10**5000


@pytest.mark.parametrize("load", [load_json, load_yaml], ids=["json", "yaml"])
def test_one_and_one_point_zero_are_equal(load: Loader) -> None:
    assert load("1.0") == load("1") == 1
    assert load("[1.0]") == load("[1]")


def test_exponent_beyond_the_supported_range_is_reported_not_approximated() -> None:
    with pytest.raises(DocumentError) as json_error:
        load_json("1e9999999999999999999")
    assert json_error.value.code is Code.JSON_SYNTAX
    with pytest.raises(DocumentError) as yaml_error:
        load_yaml("a: 1e9999999999999999999\n")
    assert yaml_error.value.code is Code.NOT_JSON_DATA
    assert yaml_error.value.line == 1


@pytest.mark.parametrize(
    ("schema", "valid", "invalid"),
    [
        ('{"const": 9007199254740992}', "9007199254740992.0", "9007199254740993.0"),
        ('{"enum": [9007199254740992, 5]}', "9007199254740992", "9007199254740993.0"),
        ('{"const": 9007199254740993.0}', "9007199254740993", "9007199254740992"),
        ('{"const": 1}', "1.0", "1.5"),
        ('{"enum": [1.0]}', "1", "true"),
        ('{"const": 1e400}', "1e400", "1e401"),
        ('{"type": "integer"}', "1.0", "1.5"),
        ('{"type": "integer"}', "1e400", "1e-400"),
        ('{"type": "integer"}', "150e-1", "true"),
        ('{"type": "number"}', "1e400", "true"),
        ('{"maximum": 9007199254740992}', "9007199254740992.0", "9007199254740993.0"),
        ('{"minimum": 9007199254740993}', "9007199254740993.0", "9007199254740992.0"),
        ('{"exclusiveMaximum": 1e400}', "9.99e399", "1e400"),
        ('{"exclusiveMinimum": 1e400}', "1.0000000000000000000000000000000000001e400", "1e400"),
        ('{"multipleOf": 0.1}', "0.3", "0.35"),
        ('{"multipleOf": 0.01}', "1e400", "0.001"),
        ('{"multipleOf": 3}', "3e400", "1e400"),
        ('{"multipleOf": 1e400}', "3e400", "1e399"),
        ('{"multipleOf": 2}', "9007199254740994.0", "9007199254740993.0"),
        ('{"multipleOf": 1e-400}', "0", "1.5e-400"),
        ('{"multipleOf": 1e5}', "300000", "3"),
        ('{"uniqueItems": true}', "[1, 2.0]", "[1, 1.0]"),
        ('{"minLength": 2.0}', '"ab"', '"a"'),
        ('{"type": "array", "maxItems": 1.0}', "[1]", "[1, 2]"),
    ],
)
@pytest.mark.parametrize("load", [load_json, load_yaml], ids=["json", "yaml"])
def test_validation_works_on_exact_values(
    schema: str, valid: str, invalid: str, load: Loader, table: DiagnosticTable
) -> None:
    assert codes(schema, load(valid), table) == []
    assert len(codes(schema, load(invalid), table)) == 1


def test_messages_show_a_number_as_it_is_written(table: DiagnosticTable) -> None:
    schemas = SchemaSet.of({"s.schema.json": {"type": "string"}})
    (diagnostic,) = schemas.diagnose("s.schema.json", load_json("2.50"), table)
    assert diagnostic.message == "2.50 is not of type 'string'"


@pytest.mark.parametrize("suffix", ["json", "yaml"])
def test_valid_example_one_above_a_large_constant_is_rejected(repo: Repo, suffix: str) -> None:
    schema = "schemas/big.schema.json"
    repo.schema(schema, {"const": LIMIT})
    repo.write_json("schemas/index.json", {"big": schema})
    repo.diagnostics_table()
    repo.write(f"examples/valid/big/same.{suffix}", "9007199254740992.0\n")
    repo.write(f"examples/valid/big/next.{suffix}", "9007199254740993.0\n")
    assert repo.codes() == [
        f"examples/valid/big/next.{suffix}#: PGE003 PGS004 9007199254740992 was expected"
    ]


def test_numbers_stay_exact_through_a_reference_to_another_schema_file(repo: Repo) -> None:
    repo.schema("schemas/common/step.schema.json", {"type": "integer", "multipleOf": 3})
    repo.schema("schemas/big.schema.json", {"$ref": "common/step.schema.json"})
    repo.write_json("schemas/index.json", {"big": "schemas/big.schema.json"})
    repo.diagnostics_table()
    repo.write("examples/valid/big/whole.json", "3.0\n")
    repo.write("examples/valid/big/huge.yaml", "3e400\n")
    repo.write("examples/valid/big/off.json", "9007199254740995.0\n")
    assert repo.codes() == [
        "examples/valid/big/off.json#: PGE003 PGS017 9007199254740995.0 is not a multiple of 3"
    ]


def test_schema_keyword_that_must_be_an_integer_accepts_a_zero_fraction(repo: Repo) -> None:
    repo.write(
        "schemas/a.schema.json",
        '{\n  "$schema": "https://json-schema.org/draft/2020-12/schema",\n'
        '  "$id": "https://processgrid.dev/spec/schemas/a.schema.json",\n'
        '  "title": "Sample",\n  "description": "A sample schema.",\n'
        '  "minLength": 1.0,\n  "multipleOf": 0.5,\n  "maximum": 1e400\n}\n',
    )
    assert repo.codes() == []
    repo.write("schemas/a.schema.json", repo.read("schemas/a.schema.json").replace("1.0", "1.5"))
    assert repo.codes() == ["schemas/a.schema.json#/minLength: PGM001 1.5 is not of type 'integer'"]


def test_only_decimal_number_lexemes_have_an_exact_value() -> None:
    assert exact_number("-12") == -12
    assert exact_number("1.50") == exact_number("15e-1")
    for lexeme in ("Infinity", "NaN", "0x10", "1e9999999999999999999"):
        with pytest.raises(ValueError, match=r"range|finite"):
            exact_number(lexeme)


def test_numbers_built_as_binary_floats_are_taken_at_their_exact_value(
    table: DiagnosticTable,
) -> None:
    assert is_multiple(0.75, 0.25)
    assert not is_multiple(0.3, 0.1)  # neither float is the decimal it is written as
    assert is_multiple(0, 0) and not is_multiple(1, 0)
    assert not is_multiple(float("inf"), 1)
    schemas = SchemaSet.of({"s.schema.json": {"type": "integer"}})
    values: list[Any] = [2.0, 2.5, float("nan")]
    assert [len(schemas.diagnose("s.schema.json", value, table)) for value in values] == [0, 1, 1]
