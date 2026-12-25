"""The paired controls of every task: the Python column of the eligibility table.

The table has one cell for every task of the task set and every language, enumerated from the
task directories themselves and never from the jobs, so that a task without jobs cannot drop out
of it. Each cell is exactly one of:

- `pair`: the reference solution holds an expression and the task has the control
  `wrong/misspelt-field/<language>/` with its field; the pair is judged from the expression jobs
  (`authoring_checker.jobs`) and passes or fails;
- `inexpressible`: not applicable, the task declares the language inexpressible;
- `no-expression`: not applicable, the output files of the reference solution hold no `${`;
- `missing`: the reference solution holds an expression but the control is missing; it counts
  against eligibility.

A language passes the pair of a task when no job of the reference solution has a diagnostic, and,
before anything is evaluated, a job of the wrong solution has a diagnostic that names the
misspelt field in its `actual` or its message and, when it has a span, covers the field with it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from authoring_checker import __version__
from authoring_checker.jobs import (
    CONTROL,
    Job,
    directories_of,
    has_expression,
    judge,
    names_field,
)
from authoring_checker.jsondata import Json
from authoring_checker.languages import IMPLEMENTATIONS, LANGUAGES
from authoring_checker.task import Task, load_task

PAIR = "pair"
INEXPRESSIBLE = "inexpressible"
NO_EXPRESSION = "no-expression"
MISSING = "missing"
CATEGORIES = (PAIR, INEXPRESSIBLE, NO_EXPRESSION, MISSING)
# The members of the summary that count the cells of each category.
COUNTS = {
    PAIR: "pairs",
    INEXPRESSIBLE: "inexpressible",
    NO_EXPRESSION: "noExpression",
    MISSING: "missing",
}


@dataclass(frozen=True)
class Cell:
    """The category of one task in one language, decided from the task directory alone."""

    task: str
    language: str
    category: str
    field: str | None = None


def category(task: Task, language: str) -> Cell:
    """The category of the cell of a task and a language."""
    if language in task.inexpressible:
        return Cell(task.id, language, INEXPRESSIBLE)
    if not has_expression(task, language):
        return Cell(task.id, language, NO_EXPRESSION)
    field = task.wrong_expectation(CONTROL).get("field")
    if not task.wrong(CONTROL, language) or not isinstance(field, str) or not field:
        return Cell(task.id, language, MISSING)
    return Cell(task.id, language, PAIR, field)


def matrix(tasks: Path | Sequence[Path]) -> list[Cell]:
    """Every cell of the table: every task of the task set in every language, the tasks below a
    directory or the task directories given."""
    return [
        category(load_task(directory), language)
        for directory in directories_of(tasks)
        for language in LANGUAGES
    ]


def pair(jobs: Sequence[Job], language: str) -> dict[str, Json]:
    """Judge the paired control of one task in one language from its jobs."""
    reference = [j for j in jobs if j["solution"] == "reference"]
    wrong = [j for j in jobs if j["solution"] == CONTROL]
    problems: list[str] = []
    reference_diagnostics = [d for job in reference for d in judge(job)]
    if not reference:
        problems.append("the reference solution holds no expression")
    if reference_diagnostics:
        problems.append("a job of the reference solution has a diagnostic")
    fields = {str(j["expectMisspelt"]) for j in wrong if isinstance(j["expectMisspelt"], str)}
    field = next(iter(fields)) if len(fields) == 1 else None
    wrong_diagnostics: list[Json] = []
    named = False
    for job in wrong:
        for diagnostic in judge(job):
            wrong_diagnostics.append(diagnostic)
            named = named or (isinstance(field, str) and names_field(diagnostic, job, field))
    if not isinstance(field, str):
        problems.append(f"the task has no control wrong/{CONTROL}/{language} with a field")
    elif not named:
        problems.append(f"no diagnostic names the misspelt field '{field}'")
    out: dict[str, Json] = {
        "category": PAIR,
        "pass": not problems,
        "reference": {"jobs": len(reference), "diagnostics": cast("Json", reference_diagnostics)},
        "wrong": {
            "jobs": len(wrong),
            "field": field,
            "named": named,
            "diagnostics": wrong_diagnostics,
        },
    }
    if problems:
        out["problems"] = cast("Json", problems)
    return out


def _not_measured(cell: Cell) -> dict[str, Json]:
    if cell.category == INEXPRESSIBLE:
        return {"category": INEXPRESSIBLE, "pass": None, "inexpressible": True}
    if cell.category == NO_EXPRESSION:
        return {"category": NO_EXPRESSION, "pass": None}
    return {
        "category": MISSING,
        "pass": False,
        "problems": [
            f"the reference solution holds an expression, but the task has no control "
            f"wrong/{CONTROL}/{cell.language} with a field"
        ],
    }


def eligibility(
    jobs: Sequence[Job], cells: Sequence[Cell], revision: int | None = None
) -> dict[str, Json]:
    """The table: one cell for every task and language, with the counts of each category; it
    names the revision of the task set when one is given."""
    summary = {
        language: {"cells": 0, "passed": 0, **dict.fromkeys(COUNTS.values(), 0)}
        for language in LANGUAGES
    }
    rows: dict[str, dict[str, Json]] = {}
    for cell in cells:
        if cell.category == PAIR:
            mine = [j for j in jobs if j["task"] == cell.task and j["language"] == cell.language]
            judged = pair(mine, cell.language)
        else:
            judged = _not_measured(cell)
        rows.setdefault(cell.task, {})[cell.language] = judged
        counts = summary[cell.language]
        counts["cells"] += 1
        counts[COUNTS[cell.category]] += 1
        counts["passed"] += 1 if cell.category == PAIR and judged["pass"] is True else 0
    head: dict[str, Json] = {} if revision is None else {"revision": revision}
    return {
        "formatVersion": 2,
        **head,
        "ecosystem": "python",
        "checker": {"name": "authoring-checker", "version": __version__},
        "implementations": cast("Json", dict(IMPLEMENTATIONS)),
        "summary": {
            language: {
                **counts,
                "allPassed": counts["pairs"] > 0
                and counts["passed"] == counts["pairs"]
                and counts["missing"] == 0,
            }
            for language, counts in summary.items()
        },
        "tasks": [{"task": task, "languages": languages} for task, languages in rows.items()],
    }
