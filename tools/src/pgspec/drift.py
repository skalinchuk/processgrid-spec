"""The drift of a watched version over a timeline of its live runs.

semantics/host/drift.md fixes how a host watches a version: windows of the drift gate's
`window` follow one another from the time the watch began (H-DRIFT-4); a window with fewer
than `minRuns` runs, or without a release baseline, is `insufficient` (H-DRIFT-7); otherwise
each drift metric is aggregated over the scores of the runs of the window (H-DRIFT-5), its
drift is how far it fell below its baseline, and it breaches when that is greater than
`maxDrift` (H-DRIFT-6); a gap changes nothing (H-DRIFT-8); and an event `drift.breached` is
recorded for a breached window when the latest window before it that was not insufficient
held, or there is none (H-DRIFT-9). This module computes that with exact arithmetic, from
data alone, so that the expectation of an eval case with a timeline can be computed
independently of the case.
"""

import calendar
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction

_TIMESTAMP = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,9}))?Z$"
)
_NANOSECONDS = 1_000_000_000
_PER_MILLISECOND = 1_000_000

INSUFFICIENT = "insufficient"
BREACHED = "breached"
HELD = "held"

type Aggregate = Callable[[list[Fraction]], Fraction]


def is_leap_second(text: str) -> bool:
    """Whether an RFC 3339 timestamp names a time within a leap second, the second 60."""
    match = _TIMESTAMP.match(text)
    return match is not None and match.group(6) == "60"


def instant_ns(text: str) -> int | None:
    """The instant of an RFC 3339 timestamp in UTC, in nanoseconds since 1970, or ``None``.

    A time within a leap second, `23:59:60`, has no instant here: a count of nanoseconds
    since 1970 that leaves leap seconds out, as this one does, has no place for it between
    `23:59:59.999999999` and the next midnight, and reading it as the next midnight would
    put it in the wrong window. A case does not give such a time (conformance/README.md).
    """
    match = _TIMESTAMP.match(text)
    if match is None:
        return None
    year, month, day, hour, minute, second, fraction = match.groups()
    if second == "60":
        return None
    try:
        seconds = calendar.timegm(
            (int(year), int(month), int(day), int(hour), int(minute), int(second), 0, 0, 0)
        )
    except (OverflowError, ValueError):
        return None
    return seconds * _NANOSECONDS + int((fraction or "").ljust(9, "0"))


def timestamp_text(instant: int) -> str:
    """An instant written as an RFC 3339 timestamp in UTC, without a trailing zero."""
    seconds, rest = divmod(instant, _NANOSECONDS)
    text = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(seconds))
    if rest:
        text += "." + str(rest).rjust(9, "0").rstrip("0")
    return text + "Z"


@dataclass(frozen=True)
class TimedRun:
    """One live run: its identifier, the instant it ended and its score for each metric."""

    run: str
    at: int
    scores: Mapping[str, Fraction]


@dataclass(frozen=True)
class MetricDrift:
    """The drift of one metric in one window (H-DRIFT-5, H-DRIFT-6)."""

    score: Fraction
    baseline: Fraction
    drift: Fraction
    breached: bool


@dataclass
class Window:
    """One analysed window: its bounds, its runs and its verdict (H-DRIFT-4, H-DRIFT-7)."""

    start: int
    end: int
    runs: int
    verdict: str
    metrics: dict[str, MetricDrift] = field(default_factory=dict[str, MetricDrift])


@dataclass(frozen=True)
class Timeline:
    """When the watch began, the instant the case ends at, and the live runs that ended."""

    start: int
    until: int
    runs: list[TimedRun]


@dataclass(frozen=True)
class Gate:
    """What the drift gate gives: the window in milliseconds, `minRuns`, `maxDrift`."""

    window_ms: int
    min_runs: int
    max_drift: Fraction


def window_count(timeline: Timeline, gate: Gate) -> int:
    """How many windows end at or before the end of the timeline (H-DRIFT-4)."""
    length = gate.window_ms * _PER_MILLISECOND
    if length <= 0 or timeline.until < timeline.start:
        return 0
    return (timeline.until - timeline.start) // length


def analyse(
    timeline: Timeline,
    gate: Gate,
    baseline: Mapping[str, Fraction] | None,
    aggregates: Mapping[str, Aggregate],
) -> list[Window]:
    """Every window that ends at or before the end of the timeline and holds a run, with its
    verdict, in order.

    A window holds the runs that ended at or after its start and before its end; a window
    without enough runs, or of a version without a release baseline, is insufficient. A
    window that holds no run is insufficient whatever `minRuns` is, at least 1, and changes
    nothing (H-DRIFT-8): it is stepped over rather than listed, so that a short window over
    a long timeline costs nothing but its runs. `window_count` counts every window.
    """
    length = gate.window_ms * _PER_MILLISECOND
    count = window_count(timeline, gate)
    held: dict[int, list[TimedRun]] = {}
    for run in timeline.runs:
        index = (run.at - timeline.start) // length if length > 0 else -1
        if 0 <= index < count:
            held.setdefault(index, []).append(run)
    analysed: list[Window] = []
    for index in sorted(held):
        inside = held[index]
        begin = timeline.start + index * length
        window = Window(begin, begin + length, len(inside), INSUFFICIENT)
        if baseline is not None and len(inside) >= gate.min_runs:
            for metric, method in aggregates.items():
                score = method([run.scores[metric] for run in inside])
                before = baseline[metric]
                drift = max(before - score, Fraction(0))
                window.metrics[metric] = MetricDrift(score, before, drift, drift > gate.max_drift)
            breached = any(value.breached for value in window.metrics.values())
            window.verdict = BREACHED if breached else HELD
        analysed.append(window)
    return analysed


def breaches(windows: list[Window]) -> list[Window]:
    """The windows at whose end an event `drift.breached` is recorded (H-DRIFT-8, -9).

    A breached window records one when the latest earlier window that was not insufficient
    held, or when there is none; an insufficient window changes nothing.
    """
    recorded: list[Window] = []
    latest: str | None = None
    for window in windows:
        if window.verdict == INSUFFICIENT:
            continue
        if window.verdict == BREACHED and latest != BREACHED:
            recorded.append(window)
        latest = window.verdict
    return recorded
