"""The call of the checker, injected so that another checker can stand in for it.

The checker has backends (`authoring_checker.backends`): `reference`, the checker itself, and
`processgrid`, the Python engine of that name, which checks the CEL arm; a run with it checks the
other arms with the reference checker. What checked a run is recorded in its `provenance.json`.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from .jsonvalue import JsonObject, JsonValue, as_object, to_json

type CheckFunction = Callable[[Path, str, Mapping[str, str]], object]
"""``check_solution(task_dir, language, files)``; returns an object shaped as ``CheckResult``."""

CHECKER_MODULE = "authoring_checker"
REFERENCE = "reference"
PROCESSGRID = "processgrid"
BACKENDS = (REFERENCE, PROCESSGRID)


UNDECIDED = "PGB007"
"""The code of a check the checker could not decide: its engine did not answer in time."""


class CheckerUnavailableError(RuntimeError):
    """The reference checker is not installed beside the runner."""


def _undecided(diagnostics: list[JsonValue]) -> bool:
    return any(isinstance(d, dict) and d.get("code") == UNDECIDED for d in diagnostics)


@dataclass(frozen=True)
class CheckOutcome:
    """The verdict of the checker on one answer, as plain data.

    An outcome is **undecided** when the checker could not decide a check of the answer: a
    diagnostic ``PGB007``, or a result that says so itself. An undecided outcome is no verdict:
    the answer is neither solved nor wrong until it is checked again.
    """

    solved: bool
    checks: dict[str, bool]
    diagnostics: list[JsonValue]
    undecided: bool = False

    def to_json(self) -> JsonObject:
        """The outcome as JSON data."""
        data: JsonObject = {
            "solved": self.solved,
            "checks": cast(JsonValue, dict(self.checks)),
            "diagnostics": self.diagnostics,
        }
        if self.undecided:
            data["undecided"] = True
        return data

    @staticmethod
    def from_json(value: JsonValue) -> CheckOutcome:
        """Read an outcome written by ``to_json``."""
        data = as_object(value, "check")
        checks = as_object(data.get("checks", {}), "check.checks")
        found = data.get("diagnostics", [])
        diagnostics = found if isinstance(found, list) else []
        return CheckOutcome(
            solved=data.get("solved") is True,
            checks={k: v is True for k, v in checks.items()},
            diagnostics=diagnostics,
            undecided=data.get("undecided") is True or _undecided(diagnostics),
        )


def run_check(
    check: CheckFunction, task_dir: Path, language: str, files: Mapping[str, str]
) -> CheckOutcome:
    """Call the checker and copy its result into plain data.

    The outcome is undecided when the result has a diagnostic ``PGB007``, an attribute
    ``undecided`` that is true, or a check whose value is None (a check not decided).
    """
    result = check(task_dir, language, files)
    solved = getattr(result, "solved", None)
    if not isinstance(solved, bool):
        raise TypeError("the checker returned no boolean 'solved'")
    checks = to_json(getattr(result, "checks", {}))
    found = to_json(getattr(result, "diagnostics", ()))
    diagnostics = found if isinstance(found, list) else []
    return CheckOutcome(
        solved=solved,
        checks={k: v is True for k, v in as_object(checks, "checks").items()},
        diagnostics=diagnostics,
        undecided=getattr(result, "undecided", False) is True
        or _undecided(diagnostics)
        or any(v is None for v in as_object(checks, "checks").values()),
    )


def _module(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ImportError as error:
        raise CheckerUnavailableError(
            f"the reference checker ({CHECKER_MODULE}) is not installed in this environment"
        ) from error


def load_reference_checker() -> CheckFunction:
    """``check_solution`` of the reference checker."""
    return cast(CheckFunction, _module(CHECKER_MODULE).check_solution)


def load_checker(backend: str) -> CheckFunction:
    """``check_solution`` with a backend: the languages it does not serve go to the reference."""
    if backend not in BACKENDS:
        raise CheckerUnavailableError(f"unknown backend {backend!r}; one of {', '.join(BACKENDS)}")
    check = load_reference_checker()
    if backend == REFERENCE:
        return check
    backends = _module(f"{CHECKER_MODULE}.backends")
    backend_for = cast(Callable[[str, str], str], backends.backend_for)
    full = cast(Callable[..., object], check)

    def checked(task_dir: Path, language: str, files: Mapping[str, str]) -> object:
        return full(task_dir, language, files, backend=backend_for(backend, language))

    return checked


def describe_checker(backend: str, bench: Path) -> JsonObject:
    """What checks a run with a backend, as its provenance records it.

    For ``processgrid``: the languages the engine checks, and the engine's name, version and the
    SHA-256 of its wheel, read from the pin of the backend project.
    """
    if backend == REFERENCE:
        return {"backend": REFERENCE}
    if backend not in BACKENDS:
        raise CheckerUnavailableError(f"unknown backend {backend!r}; one of {', '.join(BACKENDS)}")
    backends = _module(f"{CHECKER_MODULE}.backends")
    engine = _module(f"{CHECKER_MODULE}.engine")
    spec = _module(f"{CHECKER_MODULE}.spec")
    served = cast(dict[str, tuple[str, ...]], backends.SERVED)[backend]
    try:
        root = cast(Callable[[Path], Path], spec.find_spec_root)(bench)
        project = cast(Callable[[Path], Path], engine.project_of)(root)
        pin = cast(Callable[[Path], Any], engine.read_pin)(project)
    except Exception as error:  # the checker's error of a pin that cannot be read
        raise CheckerUnavailableError(str(error)) from error
    data = cast(JsonValue, pin.to_json())
    return {"backend": backend, "languages": list(served), "engine": data}


def checker_errors() -> tuple[type[Exception], ...]:
    """The errors that say a checker cannot be used: ``CheckerUnavailableError``, and the
    ``BackendError`` the checker raises for an engine that cannot be used, when the checker is
    installed."""
    try:
        engine = importlib.import_module(f"{CHECKER_MODULE}.engine")
    except ImportError:
        return (CheckerUnavailableError,)
    found = getattr(engine, "BackendError", None)
    if isinstance(found, type) and issubclass(found, Exception):
        return (CheckerUnavailableError, found)
    return (CheckerUnavailableError,)


def preflight_checker(backend: str, bench: Path) -> JsonObject:
    """Make sure the checker of a backend can check answers here, before anything is paid for.

    For ``reference``: the checker is installed. For ``processgrid``: the engine of the checkout's
    backend project is usable, its wheel present with the SHA-256 the lock pins; it starts, and
    the version it reports is the pinned one. The engine stays started for the checks that
    follow. Returns what the engine says of itself (``describe``); raises
    ``CheckerUnavailableError`` naming the cause otherwise.
    """
    load_checker(backend)
    if backend == REFERENCE:
        return {"backend": REFERENCE}
    engine = _module(f"{CHECKER_MODULE}.engine")
    spec = _module(f"{CHECKER_MODULE}.spec")
    try:
        root = cast(Callable[[Path], Path], spec.find_spec_root)(bench)
        running = cast(Callable[[Path], Any], engine.engine_for)(root)
        described = cast(JsonValue, running.call("describe", None))
    except Exception as error:  # the checker's errors of a pin, a wheel or a process
        raise CheckerUnavailableError(
            f"the {backend} backend cannot check answers here: {error}"
        ) from error
    return {"backend": backend, "engine": to_json(described)}


def engine_revision(checker: JsonObject, ready: JsonObject) -> JsonObject:
    """What checked a comparison: ``checker``, as ``describe_checker`` gives it, with the
    revision of the engine: the version and the SHA-256 of its wheel, which the pin gives, and
    ``revision``, the revision of the engine's sources as the running engine reports it in its
    ``describe`` (a string ``revision``), or None when it reports none."""
    engine = checker.get("engine")
    if not isinstance(engine, dict):
        return checker
    described = ready.get("engine")
    reported = described.get("revision") if isinstance(described, dict) else None
    revision: JsonValue = reported if isinstance(reported, str) and reported else None
    return {**checker, "engine": {**engine, "revision": revision}}
