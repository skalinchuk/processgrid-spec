"""Loading the intents and running each of their expressions in its language."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import yaml

from expressions.cel import api as cel
from expressions.cel import celtypes
from expressions.common.diagnostics import Diagnostic, Json
from expressions.common.jsonequal import json_equal
from expressions.jmespath import adapter as jmespath
from expressions.jsonata import adapter as jsonata

INTENTS = Path(__file__).resolve().parent.parent / "intents"
LANGUAGES = ("cel", "jsonata", "jmespath")


@dataclass(frozen=True)
class Intent:
    """One intent: typed variables, the expected outcome, and an entry per language."""

    id: str
    behaviour: int
    description: str
    variables: dict[str, dict[str, Json]]
    expect: dict[str, Json]
    entries: dict[str, dict[str, Json]]
    path: Path
    more_cases: tuple[dict[str, Json], ...] = ()

    @property
    def schemas(self) -> dict[str, Json]:
        """The schema of each variable."""
        return {name: v["type"] for name, v in self.variables.items()}

    @property
    def values(self) -> dict[str, Json]:
        """The value of each variable."""
        return {name: v["value"] for name, v in self.variables.items()}

    @property
    def cases(self) -> list[tuple[dict[str, Json], Json]]:
        """Every case of a value intent: the values of the variables and the expected value.

        The first case is the one given with the variables and `expect`; the others are listed
        under `cases`, each with the values of the variables it changes. An expression is a
        solution of the intent only if it gives the expected value in every case.
        """
        out = [(self.values, self.expect.get("value"))]
        for case in self.more_cases:
            changed = cast("dict[str, Json]", case["values"])
            out.append(({**self.values, **changed}, case["value"]))
        return out

    def expressible(self, language: str) -> bool:
        """Whether the language has an expression for the intent."""
        return self.entries[language].get("expressible", True) is not False


def load(path: Path) -> Intent:
    """Read one intent file."""
    data = cast("dict[str, Json]", yaml.safe_load(path.read_text(encoding="utf-8")))
    return Intent(
        id=str(data["id"]),
        behaviour=int(cast("int", data["behaviour"])),
        description=str(data["description"]),
        variables=cast("dict[str, dict[str, Json]]", data["variables"]),
        expect=cast("dict[str, Json]", data["expect"]),
        entries={name: cast("dict[str, Json]", data[name]) for name in LANGUAGES},
        path=path,
        more_cases=tuple(cast("list[dict[str, Json]]", data.get("cases", []))),
    )


def load_all() -> list[Intent]:
    """Read every intent, in the order of their file names."""
    return [load(path) for path in sorted(INTENTS.glob("*.yaml"))]


@dataclass(frozen=True)
class Result:
    """What running one language's entry of an intent gave."""

    status: str  # "pass", "fail", "inexpressible", "not-detected"
    detail: str = ""


def run(intent: Intent, language: str) -> Result:
    """Run the entry of one language and compare it with the expectation."""
    entry = intent.entries[language]
    if not intent.expressible(language):
        return Result("inexpressible", str(entry.get("note", "")))
    if language == "cel":
        return _run_cel(intent, entry)
    module = jsonata if language == "jsonata" else jmespath
    return _run_library(intent, entry, module.evaluate, module.check_names)


def run_naive(intent: Intent, language: str) -> Json:
    """Evaluate the naive expression recorded for a language, such as 0.1 + 0.2 == 0.3."""
    naive = cast("dict[str, Json]", intent.entries[language]["naive"])
    expression = str(naive["expression"])
    if language == "cel":
        checked = cel.check(expression, intent.schemas)
        assert checked.ok, checked.diagnostics
        outcome = cel.run(checked, intent.schemas, intent.values)
        assert outcome.error is None
        return outcome.value
    evaluate = jsonata.evaluate if language == "jsonata" else jmespath.evaluate
    return evaluate(expression, intent.values)


def _codes(diagnostics: list[Diagnostic]) -> list[str]:
    return [d.code for d in diagnostics]


def _run_cel(intent: Intent, entry: Mapping[str, Json]) -> Result:
    expect = intent.expect
    if "template" in entry:
        manifest = cel.check_manifest_string(str(entry["template"]), intent.schemas)
        if manifest.diagnostics:
            return Result("fail", f"diagnostics {_codes(manifest.diagnostics)}")
        found_type = "string"
        outcomes = [
            (cel.run_manifest_string(manifest, intent.schemas, values), expected)
            for values, expected in intent.cases
        ]
    else:
        checked = cel.check(str(entry["expression"]), intent.schemas)
        if expect["outcome"] == "type-error":
            codes = _codes(checked.diagnostics)
            if expect["code"] in codes:
                return Result("pass", f"reported {codes}")
            return Result("fail", f"expected {expect['code']}, reported {codes}")
        if not checked.ok:
            return Result("fail", f"diagnostics {_codes(checked.diagnostics)}")
        found_type = celtypes.name(checked.type)
        outcomes = [
            (cel.run(checked, intent.schemas, values), expected)
            for values, expected in intent.cases
        ]
    if "celType" in expect and expect["celType"] != found_type:
        return Result("fail", f"type {found_type}, expected {expect['celType']}")
    for i, (outcome, expected) in enumerate(outcomes):
        if outcome.error is not None:
            error = outcome.error
            return Result("fail", f"case {i}: evaluation error {error.code}: {error.message}")
        if not json_equal(outcome.value, expected):
            return Result("fail", f"case {i}: value {outcome.value!r}, expected {expected!r}")
    return Result("pass")


def _run_library(
    intent: Intent,
    entry: Mapping[str, Json],
    evaluate: Callable[[str, Mapping[str, Json]], Json],
    check_names: Callable[[str, Mapping[str, Json]], list[Diagnostic]],
) -> Result:
    expression = str(entry["expression"])
    names = check_names(expression, intent.schemas)
    if intent.expect["outcome"] == "type-error":
        claim = entry.get("staticCheck")
        detected = intent.expect["code"] in _codes(names)
        if claim == "detected":
            return Result("pass" if detected else "fail", f"names check reported {_codes(names)}")
        if detected:
            return Result("fail", "claimed not detected, but the names check reports it")
        return Result("not-detected", str(entry.get("note", "")))
    if names:
        return Result("fail", f"names check reported {[d.message for d in names]}")
    for i, (values, expected) in enumerate(intent.cases):
        try:
            value = evaluate(expression, values)
        except (jsonata.JsonataError, jmespath.JmespathError) as error:
            return Result("fail", f"case {i}: error: {error}")
        if not json_equal(value, expected):
            return Result("fail", f"case {i}: value {value!r}, expected {expected!r}")
    return Result("pass")
