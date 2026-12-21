"""Diagnostics in the format of `schemas/common/diagnostic.schema.json`.

Every diagnostic the checker returns names the file it is about in `source` and the location in
`pointer`, and, for a mistake inside an expression, the part of the string in `span`.

Besides the codes of the specification, the checker reports the outcome of the benchmark's own
checks with codes of the area `B`, which belong to this benchmark and not to the specification:

- `PGB001` a file the task requires is not in the solution;
- `PGB002` a structural assertion of the task does not hold;
- `PGB003` an expression gives another value than the task requires for an input;
- `PGB004` an expression ends in an error for an input for which the task requires a value, or
  gives a value where it requires an error;
- `PGB005` the task's behaviour test cannot be run: its location holds no expression, or the
  scope of the expression is not known and the task gives no types;
- `PGB006` the language of the run cannot express the task;
- `PGB007` the checker could not decide: the engine of the `processgrid` backend did not answer
  within its deadline. It is a failure of the checker, not a mistake of the solution.
"""

from __future__ import annotations

from authoring_checker.expressions.common.diagnostics import Diagnostic
from authoring_checker.jsondata import Json

type JsonDiagnostic = dict[str, Json]


class _Unset:
    """The type of `_UNSET`, which marks a member of a diagnostic that is left out."""


_UNSET = _Unset()


def make(
    code: str,
    message: str,
    source: str,
    pointer: str,
    *,
    span: tuple[int, int] | None = None,
    expected: Json | _Unset = _UNSET,
    actual: Json | _Unset = _UNSET,
    fix: str | None = None,
    replacement: Json | _Unset = _UNSET,
    severity: str = "error",
) -> JsonDiagnostic:
    """Build a diagnostic."""
    out: JsonDiagnostic = {
        "code": code,
        "severity": severity,
        "pointer": pointer,
        "source": source,
        "message": message,
    }
    if span is not None:
        out["span"] = {"start": span[0], "end": span[1]}
    if not isinstance(expected, _Unset):
        out["expected"] = expected
    if not isinstance(actual, _Unset):
        out["actual"] = actual
    if fix is not None:
        fixed: dict[str, Json] = {"description": fix}
        if not isinstance(replacement, _Unset):
            fixed["replacement"] = {"pointer": pointer, "value": replacement}
        out["fix"] = fixed
    return out


def from_expression(found: Diagnostic, source: str, pointer: str) -> JsonDiagnostic:
    """A diagnostic of an expression, at the manifest string `pointer` of `source`."""
    out = found.to_json(pointer)
    rendered: JsonDiagnostic = {
        "code": out["code"],
        "severity": out["severity"],
        "pointer": pointer,
        "source": source,
        "span": {"start": found.start, "end": max(found.end, found.start)},
        "message": out["message"],
    }
    for key in ("expected", "actual", "fix"):
        if key in out:
            rendered[key] = out[key]
    return rendered


def sort_key(item: JsonDiagnostic) -> tuple[str, str, int, str]:
    """The order diagnostics are returned in: by file, location, offset and code."""
    span = item.get("span")
    start = span.get("start", 0) if isinstance(span, dict) else 0
    return (str(item.get("source", "")), str(item["pointer"]), int(str(start)), str(item["code"]))
