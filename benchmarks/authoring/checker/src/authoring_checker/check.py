"""Checking a solution of a task: validity, the assertions and the behaviour of expressions."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from authoring_checker.assertions import OPERATIONS as MEANING_OPERATIONS
from authoring_checker.assertions import assertion_problem as meaning_problem
from authoring_checker.backends import PROCESSGRID, REFERENCE, serves
from authoring_checker.expressions.cel.evaluator import portable_regex
from authoring_checker.expressions.cel.nodes import path_of
from authoring_checker.inference import REQUIRED_NAMES, fits, kind_of_result
from authoring_checker.instances import Problem, problem
from authoring_checker.jsondata import Json, dumps, json_equal, load_yaml, resolve
from authoring_checker.languages import (
    LANGUAGES,
    Checked,
    ExpressionError,
    Language,
    language,
    plain_path_node,
)
from authoring_checker.report import JsonDiagnostic, make, sort_key
from authoring_checker.spec import READING_CODES, find_spec_root, validate_texts
from authoring_checker.static import Site, StaticResult, check_static
from authoring_checker.task import Assertion, Behaviour, Case, Task, load_task

MANIFEST_SUFFIXES = (".yaml", ".yml")
SCOPE_NAMES = ("input", "state", "steps")

type Member = Callable[[Json, Json], Problem | None]
"""Whether a value is valid against a schema: where and why it is not, or None when it is."""


UNDECIDED = "PGB007"
"""The code of what the checker could not decide."""


class UndecidedError(Exception):
    """The checker could not decide: what decides for it did not answer in time."""


def _state(failed: bool, undecided: bool) -> bool | None:
    """A check that failed is `False`; one that did not, but could not be decided, `None`."""
    if failed:
        return False
    return None if undecided else True


def undecided(error: Exception) -> str:
    """The message of `PGB007`: the checker, not the solution, failed to decide."""
    return f"The checker could not decide: {error}. This is not a mistake of the solution."


@dataclass(frozen=True)
class CheckResult:
    """The result of checking a solution.

    Each check is `True` when it passed, `False` when it failed, and `None` when the checker
    could not decide it (`PGB007`): what decides for it did not answer in time, and nothing
    failed that would have decided it anyway. A result with an undecided check is undecided: it
    proves neither that the solution solves the task nor that it does not.
    """

    solved: bool
    diagnostics: tuple[dict[str, Json], ...]
    checks: Mapping[str, bool | None]

    @property
    def undecided(self) -> bool:
        """Whether the checker could not decide a check."""
        return any(ok is None for ok in self.checks.values())

    def to_json(self) -> dict[str, Json]:
        """The result as JSON data."""
        return {
            "solved": self.solved,
            "undecided": self.undecided,
            "checks": cast("Json", dict(self.checks)),
            "diagnostics": list(self.diagnostics),
        }


@dataclass
class Validity:
    """The validity of a set of files: diagnostics, data and expression sites."""

    diagnostics: list[JsonDiagnostic] = field(default_factory=list[JsonDiagnostic])
    data: dict[str, Json] = field(default_factory=dict[str, Json])
    valid: set[str] = field(default_factory=set[str])
    static: StaticResult = field(default_factory=StaticResult)


def given_scopes(task: Task) -> dict[str, dict[str, Json]]:
    """The scopes the behaviour entries of a task give, by file, merged."""
    out: dict[str, dict[str, Json]] = {}
    for entry in task.behaviour:
        if entry.types:
            out.setdefault(entry.file, {}).update(entry.types)
    return out


def check_files(
    files: Mapping[str, str],
    language_name: str,
    spec_root: Path,
    scopes: Mapping[str, Mapping[str, Json]] | None = None,
) -> Validity:
    """Read, schema-validate and statically check the files of a package."""
    out = Validity()
    manifests = {p: text for p, text in files.items() if p.endswith(MANIFEST_SUFFIXES)}
    others = {p: text for p, text in files.items() if p not in manifests}
    reports = validate_texts(spec_root, manifests)
    unchecked: set[str] = set()
    for path in sorted(manifests):
        report = reports[path]
        for found in report.diagnostics:
            out.diagnostics.append(_schema_diagnostic(found, path, report.readable))
        if not report.readable:
            continue
        data = load_yaml(manifests[path])
        out.data[path] = data
        if report.diagnostics:
            metadata = data.get("metadata") if isinstance(data, dict) else None
            if isinstance(metadata, dict) and isinstance(metadata.get("name"), str):
                unchecked.add(str(metadata["name"]))
        else:
            out.valid.add(path)
    for path, text in others.items():
        if path.endswith(".json"):
            out.data.setdefault(path, _json_or_none(text))
    out.static = check_static(
        {p: out.data[p] for p in sorted(out.valid)},
        language(language_name),
        spec_root,
        files=others,
        unchecked_names=frozenset(unchecked),
        given_scopes=scopes,
    )
    out.diagnostics.extend(out.static.diagnostics)
    return out


def _json_or_none(text: str) -> Json:
    import json  # noqa: PLC0415 - only for the rare JSON file of a package

    try:
        return cast("Json", json.loads(text))
    except json.JSONDecodeError:
        return None


def _schema_diagnostic(found: dict[str, Json], source: str, readable: bool) -> JsonDiagnostic:
    if readable:
        return {
            "code": found["code"],
            "severity": found.get("severity", "error"),
            "pointer": found.get("pointer", ""),
            "source": source,
            "message": found.get("message", "The value is not valid under the schema."),
        }
    code = str(found.get("code"))
    line = found.get("line")
    message = str(found.get("message", "The file cannot be read."))
    if line is not None:
        message = f"Line {line}: {message}"
    return make(READING_CODES.get(code, "PGV001"), message, source, "")


def check_solution(
    task_dir: Path,
    language: str,
    files: Mapping[str, str],
    *,
    spec_root: Path | None = None,
    backend: str = REFERENCE,
) -> CheckResult:
    """Check the files a model returned for a task, in one expression language.

    `files` maps package-relative paths to text. Only the task's outputs are taken from it: a
    file that is not an output is ignored and never replaces a start file. An output that it
    does not give is missing (PGB001), whether or not a start file has its path.

    `backend` decides validity and the behaviour of expressions: `reference`, this checker, or
    `processgrid`, the Python engine of that name, for the languages it serves
    (`authoring_checker.backends`). The assertions are always this checker's.
    """
    if language not in LANGUAGES:
        raise ValueError(f"unknown language '{language}'")
    serves(backend, language)
    root = spec_root or find_spec_root(task_dir)
    if backend == PROCESSGRID:
        from authoring_checker.engine import EngineChecker  # noqa: PLC0415 - only for its backend

        # The engine's numbers are exact: so are the task's, from its text to the engine.
        task = load_task(task_dir, exact=True)
        return EngineChecker(task, language, root).check(task.start_files(), files)
    task = load_task(task_dir)
    return Checker(task, language, root).check(task.start_files(), files)


class Checker:
    """The checks of a task in one language; validity and behaviour by the reference checker."""

    exact = False
    """Whether the data of the checks holds its fractional numbers as decimals."""

    def __init__(self, task: Task, language_name: str, spec_root: Path) -> None:
        self.task = task
        self.language_name = language_name
        self.language: Language = language(language_name)
        self.spec_root = spec_root

    def check(self, start: Mapping[str, str], submitted: Mapping[str, str]) -> CheckResult:
        task = self.task
        if self.language_name in task.inexpressible:
            diagnostic = make(
                "PGB006",
                f"The task cannot be expressed in {self.language_name}; it counts as not solved.",
                task.outputs[0] if task.outputs else "task.yaml",
                "",
            )
            checks: dict[str, bool | None] = {
                "validity": False,
                "assertions": False,
                "behaviour": False,
            }
            return CheckResult(False, (diagnostic,), checks)
        missing = [
            make(
                "PGB001",
                f"The file '{path}' is required but was not returned.",
                path,
                "",
                fix=f"Return the file '{path}' as a fenced block with path={path}.",
            )
            for path in task.outputs
            if path not in submitted
        ]
        absent = {str(d["source"]) for d in missing}
        returned = {p: text for p, text in submitted.items() if p in task.outputs}
        files = {**start, **returned}
        validity = self.validity(files)
        # A start file in the place of a missing output keeps the package whole for the other
        # files, but it is not the model's answer: nothing is reported about it or checked in it.
        validity.diagnostics = [d for d in validity.diagnostics if d["source"] not in absent]
        for path in absent:
            validity.data.pop(path, None)
            validity.valid.discard(path)
        validity_diagnostics = sorted([*missing, *validity.diagnostics], key=sort_key)
        errors = [d for d in validity_diagnostics if d.get("severity") == "error"]
        unread = any(d.get("code") == UNDECIDED for d in errors)
        valid = _state(any(d.get("code") != UNDECIDED for d in errors), unread)
        assertions_ok: bool | None = None
        behaviour_ok: bool | None = None
        assertion_diagnostics: list[JsonDiagnostic] = []
        behaviour_diagnostics: list[JsonDiagnostic] = []
        # A package whose validity is not decided is not read: nothing else can be decided.
        if not unread:
            assertion_diagnostics, assertions_ok = self.assertions(validity)
            behaviour_diagnostics, behaviour_ok = self.behaviour(validity)
        diagnostics = _unique(
            [*validity_diagnostics, *assertion_diagnostics, *behaviour_diagnostics]
        )
        checks = {"validity": valid, "assertions": assertions_ok, "behaviour": behaviour_ok}
        solved = all(ok is True for ok in checks.values())
        return CheckResult(solved, tuple(diagnostics), checks)

    def validity(self, files: Mapping[str, str]) -> Validity:
        """Read, validate and statically check the package."""
        return check_files(files, self.language_name, self.spec_root, given_scopes(self.task))

    def member(self, value: Json, schema: Json) -> Problem | None:
        """Whether a value is valid against a schema of the package or the task: `Member`."""
        return problem(value, schema)

    # Assertions.

    def assertions(self, validity: Validity) -> tuple[list[JsonDiagnostic], bool | None]:
        """The diagnostics of the assertions, and the state of their check (`CheckResult`)."""
        out: list[JsonDiagnostic] = []
        failed = undecided_ = False
        for assertion in self.task.assertions:
            if assertion.file not in validity.data:
                failed = True
                continue
            try:
                if assertion.op in MEANING_OPERATIONS or assertion.has_default:
                    problem = meaning_problem(
                        assertion, validity.data, self.member, exact=self.exact
                    )
                else:
                    problem = _assertion_problem(assertion, validity.data[assertion.file])
            except UndecidedError as error:
                undecided_ = True
                out.append(make(UNDECIDED, undecided(error), assertion.file, assertion.pointer))
                continue
            if problem is not None:
                failed = True
                because = assertion.because.rstrip(".")
                out.append(
                    make(
                        "PGB002",
                        f"{because}: {problem}." if because else f"{problem}.",
                        assertion.file,
                        assertion.pointer,
                    )
                )
        return out, _state(failed, undecided_)

    # Behaviour.

    def behaviour(self, validity: Validity) -> tuple[list[JsonDiagnostic], bool | None]:
        """The diagnostics of the behaviour entries, and the state of their check.

        An entry whose diagnostics are all `PGB007` is undecided; any other diagnostic, or a
        failure already reported, decides it.
        """
        out: list[JsonDiagnostic] = []
        failed = undecided_ = False
        for entry in self.task.behaviour:
            found = self.behaviour_entry(entry, validity)
            if found is None:
                failed = True
                continue
            if any(d.get("code") != UNDECIDED for d in found):
                failed = True
            elif found:
                undecided_ = True
            out.extend(found)
        return out, _state(failed, undecided_)

    def behaviour_entry(self, entry: Behaviour, validity: Validity) -> list[JsonDiagnostic] | None:
        """The diagnostics of one entry; None when it fails for a reason already reported."""
        if entry.file not in validity.valid:
            return None
        present, value = resolve(validity.data[entry.file], entry.pointer)
        site = validity.static.sites.get((entry.file, entry.pointer))
        if not present or not isinstance(value, str) or site is None:
            return [
                make(
                    "PGB005",
                    "The location the task tests holds no expression.",
                    entry.file,
                    entry.pointer,
                )
            ]
        if site.scope is not None and not site.ok:
            return None
        if site.scope is None and not entry.types:
            return [
                make(
                    "PGB005",
                    "The scope of this expression is not known and the task gives no types.",
                    entry.file,
                    entry.pointer,
                )
            ]
        # The types the package declares come first: the task's types only stand in for the
        # scopes the checker does not derive, and never hide a contract of the model's own.
        schemas: dict[str, Json] = {**entry.types, **(site.scope or {})}
        for case in entry.cases:
            unfit = disagreement(case, schemas, self.member)
            if unfit is not None:
                return [make("PGB005", unfit, entry.file, entry.pointer)]
        out: list[JsonDiagnostic] = []
        for case in entry.cases:
            problem = self.run_case(site, schemas, case)
            if problem is not None:
                out.append(make(problem[0], problem[1], entry.file, entry.pointer))
        return out

    def run_case(self, site: Site, schemas: dict[str, Json], case: Case) -> tuple[str, str] | None:
        values = rename_item(dict(case.scope), schemas)
        narrowed = narrow(schemas, values)
        checked = self.language.check(site.value, narrowed)
        excused = site.member and checked.whole and checked.plain_path
        remaining = [d for d in checked.diagnostics if not (excused and d.code == "PGX205")]
        given = render(case.scope)
        if remaining:
            return (
                "PGB005",
                f"The case with {given} cannot be checked: {remaining[0].message}",
            )
        try:
            if checked.diagnostics:
                result, absent = _follow(checked, values)
            else:
                result, absent = self.language.evaluate(checked, narrowed, values), False
        except ExpressionError as failure:
            if case.error:
                return None
            return ("PGB004", f"With {given} the expression ends in an error: {failure}")
        if case.error:
            return ("PGB004", f"With {given} the expression gives {render(result)}, not an error.")
        if absent:
            return ("PGB003", f"With {given} the value is absent and the member is left out.")
        if site.deferred and site.required is not None:
            found = kind_of_result(result)
            if not fits(found, site.required):
                wanted = REQUIRED_NAMES[site.required]
                return (
                    "PGV023",
                    f"With {given} the expression gives {render(result)}, of the type {found}, "
                    f"but {wanted} is required here.",
                )
        if not json_equal(result, case.expect):
            return (
                "PGB003",
                f"With {given} the expression gives {render(result)}, "
                "which is not what the task requires.",
            )
        return None


def disagreement(case: Case, schemas: Mapping[str, Json], member: Member = problem) -> str | None:
    """Why the values of a case do not have the types of their scopes, or None when they do.

    Of `steps`, only the steps the scope declares are compared: a case may give more. `member`
    decides whether a value is valid against its type.
    """
    values = rename_item(dict(case.scope), schemas)
    for name, value in sorted(values.items()):
        schema = schemas.get(name)
        if schema is None:
            continue
        if name == "steps" and isinstance(schema, dict) and isinstance(value, dict):
            declared = schema.get("properties")
            declared = declared if isinstance(declared, dict) else {}
            pairs = [(f"steps.{k}", v, declared[k]) for k, v in value.items() if k in declared]
        else:
            pairs = [(name, value, schema)]
        for where, item, expected in pairs:
            found = member(item, expected)
            if found is not None:
                at = where + "".join(
                    f"[{t}]" if isinstance(t, int) else f".{t}" for t in _tokens(found.pointer)
                )
                return (
                    f"The case with {render(case.scope)} does not fit the types this package "
                    f"declares: at {at}, {found.reason}. The task's values are fixed; make the "
                    "declared types fit them."
                )
    return None


def _tokens(pointer: str) -> list[Json]:
    out: list[Json] = []
    for token in pointer.split("/")[1:]:
        text = token.replace("~1", "/").replace("~0", "~")
        out.append(int(text) if text.isdigit() else text)
    return out


def _follow(checked: Checked, values: Mapping[str, Json]) -> tuple[Json, bool]:
    """Evaluate a whole-value plain path by following it through the data."""
    expression = next(p for p in checked.parts if hasattr(p, "expression"))
    node = plain_path_node(str(getattr(expression, "expression", "")))
    path = path_of(node) if node is not None else None
    if path is None:  # pragma: no cover - a plain path always has one
        raise ExpressionError("not a plain path")
    current: Json = values.get(path[0])
    for kind, key in path[1]:
        if kind == "field" and isinstance(current, dict) and key in current:
            current = current[str(key)]
        elif kind == "index" and isinstance(current, list) and isinstance(key, int):
            if key >= len(current):
                raise ExpressionError(f"index {key} is out of range")
            current = current[key]
        else:
            return None, True
    return current, False


def rename_item(values: dict[str, Json], schemas: Mapping[str, Json]) -> dict[str, Json]:
    """Give the generic name `item` of a case the name the map step gives its item."""
    if "item" in values and "item" not in schemas:
        names = [n for n in schemas if n not in SCOPE_NAMES]
        if len(names) == 1:
            values[names[0]] = values.pop("item")
    return values


def narrow(schemas: Mapping[str, Json], values: Mapping[str, Json]) -> dict[str, Json]:
    """The schemas of the scopes a case gives; `steps` reduced to the steps it gives."""
    out: dict[str, Json] = {}
    for name in values:
        schema = schemas.get(name, {})
        steps = values[name]
        if name == "steps" and isinstance(schema, dict) and isinstance(steps, dict):
            properties = schema.get("properties")
            properties = properties if isinstance(properties, dict) else {}
            kept = {k: v for k, v in properties.items() if k in steps}
            schema = {**schema, "properties": kept, "required": cast("Json", sorted(kept))}
        out[name] = schema
    return out


def render(value: Json) -> str:
    return dumps(value, sort_keys=True)


def _assertion_problem(assertion: Assertion, document: Json) -> str | None:
    present, value = resolve(document, assertion.pointer)
    op = assertion.op
    if op == "absent":
        return f"{assertion.pointer} is present" if present else None
    if not present:
        return f"nothing is at {assertion.pointer}"
    if op == "exists":
        return None
    if op == "equals":
        return None if json_equal(value, assertion.value) else f"found {render(value)}"
    if op == "contains":
        return None if _contains(value, assertion.value) else f"found {render(value)}"
    if op == "matches":
        if not isinstance(value, str) or not isinstance(assertion.value, str):
            return f"found {render(value)}, not a string"
        if re.search(portable_regex(assertion.value), value) is None:
            return f"found {render(value)}"
        return None
    count = len(value) if isinstance(value, list | dict) else None
    if count == assertion.value:
        return None
    return f"found {count} items" if count is not None else f"found {render(value)}"


def _contains(value: Json, wanted: Json) -> bool:
    if isinstance(value, list):
        return any(json_equal(item, wanted) for item in value)
    if isinstance(value, str):
        return isinstance(wanted, str) and wanted in value
    return False


def _unique(items: list[JsonDiagnostic]) -> list[JsonDiagnostic]:
    seen: list[JsonDiagnostic] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen
