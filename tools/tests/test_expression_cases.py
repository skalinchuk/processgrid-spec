"""Expression cases: their types are in the type profile and their values are of their types.

No engine runs here, so the expression itself is not evaluated. What the data of a case
claims about JSON Schema alone is checked: every type is a schema within the type profile,
the value of a variable is valid against its type unless the case marks it as outside its
type, and the expected value of a case that expects a value is valid against the expected
type, so that the inferred schema admits the result it describes.
"""

from pathlib import Path
from typing import cast

import pytest

from pgspec.diagnostics import DiagnosticTable, load_table
from pgspec.documents import JsonValue, load_document
from pgspec.profile import Documents, lint
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT

CASES = sorted((REPOSITORY_ROOT / "conformance/cases/expression").glob("*.yaml"))


@pytest.fixture(scope="module")
def table() -> DiagnosticTable:
    return load_table(REPOSITORY_ROOT)


def _problems(
    where: str, schema: JsonValue, value: JsonValue, table: DiagnosticTable
) -> tuple[list[str], bool]:
    """Return the profile violations of ``schema`` and whether ``value`` is valid against it."""
    uri = f"urn:pgspec:case:{where}"
    violations = [str(v) for v in lint(uri, schema, Documents({uri: schema}))]
    valid = SchemaSet.of({where: cast("dict[str, JsonValue]", schema)}).diagnose(
        where, value, table
    )
    return violations, not valid


def _case(path: Path) -> dict[str, JsonValue]:
    return cast("dict[str, JsonValue]", load_document(path))


def test_the_suite_has_expression_cases() -> None:
    assert len(CASES) > 200


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_variables_are_values_of_their_types(path: Path, table: DiagnosticTable) -> None:
    given = cast("dict[str, JsonValue]", _case(path)["given"])
    variables = cast("dict[str, dict[str, JsonValue]]", given.get("variables") or {})
    for name, variable in variables.items():
        violations, valid = _problems(
            f"{path.name}/{name}", variable["type"], variable["value"], table
        )
        assert violations == [], name
        assert valid is not bool(variable.get("valueOutsideType", False)), name


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_an_expected_value_is_a_value_of_the_expected_type(
    path: Path, table: DiagnosticTable
) -> None:
    expect = cast("dict[str, JsonValue]", _case(path)["expect"])
    if expect["outcome"] != "value":
        return
    violations, valid = _problems(f"{path.name}/expect", expect["type"], expect["value"], table)
    assert violations == []
    assert valid
