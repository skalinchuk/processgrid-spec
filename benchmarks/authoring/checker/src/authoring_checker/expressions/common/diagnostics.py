"""Diagnostics of expressions, in the diagnostic format of the specification.

A diagnostic is first produced relative to the text of one expression: its span is a pair of
zero-based code-point offsets into that text, and its replacement, when there is one, is the
whole corrected expression. The embedding layer then shifts the span to the manifest string and
turns the replacement into the corrected manifest string.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None


@dataclass(frozen=True)
class Diagnostic:
    """One finding about an expression."""

    code: str
    message: str
    start: int
    end: int
    expected: Json = None
    actual: Json = None
    fix: str | None = None
    replacement: str | None = None
    has_expected: bool = False
    has_actual: bool = False

    def shifted(self, offset: int, whole: str | None) -> Diagnostic:
        """Return the diagnostic moved by `offset`, with the replacement embedded in `whole`.

        `whole` is the manifest string with the placeholder NUL character where the corrected
        expression goes; `None` keeps the replacement as it is.
        """
        replacement = self.replacement
        if replacement is not None and whole is not None:
            replacement = whole.replace("\x00", replacement)
        return replace(
            self, start=self.start + offset, end=self.end + offset, replacement=replacement
        )

    def to_json(self, pointer: str = "") -> dict[str, Json]:
        """Render the diagnostic in the format of `schemas/common/diagnostic.schema.json`."""
        out: dict[str, Json] = {
            "code": self.code,
            "severity": "error",
            "pointer": pointer,
            "message": f"{self.message} (at offset {self.start})",
        }
        if self.has_expected:
            out["expected"] = self.expected
        if self.has_actual:
            out["actual"] = self.actual
        if self.fix is not None:
            fix: dict[str, Json] = {"description": self.fix}
            if self.replacement is not None:
                fix["replacement"] = {"pointer": pointer, "value": self.replacement}
            out["fix"] = fix
        return out


class Missing:
    """The type of `MISSING`, which marks a member of a diagnostic that is left out."""


MISSING = Missing()


def diagnostic(
    code: str,
    message: str,
    span: tuple[int, int],
    *,
    expected: Json | Missing = MISSING,
    actual: Json | Missing = MISSING,
    fix: str | None = None,
    replacement: str | None = None,
) -> Diagnostic:
    """Build a diagnostic; `expected` and `actual` are left out unless given."""
    return Diagnostic(
        code=code,
        message=message,
        start=span[0],
        end=span[1],
        expected=None if isinstance(expected, Missing) else expected,
        actual=None if isinstance(actual, Missing) else actual,
        fix=fix,
        replacement=replacement,
        has_expected=not isinstance(expected, Missing),
        has_actual=not isinstance(actual, Missing),
    )


def splice(text: str, start: int, end: int, new: str) -> str:
    """Return `text` with the code points from `start` to `end` replaced by `new`."""
    return text[:start] + new + text[end:]


def closest(name: str, candidates: list[str] | set[str] | frozenset[str]) -> str | None:
    """Return the candidate most similar to `name`, if one is close enough to be a typo."""
    best: tuple[int, str] | None = None
    limit = 1 if len(name) <= 3 else 2
    for candidate in sorted(candidates):
        distance = _osa_distance(name.lower(), candidate.lower())
        if distance <= limit and (best is None or distance < best[0]):
            best = (distance, candidate)
    return None if best is None else best[1]


def _osa_distance(a: str, b: str) -> int:
    """Optimal string alignment distance: edits, with adjacent transpositions counted once."""
    rows = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        rows[i][0] = i
    for j in range(len(b) + 1):
        rows[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            rows[i][j] = min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                rows[i][j] = min(rows[i][j], rows[i - 2][j - 2] + 1)
    return rows[len(a)][len(b)]


def js(items: Iterable[str]) -> Json:
    """A list of strings as JSON data."""
    out: list[Json] = list(items)
    return out
