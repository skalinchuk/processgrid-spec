"""The task set judged by one backend in one language: the eligibility of a checker.

A checker is eligible to score an arm when every reference solution the arm can express solves
its task, every accepted alternative solves it too, and every wrong solution is rejected by the
check its `expect.yaml` names — with the diagnostic code it names, at its pointer, and for the
paired control `misspelt-field` with a diagnostic that names the misspelt field. Every member of
every task directory is judged; a member whose verdict is not the one the task set requires is a
disagreement, listed with the reason. A member the checker could not decide (`PGB007`) is a
disagreement whatever its `expect.yaml` names, counted and marked as undecided: a check that was
not decided proves no rejection. The cause of a disagreement — the backend or the task — is
for a person to decide; the table gives what is needed to decide it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import cast

from authoring_checker.check import CheckResult, check_solution
from authoring_checker.jobs import CONTROL, task_directories
from authoring_checker.jsondata import Json, load_yaml, resolve
from authoring_checker.task import Task, load_task, read_tree

SOLUTION = "solution"
ALTERNATIVE = "alternative"
WRONG = "wrong"
KINDS = (SOLUTION, ALTERNATIVE, WRONG)

type Check = Callable[[Path, str, Mapping[str, str]], CheckResult]


class EmptyTaskSetError(ValueError):
    """A task set with nothing to judge."""


def judge_task_set(tasks: Path | Sequence[Path], language: str, check: Check) -> dict[str, Json]:
    """Judge every member of every task in `language` with `check`: of every task below `tasks`
    when it is a directory, or of the task directories it lists, such as those of a revision.

    Raises `EmptyTaskSetError` when there is no task, or no member in the language.
    """
    directories = list(task_directories(tasks)) if isinstance(tasks, Path) else list(tasks)
    where = str(tasks) if isinstance(tasks, Path) else "the list of task directories"
    if not directories:
        raise EmptyTaskSetError(f"{where} holds no task")
    rows: list[Json] = []
    undecided = 0
    counts = {kind: {"judged": 0, "agree": 0} for kind in KINDS}
    pairs = {"judged": 0, "agree": 0}
    inexpressible = 0
    for directory in directories:
        task = load_task(directory)
        if language in task.inexpressible:
            inexpressible += 1
            rows.append({"task": task.id, "inexpressible": True, "members": []})
            continue
        members: list[Json] = []
        reference: CheckResult | None = None
        for kind, name, files, expectation in _members(task, language):
            result = check(directory, language, files)
            reference = reference or result
            problem = _problem(result, expectation, files, reference)
            counts[kind]["judged"] += 1
            counts[kind]["agree"] += problem is None
            if name == CONTROL:
                pairs["judged"] += 1
                pairs["agree"] += problem is None
            row: dict[str, Json] = {
                "kind": kind,
                "name": name,
                "expect": cast("Json", expectation),
                "agrees": problem is None,
                "checks": cast("Json", dict(result.checks)),
            }
            if result.undecided:
                row["undecided"] = True
                undecided += 1
            if problem is not None:
                row["problem"] = problem
                row["diagnostics"] = list(result.diagnostics)
            members.append(row)
        rows.append({"task": task.id, "inexpressible": False, "members": members})
    judged = sum(c["judged"] for c in counts.values())
    if judged == 0:
        raise EmptyTaskSetError(f"no task of {where} has a member in {language}")
    disagreements = judged - sum(c["agree"] for c in counts.values())
    return {
        "formatVersion": 1,
        "language": language,
        "summary": {
            "tasks": len(directories),
            "inexpressible": inexpressible,
            **{kind: cast("Json", value) for kind, value in counts.items()},
            "pairs": cast("Json", pairs),
            "disagreements": disagreements,
            "undecided": undecided,
            "eligible": disagreements == 0,
        },
        "tasks": rows,
    }


def _members(task: Task, language: str) -> list[tuple[str, str, dict[str, str], dict[str, Json]]]:
    """The reference solution, the alternatives and the wrong solutions of a task in a language."""
    reference = task.solution(language)
    out: list[tuple[str, str, dict[str, str], dict[str, Json]]] = [
        (SOLUTION, "reference", reference, {"check": "none"})
    ]
    for kind, folder in ((ALTERNATIVE, "alternatives"), (WRONG, "wrong")):
        base = task.directory / folder
        if not base.is_dir():
            continue
        for member in sorted(p for p in base.iterdir() if p.is_dir()):
            if not (member / language).is_dir():
                continue
            expectation = _expectation(member / "expect.yaml")
            files = {**reference, **read_tree(member / language)}
            out.append((kind, member.name, files, expectation))
    return out


def _expectation(path: Path) -> dict[str, Json]:
    if not path.is_file():
        return {}
    data = load_yaml(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _problem(
    result: CheckResult,
    expectation: Mapping[str, Json],
    files: Mapping[str, str],
    reference: CheckResult,
) -> str | None:
    """Why a verdict is not the one the task set requires, or None when it is.

    A wrong solution is rejected by its check only for a mistake of its own: when the check
    fails the reference solution too, it must report a diagnostic that the reference does not.
    """
    if result.undecided:
        names = ", ".join(name for name, ok in result.checks.items() if ok is None)
        return f"undecided: the checker could not decide {names} (PGB007)"
    check = expectation.get("check")
    if check == "none":
        return None if result.solved else "it does not solve the task"
    if not isinstance(check, str):
        return "its expect.yaml names no check"
    if result.solved:
        return "it solves the task"
    if result.checks.get(check) is not False:
        failed = ", ".join(name for name, ok in result.checks.items() if not ok)
        return f"the check {check} passes it; it fails {failed}"
    if reference.checks.get(check) is False and all(
        d in reference.diagnostics for d in result.diagnostics
    ):
        return f"the check {check} fails the reference solution too, with the same diagnostics"
    code = expectation.get("code")
    pointer = expectation.get("pointer")
    if isinstance(code, str) and not any(
        d.get("code") == code and (pointer is None or d.get("pointer") == pointer)
        for d in result.diagnostics
    ):
        where = f" at {pointer}" if isinstance(pointer, str) else ""
        return f"no diagnostic {code}{where}"
    field = expectation.get("field")
    if isinstance(field, str) and not any(names_field(d, files, field) for d in result.diagnostics):
        return f"no diagnostic names the misspelt field '{field}'"
    return None


def names_field(diagnostic: Mapping[str, Json], files: Mapping[str, str], field: str) -> bool:
    """Whether a diagnostic names a field: in its `actual` or its message, and, when it has a
    span, with the span over the field in the string at its pointer."""
    named = diagnostic.get("actual") == field or f"'{field}'" in str(diagnostic.get("message"))
    if not named:
        return False
    span = diagnostic.get("span")
    if not isinstance(span, dict):
        return True
    text = files.get(str(diagnostic.get("source")))
    if text is None:
        return False
    present, value = resolve(load_yaml(text), str(diagnostic.get("pointer")))
    if not present or not isinstance(value, str):
        return False
    start, end = int(str(span.get("start"))), int(str(span.get("end")))
    return field in value[max(start, 0) : max(end, 0)]


def checker_of(backend: str, spec_root: Path) -> Check:
    """`check_solution` with a backend, as a `Check`."""

    def check(directory: Path, language: str, files: Mapping[str, str]) -> CheckResult:
        return check_solution(directory, language, files, spec_root=spec_root, backend=backend)

    return check
