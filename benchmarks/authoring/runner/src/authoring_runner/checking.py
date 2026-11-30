"""The call of the reference checker, injected so that another checker can stand in for it."""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from .jsonvalue import JsonObject, JsonValue, as_object, to_json

type CheckFunction = Callable[[Path, str, Mapping[str, str]], object]
"""``check_solution(task_dir, language, files)``; returns an object shaped as ``CheckResult``."""

CHECKER_MODULE = "authoring_checker"


class CheckerUnavailableError(RuntimeError):
    """The reference checker is not installed beside the runner."""


@dataclass(frozen=True)
class CheckOutcome:
    """The verdict of the checker on one answer, as plain data."""

    solved: bool
    checks: dict[str, bool]
    diagnostics: list[JsonValue]

    def to_json(self) -> JsonObject:
        """The outcome as JSON data."""
        return {
            "solved": self.solved,
            "checks": cast(JsonValue, dict(self.checks)),
            "diagnostics": self.diagnostics,
        }

    @staticmethod
    def from_json(value: JsonValue) -> CheckOutcome:
        """Read an outcome written by ``to_json``."""
        data = as_object(value, "check")
        checks = as_object(data.get("checks", {}), "check.checks")
        diagnostics = data.get("diagnostics", [])
        return CheckOutcome(
            solved=data.get("solved") is True,
            checks={k: v is True for k, v in checks.items()},
            diagnostics=diagnostics if isinstance(diagnostics, list) else [],
        )


def run_check(
    check: CheckFunction, task_dir: Path, language: str, files: Mapping[str, str]
) -> CheckOutcome:
    """Call the checker and copy its result into plain data."""
    result = check(task_dir, language, files)
    solved = getattr(result, "solved", None)
    if not isinstance(solved, bool):
        raise TypeError("the checker returned no boolean 'solved'")
    checks = to_json(getattr(result, "checks", {}))
    diagnostics = to_json(getattr(result, "diagnostics", ()))
    return CheckOutcome(
        solved=solved,
        checks={k: v is True for k, v in as_object(checks, "checks").items()},
        diagnostics=diagnostics if isinstance(diagnostics, list) else [],
    )


def load_reference_checker() -> CheckFunction:
    """``check_solution`` of the reference checker."""
    try:
        module = importlib.import_module(CHECKER_MODULE)
    except ImportError as error:
        raise CheckerUnavailableError(
            f"the reference checker ({CHECKER_MODULE}) is not installed in this environment"
        ) from error
    return cast(CheckFunction, module.check_solution)
