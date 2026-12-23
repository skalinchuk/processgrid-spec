"""A comparison needs one real recorded verdict for every cell it compares: an empty, duplicated,
missing or malformed row of the recorded scores fails it, naming the row, before anything is
checked or written. Each counterexample changes one row of an otherwise valid run."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from authoring_runner.jsonvalue import JsonObject, JsonValue, as_list, as_object, read_json

from .conftest import StubChecker
from .test_backends import _run, describe, preflight  # pyright: ignore[reportPrivateUsage]
from .test_run import run_cli

type Edit = Callable[[list[JsonValue]], list[JsonValue]]
CEL_ROW = "route-sample/big/cel"


def _index(rows: list[JsonValue], key: str = CEL_ROW) -> int:
    for index, row in enumerate(rows):
        data = as_object(row, "row")
        if f"{data['task']}/{data['model']}/{data['language']}" == key:
            return index
    raise AssertionError(key)


def _set(name: str, value: JsonValue) -> Edit:
    def edit(rows: list[JsonValue]) -> list[JsonValue]:
        index = _index(rows)
        rows[index] = {**as_object(rows[index], "row"), name: value}
        return rows

    return edit


def _drop(name: str) -> Edit:
    def edit(rows: list[JsonValue]) -> list[JsonValue]:
        index = _index(rows)
        rows[index] = {k: v for k, v in as_object(rows[index], "row").items() if k != name}
        return rows

    return edit


def _empty(rows: list[JsonValue]) -> list[JsonValue]:
    del rows
    return []


def _duplicate(rows: list[JsonValue]) -> list[JsonValue]:
    return [*rows, rows[_index(rows)]]


def _missing(rows: list[JsonValue]) -> list[JsonValue]:
    return [r for i, r in enumerate(rows) if i != _index(rows)]


def _not_object(rows: list[JsonValue]) -> list[JsonValue]:
    return [*rows, "route-sample"]


def _unplanned(rows: list[JsonValue]) -> list[JsonValue]:
    row = as_object(rows[_index(rows)], "row")
    return [*rows, {**row, "task": "no-such-task"}]


CASES: dict[str, tuple[Edit, str]] = {
    "empty": (_empty, "the table of cells is empty"),
    "duplicate": (_duplicate, f"{CEL_ROW} has more than one recorded verdict"),
    "missing": (_missing, f"1 cells have no recorded verdict: {CEL_ROW}"),
    "not an object": (_not_object, "is not an object"),
    "no key": (_drop("model"), "names no task, model and language"),
    "unplanned": (_unplanned, "no-such-task/big/cel is not a cell of the run's plan"),
    "solved missing": (_drop("solved"), f"verdict of {CEL_ROW} is malformed: solved is None"),
    "solved a string": (_set("solved", "true"), "solved is 'true', not a boolean"),
    "solved_first null": (_set("solved_first", None), "solved_first is None, not a boolean"),
    "rounds_used a boolean": (_set("rounds_used", True), "rounds_used is True, not a count"),
    "rounds_used negative": (_set("rounds_used", -1), "rounds_used is -1, not a count"),
    "rounds_used a fraction": (_set("rounds_used", 1.5), "rounds_used is 1.5, not a count"),
}


def _compare(results: Path, bench: Path, output: Path, checker: StubChecker) -> tuple[int, str]:
    code, out, _ = run_cli(
        "compare", "--results", str(results), "--bench", str(bench),
        "--backend", "processgrid", "--output", str(output),
        check=checker, describe=describe, preflight=preflight,
    )  # fmt: skip
    return code, out


@pytest.mark.parametrize("case", CASES.keys())
def test_a_comparison_without_one_real_verdict_per_cell_fails_by_name(
    tmp_path: Path, bench: Path, case: str
) -> None:
    edit, message = CASES[case]
    results = _run(tmp_path, bench)
    output = tmp_path / "comparison.json"
    # The run is valid as recorded: it compares.
    assert _compare(results, bench, output, StubChecker())[0] == 0
    output.unlink()

    path = results / "scores.json"
    scores: JsonObject = as_object(read_json(path), "scores")
    scores["cells"] = edit(list(as_list(scores["cells"], "cells")))
    path.write_text(json.dumps(scores), encoding="utf-8")
    checker = StubChecker()
    code, out = _compare(results, bench, output, checker)
    assert code == 1
    assert message in out
    assert "DIFFERS" not in out
    assert not output.exists()
    assert checker.calls == 0
