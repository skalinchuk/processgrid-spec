"""The task set judged by a backend: every kind of disagreement it counts, each seeded once."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import pytest

from authoring_checker.check import CheckResult
from authoring_checker.cli import main
from authoring_checker.jsondata import Json
from authoring_checker.taskset import Check, EmptyTaskSetError, judge_task_set, names_field

from .conftest import TASKS, write_task

OUTPUT = "processes/p.yaml"
FINE = CheckResult(True, (), {"validity": True, "assertions": True, "behaviour": True})


def _invalid(*diagnostics: dict[str, Json]) -> CheckResult:
    return CheckResult(
        False, diagnostics, {"validity": False, "assertions": True, "behaviour": True}
    )


def _diagnostic(code: str, pointer: str = "/spec/x", **more: Json) -> dict[str, Json]:
    return {
        "code": code,
        "severity": "error",
        "pointer": pointer,
        "source": OUTPUT,
        "message": "m",
        **more,
    }


FIELD = _diagnostic("PGX202", actual="hp")
CODED = _diagnostic("PGV013", "/spec/steps/a/uses")
BEHAVIOUR = CheckResult(
    False, (_diagnostic("PGB003"),), {"validity": True, "assertions": True, "behaviour": False}
)


def _task_set(tmp_path: Path, members: Mapping[str, tuple[str, Mapping[str, Json]]]) -> Path:
    """One task whose members are given by name: the text of the output and the expect.yaml.

    `reference` is the reference solution; a name starting `alt-` an alternative; every other a
    wrong solution.
    """
    files: dict[str, str] = {"prompt.md": "Do it.\n"}
    for name, (text, expectation) in members.items():
        if name == "reference":
            files[f"solutions/cel/{OUTPUT}"] = text
            continue
        folder = "alternatives" if name.startswith("alt-") else "wrong"
        files[f"{folder}/{name}/cel/{OUTPUT}"] = text
        files[f"{folder}/{name}/expect.yaml"] = json.dumps(expectation)
    task: dict[str, Json] = {
        "id": "t",
        "family": "create",
        "outputs": [OUTPUT],
        "inexpressible": ["jmespath"],
    }
    write_task(tmp_path / "tasks" / "create" / "t", task, files)
    return tmp_path / "tasks"


def _by_text(results: Mapping[str, CheckResult]) -> Check:
    """A stand-in for a check: the result of each solution, by the text of its output."""

    def check(_directory: Path, _language: str, files: Mapping[str, str]) -> CheckResult:
        return results[files[OUTPUT]]

    return check


def _problems(table: Mapping[str, Json]) -> dict[str, str]:
    rows = cast("list[dict[str, Json]]", table["tasks"])
    return {
        str(member["name"]): str(member["problem"])
        for row in rows
        for member in cast("list[dict[str, Json]]", row["members"])
        if member.get("problem") is not None
    }


def test_a_task_set_whose_verdicts_are_all_right_is_eligible(tmp_path: Path) -> None:
    tasks = _task_set(
        tmp_path,
        {
            "reference": ("ref", {}),
            "alt-other": ("alt", {"check": "none"}),
            "misspelt-field": ("field", {"check": "validity", "field": "hp"}),
            "coded": (
                "coded",
                {"check": "validity", "code": "PGV013", "pointer": "/spec/steps/a/uses"},
            ),
            "boundary": ("boundary", {"check": "behaviour"}),
        },
    )
    results = {
        "ref": FINE,
        "alt": FINE,
        "field": _invalid(FIELD),
        "coded": _invalid(CODED),
        "boundary": BEHAVIOUR,
    }
    table = judge_task_set(tasks, "cel", _by_text(results))
    summary = cast("dict[str, Json]", table["summary"])
    assert summary["disagreements"] == 0
    assert summary["eligible"] is True
    assert summary["solution"] == {"judged": 1, "agree": 1}
    assert summary["alternative"] == {"judged": 1, "agree": 1}
    assert summary["wrong"] == {"judged": 3, "agree": 3}
    assert summary["pairs"] == {"judged": 1, "agree": 1}


def test_every_kind_of_disagreement_is_counted_with_its_reason(tmp_path: Path) -> None:
    tasks = _task_set(
        tmp_path,
        {
            "reference": ("ref", {}),
            "alt-rejected": ("alt", {"check": "none"}),
            "accepted": ("accepted", {"check": "validity"}),
            "other-check": ("other", {"check": "assertions"}),
            "no-code": ("nocode", {"check": "validity", "code": "PGV013"}),
            "misspelt-field": ("field", {"check": "validity", "field": "hp"}),
            "no-check": ("nocheck", {}),
            "same-as-reference": ("same", {"check": "validity"}),
        },
    )
    shared = _diagnostic("PGV110", "/spec/dataset")
    results = {
        "ref": _invalid(shared),
        "alt": _invalid(shared),
        "accepted": FINE,
        "other": _invalid(_diagnostic("PGS005")),
        "nocode": _invalid(_diagnostic("PGS005")),
        "field": _invalid(_diagnostic("PGX202", actual="pH")),
        "nocheck": _invalid(_diagnostic("PGS005")),
        "same": _invalid(shared),
    }
    table = judge_task_set(tasks, "cel", _by_text(results))
    assert _problems(table) == {
        "reference": "it does not solve the task",
        "alt-rejected": "it does not solve the task",
        "accepted": "it solves the task",
        "other-check": "the check assertions passes it; it fails validity",
        "no-code": "no diagnostic PGV013",
        "misspelt-field": "no diagnostic names the misspelt field 'hp'",
        "no-check": "its expect.yaml names no check",
        "same-as-reference": (
            "the check validity fails the reference solution too, with the same diagnostics"
        ),
    }
    summary = cast("dict[str, Json]", table["summary"])
    assert summary["disagreements"] == 8
    assert summary["eligible"] is False
    assert summary["pairs"] == {"judged": 1, "agree": 0}


def test_an_empty_task_set_has_nothing_to_judge(tmp_path: Path) -> None:
    with pytest.raises(EmptyTaskSetError, match="holds no task"):
        judge_task_set(tmp_path, "cel", _by_text({}))


def test_a_task_set_inexpressible_in_the_language_has_nothing_to_judge(tmp_path: Path) -> None:
    tasks = _task_set(tmp_path, {"reference": ("ref", {})})
    with pytest.raises(EmptyTaskSetError, match=r"no task .* has a member in jmespath"):
        judge_task_set(tasks, "jmespath", _by_text({}))


@pytest.mark.parametrize(
    ("span", "named"),
    [(None, True), ({"start": 18, "end": 20}, True), ({"start": 3, "end": 5}, False)],
)
def test_a_span_must_cover_the_misspelt_field(span: Json, named: bool) -> None:
    files = {OUTPUT: "spec:\n  x: '${ steps.m.output.hp < 7 }'\n"}
    found = _diagnostic("PGX202", actual="hp")
    if span is not None:
        found["span"] = span
    assert names_field(found, files, "hp") is named
    assert names_field(_diagnostic("PGX202", message="The field 'hp' is unknown."), files, "hp")
    assert not names_field(
        {**found, "source": "other.yaml", "span": {"start": 0, "end": 1}}, files, "hp"
    )
    assert not names_field(
        {**found, "pointer": "/spec/y", "span": {"start": 0, "end": 1}}, files, "hp"
    )


def test_the_command_counts_and_exits_by_the_verdict(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["task-set", "--language", "cel", "--tasks", str(TASKS)]) == 0
    out = capsys.readouterr().out
    assert "task-set cel with reference: 3 tasks, 0 inexpressible" in out
    assert "solution 3 of 3" in out
    assert "0 disagreements" in out


def test_the_command_lists_disagreements(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tasks = _task_set(tmp_path, {"reference": ("not: [", {})})
    out_file = tmp_path / "table.json"
    assert (
        main(["task-set", "--language", "cel", "--tasks", str(tasks), "--out", str(out_file)]) == 1
    )
    out = capsys.readouterr().out
    assert "DISAGREES t solution reference: it does not solve the task" in out
    assert "1 disagreements" in out
    assert json.loads(out_file.read_text(encoding="utf-8"))["backend"] == "reference"


def test_the_command_fails_when_there_is_nothing_to_judge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["task-set", "--language", "cel", "--tasks", str(tmp_path)]) == 1
    assert "nothing to judge" in capsys.readouterr().out


def test_the_command_refuses_a_language_the_backend_does_not_serve(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["task-set", "--language", "jsonata", "--backend", "processgrid"])
    assert exit_.value.code == 2
    assert "serves cel" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exit_:
        main(
            [
                str(TASKS / "change" / "flag-acidic-vial"),
                "--language",
                "jsonata",
                "--backend",
                "processgrid",
            ]
        )
    assert exit_.value.code == 2
