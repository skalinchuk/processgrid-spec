"""The assertions of a task that test what a value means rather than how it is written.

`equals` compares a value as JSON data, which is right for a value that has one form. Where the
specification allows several forms of the same meaning, a task asserts the meaning:

- `accepts` and `rejects`: the value at the pointer is a schema, a type of the solution such as
  the input of a process, and it accepts, or rejects, the JSON value `value`. A reference in the
  schema is resolved in the files of the package, relative to the file. So a task tests the
  contract the prompt asks for with values it allows and values it forbids, whatever the
  keywords the solution chose to write it with.
- `cron`: the value at the pointer is a cron expression of the specification
  ([`trigger.md`](../../../../docs/manifests/trigger.md#schedule)) that fires at exactly the times
  `value`, another cron expression, fires at: the same minutes, the same hours and the same days,
  so that `1-5` and `1,2,3,4,5` are the same days of the week.
- `equals` with `default`: the value at the pointer equals `value`, or the member is absent and
  the default the specification gives it, `default`, equals `value`; so a member left at its
  default and the same value written out are both right.
- `reference`: the value at the pointer is a reference `name@range` to the same manifest as
  `value` with a range that admits the same released versions, so that "any 1.x version" may be
  written `^1`, `^1.0`, `^1.0.0`, `~1` or `>=1.0.0 <2.0.0`.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from authoring_checker.instances import Problem, problem
from authoring_checker.jsondata import Json, dumps, json_equal, resolve
from authoring_checker.types import inline
from authoring_checker.versions import Range, Version, parse_range, split_reference

if TYPE_CHECKING:
    from authoring_checker.task import Assertion

OPERATIONS = ("accepts", "rejects", "cron", "reference")

# The fields of a cron expression: their name and the range of their values.
_FIELDS = (("minute", 0, 59), ("hour", 0, 23), ("day", 1, 31), ("month", 1, 12), ("weekday", 0, 6))
_PART = re.compile(r"^(\*|(\d+)(-(\d+))?)(/(\d+))?$")
# A leap year that starts on any weekday is not needed: every (month, day, weekday) is tried.
_DAYS = [
    (month, day)
    for month in range(1, 13)
    for day in range(1, (29 if month == 2 else calendar.monthrange(2026, month)[1]) + 1)
]


class CronError(ValueError):
    """A text that is not a cron expression of the specification."""


def _field(text: str, low: int, high: int, name: str) -> frozenset[int]:
    values: set[int] = set()
    for part in text.split(","):
        match = _PART.match(part)
        if match is None:
            raise CronError(f"the {name} field '{text}' is not a cron field")
        if match.group(1) == "*":
            start, end = low, high
        else:
            start = int(match.group(2))
            end = int(match.group(4)) if match.group(4) is not None else start
            if match.group(6) is not None and match.group(4) is None:
                raise CronError(f"the {name} field '{text}' has a step after a number")
        step = int(match.group(6)) if match.group(6) is not None else 1
        if not (low <= start <= end <= high) or step < 1:
            raise CronError(f"the {name} field '{text}' is outside {low}-{high}")
        values.update(range(start, end + 1, step))
    return frozenset(values)


def cron_times(
    expression: str,
) -> tuple[frozenset[int], frozenset[int], frozenset[tuple[int, ...]]]:
    """The minutes, the hours and the (month, day, weekday) days a cron expression fires on."""
    fields = expression.split(" ")
    if len(fields) != len(_FIELDS):
        raise CronError(f"'{expression}' does not have five fields separated by single spaces")
    minute, hour, day, month, weekday = (
        _field(text, low, high, name)
        for text, (name, low, high) in zip(fields, _FIELDS, strict=True)
    )
    day_restricted, weekday_restricted = fields[2] != "*", fields[4] != "*"
    days: set[tuple[int, ...]] = set()
    for month_number, day_number in _DAYS:
        if month_number not in month:
            continue
        for weekday_number in range(7):
            on_day, on_weekday = day_number in day, weekday_number in weekday
            if day_restricted and weekday_restricted:
                fires = on_day or on_weekday
            else:
                fires = on_day and on_weekday
            if fires:
                days.add((month_number, day_number, weekday_number))
    return minute, hour, frozenset(days)


def _release(version: Version) -> tuple[int, int, int]:
    """The least released version at or above a bound: a pre-release precedes its release."""
    return version.core


def released(reference: str) -> tuple[str, object] | None:
    """The name and the released versions a reference admits, as comparable bounds."""
    parts = split_reference(reference)
    found: Range | None = parse_range(parts[1]) if parts is not None else None
    if parts is None or found is None:
        return None
    lows = [_release(b.version) for b in found.bounds if b.lower]
    highs = [_release(b.version) for b in found.bounds if not b.lower]
    low = max(lows, default=(0, 0, 0))
    high = min(highs, default=None)
    if high is not None and low >= high:
        return (parts[0], None)
    return (parts[0], (low, high))


def assertion_problem(
    assertion: Assertion,
    data: Mapping[str, Json],
    member: Callable[[Json, Json], Problem | None] = problem,
    *,
    exact: bool = False,
) -> str | None:
    """Why an assertion of this module does not hold on the files of a solution, or None.

    `member` decides whether a value is valid against a type, for `accepts` and `rejects`;
    `exact` says that the data holds its fractional numbers as decimals.
    """
    document = data.get(assertion.file)
    present, value = resolve(document, assertion.pointer)
    if assertion.op == "equals":
        if json_equal(value if present else assertion.default, assertion.value):
            return None
        if present:
            return f"found {dumps(value, ensure_ascii=True)}"
        return f"nothing is at {assertion.pointer}"
    if not present:
        return f"nothing is at {assertion.pointer}"
    if assertion.op == "reference":
        if not isinstance(value, str):
            return f"found {dumps(value, ensure_ascii=True)}, not a reference"
        mine = released(value)
        if mine is None:
            return f"'{value}' is not a reference name@range"
        return None if mine == released(str(assertion.value)) else f"found '{value}'"
    if assertion.op == "cron":
        if not isinstance(value, str):
            return f"found {dumps(value, ensure_ascii=True)}, not a cron expression"
        try:
            times = cron_times(value)
        except CronError as error:
            return str(error)
        if times == cron_times(str(assertion.value)):
            return None
        return f"'{value}' fires at other times"
    files = {
        path: dumps(content, ensure_ascii=True)
        for path, content in data.items()
        if path.endswith(".json") and content is not None
    }
    schema = inline(value, assertion.file, files, exact=exact)
    if schema is None:
        return f"the type at {assertion.pointer} has a reference that does not resolve"
    if not isinstance(schema, dict):
        return f"the type at {assertion.pointer} is not a schema"
    found = member(assertion.value, schema)
    reason = None if found is None else f"{found.pointer or '/'}: {found.reason}"
    rendered = dumps(assertion.value, sort_keys=True)
    if assertion.op == "accepts" and reason is not None:
        return f"it rejects {rendered}: {reason}"
    if assertion.op == "rejects" and reason is None:
        return f"it accepts {rendered}"
    return None
