"""A task of the authoring benchmark, read from its directory."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from authoring_checker.jsondata import Json, load_yaml
from authoring_checker.languages import LANGUAGES

FAMILIES = ("create", "change", "repair")
OPERATIONS = (
    "exists",
    "absent",
    "equals",
    "contains",
    "matches",
    "count",
    "accepts",
    "rejects",
    "cron",
    "reference",
)


class TaskError(Exception):
    """A task directory that cannot be read as a task."""


@dataclass(frozen=True)
class Assertion:
    """A structural assertion on a file of the result."""

    file: str
    pointer: str
    op: str
    value: Json
    because: str
    # `equals` only: the value an absent member means, by the default the specification gives it.
    has_default: bool = False
    default: Json = None


@dataclass(frozen=True)
class Case:
    """One case of a behaviour test: the values of the scopes, and the value or the error."""

    scope: dict[str, Json]
    expect: Json
    error: bool


@dataclass(frozen=True)
class Behaviour:
    """A behavioural test of the expression at one location."""

    file: str
    pointer: str
    types: dict[str, Json]
    cases: tuple[Case, ...]


@dataclass(frozen=True)
class Task:
    """A task: what the model returns and how the result is checked."""

    directory: Path
    id: str
    family: str
    title: str
    expressions: bool
    outputs: tuple[str, ...]
    inexpressible: frozenset[str]
    assertions: tuple[Assertion, ...]
    behaviour: tuple[Behaviour, ...]

    def start_files(self) -> dict[str, str]:
        """The starting files, by package-relative path."""
        return read_tree(self.directory / "start")

    def solution(self, language: str) -> dict[str, str]:
        """The reference solution of a language."""
        return read_tree(self.directory / "solutions" / language)

    def wrong(self, name: str, language: str) -> dict[str, str]:
        """A wrong solution of a language."""
        return read_tree(self.directory / "wrong" / name / language)

    def wrong_expectation(self, name: str) -> dict[str, Json]:
        """The `expect.yaml` of a wrong solution."""
        path = self.directory / "wrong" / name / "expect.yaml"
        if not path.is_file():
            return {}
        data = load_yaml(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}


def read_tree(directory: Path) -> dict[str, str]:
    """Every file below a directory, by its path relative to it, as text."""
    if not directory.is_dir():
        return {}
    return {
        path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _require(data: Mapping[str, Json], key: str, kind: type | tuple[type, ...], where: str) -> Json:
    if key not in data or not isinstance(data[key], kind):
        raise TaskError(f"{where}: '{key}' is missing or has the wrong type")
    return data[key]


def _pointer(data: Mapping[str, Json], where: str) -> str:
    pointer = str(_require(data, "pointer", str, where))
    if pointer and not pointer.startswith("/"):
        raise TaskError(f"{where}: '{pointer}' is not a JSON pointer")
    return pointer


def load_task(directory: Path, *, exact: bool = False) -> Task:
    """Read `task.yaml` of a task directory; `exact`, its fractional numbers as decimals."""
    path = directory / "task.yaml"
    if not path.is_file():
        raise TaskError(f"{directory} has no task.yaml")
    data = load_yaml(path.read_text(encoding="utf-8"), exact=exact)
    if not isinstance(data, dict):
        raise TaskError(f"{path} is not a mapping")
    where = str(path)
    family = str(_require(data, "family", str, where))
    if family not in FAMILIES:
        raise TaskError(f"{where}: unknown family '{family}'")
    outputs = cast("list[Json]", _require(data, "outputs", list, where))
    inexpressible = cast("list[Json]", data.get("inexpressible", []) or [])
    if any(language not in LANGUAGES for language in inexpressible):
        raise TaskError(f"{where}: 'inexpressible' names an unknown language")
    checks = data.get("checks")
    checks = {} if checks is None else checks
    if not isinstance(checks, dict):
        raise TaskError(f"{where}: 'checks' is not a mapping")
    assertions: list[Assertion] = []
    for item in cast("list[Json]", checks.get("assertions", []) or []):
        if not isinstance(item, dict):
            raise TaskError(f"{where}: an assertion is not a mapping")
        op = str(_require(item, "op", str, where))
        if op not in OPERATIONS:
            raise TaskError(f"{where}: unknown assertion operation '{op}'")
        if "default" in item and op != "equals":
            raise TaskError(f"{where}: only an assertion 'equals' has a default")
        assertions.append(
            Assertion(
                str(_require(item, "file", str, where)),
                _pointer(item, where),
                op,
                item.get("value"),
                str(item.get("because", "")),
                "default" in item,
                item.get("default"),
            )
        )
    behaviour: list[Behaviour] = []
    for item in cast("list[Json]", checks.get("behaviour", []) or []):
        if not isinstance(item, dict):
            raise TaskError(f"{where}: a behaviour entry is not a mapping")
        cases: list[Case] = []
        for case in cast("list[Json]", _require(item, "cases", list, where)):
            if not isinstance(case, dict):
                raise TaskError(f"{where}: a behaviour case is not a mapping")
            scope = case.get("scope", {}) or {}
            if not isinstance(scope, dict):
                raise TaskError(f"{where}: the scope of a behaviour case is not a mapping")
            error = case.get("error") is True
            if not error and "expect" not in case:
                raise TaskError(f"{where}: a behaviour case has neither 'expect' nor 'error'")
            cases.append(Case(scope, case.get("expect"), error))
        types = item.get("types", {}) or {}
        if not isinstance(types, dict):
            raise TaskError(f"{where}: the types of a behaviour entry are not a mapping")
        behaviour.append(
            Behaviour(
                str(_require(item, "file", str, where)),
                _pointer(item, where),
                types,
                tuple(cases),
            )
        )
    return Task(
        directory=directory,
        id=str(_require(data, "id", str, where)),
        family=family,
        title=str(data.get("title", "")),
        expressions=data.get("expressions") is True,
        outputs=tuple(str(o) for o in outputs),
        inexpressible=frozenset(str(x) for x in inexpressible),
        assertions=tuple(assertions),
        behaviour=tuple(behaviour),
    )
