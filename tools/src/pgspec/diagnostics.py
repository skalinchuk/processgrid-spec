"""Schema violations as diagnostics: a code and the JSON pointer of the instance location.

The mapping from JSON Schema keyword to code is data (``schemas/common/schema-diagnostics.json``).
The reduction of a validation outcome to a set of diagnostics is defined here and described
in ``tools/README.md``.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from jsonschema.exceptions import ValidationError

from pgspec.config import DIAGNOSTIC_CODE_PATTERN, DIAGNOSTICS_PATH
from pgspec.documents import DocumentError, JsonValue, load_document, pointer_of
from pgspec.findings import Code, Finding

_CODE = re.compile(DIAGNOSTIC_CODE_PATTERN)
_BRANCHING = ("anyOf", "oneOf")
# Keywords whose value maps names to schemas: a name after one of them is not a keyword.
_NAME_MAPS = ("properties", "patternProperties", "$defs", "dependentSchemas")


@dataclass(frozen=True, order=True)
class Diagnostic:
    """One schema violation: where in the instance, and which code."""

    pointer: str
    code: str
    message: str = field(default="", compare=False)

    def as_record(self) -> dict[str, JsonValue]:
        """Return the code and pointer as plain data."""
        return {"code": self.code, "pointer": self.pointer}


@dataclass(frozen=True)
class DiagnosticTable:
    """Codes for JSON Schema keywords, with a fallback for any other keyword."""

    keywords: Mapping[str, str]
    fallback: str
    titles: Mapping[str, str]

    def code_for(self, keyword: str | None) -> str:
        """Return the code of ``keyword``; ``None`` stands for a ``false`` schema."""
        return self.fallback if keyword is None else self.keywords.get(keyword, self.fallback)


class TableError(Exception):
    """The diagnostics table is missing or malformed."""

    def __init__(self, findings: list[Finding]) -> None:
        super().__init__(f"{len(findings)} problem(s) in the diagnostics table")
        self.findings = findings


def _table_problem(pointer: str, message: str) -> Finding:
    return Finding(DIAGNOSTICS_PATH, Code.DIAGNOSTICS_TABLE_INVALID, message, pointer=pointer)


def _titles(codes: JsonValue, problems: list[Finding]) -> dict[str, str]:
    titles: dict[str, str] = {}
    if not isinstance(codes, dict):
        problems.append(_table_problem("/codes", "must be an object of code to {title}"))
        return titles
    for code, entry in codes.items():
        title = entry.get("title") if isinstance(entry, dict) else None
        if not _CODE.match(code):
            problems.append(_table_problem(pointer_of(["codes", code]), "malformed code"))
        elif not isinstance(title, str) or not title.strip():
            problems.append(_table_problem(pointer_of(["codes", code]), "needs a title"))
        else:
            titles[code] = title
    return titles


def parse_table(data: JsonValue) -> DiagnosticTable:
    """Build the table from its JSON form; raise ``TableError`` listing every problem."""
    if not isinstance(data, dict):
        raise TableError([_table_problem("", "must be an object")])
    problems: list[Finding] = []
    titles = _titles(data.get("codes"), problems)
    keywords: dict[str, str] = {}
    raw_keywords = data.get("keywords")
    if not isinstance(raw_keywords, dict) or not raw_keywords:
        problems.append(_table_problem("/keywords", "must be a non-empty object"))
        raw_keywords = {}
    for keyword, code in raw_keywords.items():
        if isinstance(code, str) and code in titles:
            keywords[keyword] = code
        else:
            where = pointer_of(["keywords", keyword])
            problems.append(_table_problem(where, "must name a code defined under /codes"))
    fallback = data.get("fallback")
    if not isinstance(fallback, str) or fallback not in titles:
        problems.append(_table_problem("/fallback", "must name a code defined under /codes"))
        fallback = ""
    if problems:
        raise TableError(problems)
    return DiagnosticTable(keywords=keywords, fallback=fallback, titles=titles)


def load_table(root: Path) -> DiagnosticTable:
    """Load the diagnostics table of the repository at ``root``."""
    path = root / DIAGNOSTICS_PATH
    if not path.is_file():
        raise TableError([_table_problem("", "the diagnostics table is missing")])
    try:
        return parse_table(load_document(path))
    except DocumentError as error:
        raise TableError([error.finding(DIAGNOSTICS_PATH)]) from error


def _keyword(error: ValidationError) -> str | None:
    """Return the keyword a leaf error is attributed to.

    A failure of the schema under ``propertyNames`` is attributed to ``propertyNames``:
    the offending value is a property name, which has no instance location of its own.
    """
    trail = list(error.absolute_schema_path)
    for index, step in enumerate(trail[:-1]):
        if step == "propertyNames" and (index == 0 or trail[index - 1] not in _NAME_MAPS):
            return "propertyNames"
    keyword = error.validator
    return keyword if isinstance(keyword, str) else None


def _rules_branch_out(error: ValidationError) -> bool:
    """Tell whether a branch failure shows the branch was never meant for the instance.

    That is a ``type`` failure of the instance itself, or a ``const``/``enum`` failure of
    the instance or of one of its direct members (a discriminator such as ``kind``).
    """
    depth = len(error.relative_path)
    if error.validator == "type":
        return depth == 0
    return error.validator in ("const", "enum") and depth <= 1


def _reduce(error: ValidationError, table: DiagnosticTable) -> set[Diagnostic]:
    if error.validator in _BRANCHING and error.context:
        branches: dict[str | int, list[ValidationError]] = {}
        for child in error.context:
            # The first step of a child's schema path is the index of its branch.
            branch = child.relative_schema_path[0] if child.relative_schema_path else -1
            branches.setdefault(branch, []).append(child)
        candidates = [
            failures
            for failures in branches.values()
            if not any(_rules_branch_out(failure) for failure in failures)
        ]
        if len(candidates) == 1:
            reduced: set[Diagnostic] = set()
            for failure in candidates[0]:
                reduced |= _reduce(failure, table)
            return reduced
    pointer = pointer_of(error.absolute_path)
    keyword = _keyword(error)
    # The attribution to `propertyNames` comes first: under it a `false` schema forbids a
    # name, which is a violation of `propertyNames` like any other.
    if keyword != "propertyNames" and error.validator == "not" and error.validator_value == {}:
        # `not: {}` is how a `false` schema reaches the validator: nothing is allowed here.
        return {Diagnostic(pointer, table.code_for(None), "no value is allowed here")}
    return {Diagnostic(pointer, table.code_for(keyword), error.message)}


def reduce_errors(errors: Iterable[ValidationError], table: DiagnosticTable) -> list[Diagnostic]:
    """Reduce validation errors to a sorted list of distinct (pointer, code) diagnostics."""
    diagnostics: dict[tuple[str, str], Diagnostic] = {}
    for error in errors:
        for diagnostic in sorted(
            _reduce(error, table), key=lambda d: (d.pointer, d.code, d.message)
        ):
            diagnostics.setdefault((diagnostic.pointer, diagnostic.code), diagnostic)
    return sorted(diagnostics.values())
