"""The drift of a watched version over a timeline of its live runs.

semantics/host/drift.md fixes how a host watches a version: windows of the drift gate's
`window` follow one another from the time the watch began (H-DRIFT-4); a window with fewer
than `minRuns` runs, or without a release baseline, is `insufficient` (H-DRIFT-7); otherwise
each drift metric is aggregated over the scores of the runs of the window (H-DRIFT-5), its
drift is how far it fell below its baseline, and it breaches when that is greater than
`maxDrift` (H-DRIFT-6); a scheduled re-evaluation is compared with the baseline so too
(H-DRIFT-13); the distribution measures compare the live runs of a window with those of the
baseline window (H-DRIFT-14, H-DRIFT-15); a gap changes nothing (H-DRIFT-8); and an event
`drift.breached` is recorded for each source that breached in a window when the latest
window before it that was not insufficient for that source held, or there is none
(H-DRIFT-9). Only the sampled runs are scored (H-DRIFT-12). This module computes that with
exact arithmetic, from data alone, so that the expectation of an eval case with a timeline
can be computed independently of the case.
"""

import calendar
import hashlib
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


SAMPLING = "sampling"
EVALUATION = "evaluation"
DISTRIBUTION = "distribution"
# The order in which the events of the sources of one window are recorded (H-DRIFT-9).
SOURCES = (EVALUATION, SAMPLING, DISTRIBUTION)
BUCKETS = 10_000
_SAMPLING_BYTES = slice(8, 16)


def sampling_integer(run_id: str) -> int:
    """The ninth to sixteenth bytes of the SHA-256 hash of the UTF-8 identifier, as an
    unsigned big-endian integer (H-DRIFT-12)."""
    digest = hashlib.sha256(run_id.encode("utf-8")).digest()
    return int.from_bytes(digest[_SAMPLING_BYTES], "big", signed=False)


def sampling_bucket(run_id: str) -> int:
    """The sampling bucket of a run, from 0 to 9999 (H-DRIFT-12)."""
    return sampling_integer(run_id) % BUCKETS


def is_sampled(run_id: str, sample: Fraction) -> bool:
    """Whether a live run is sampled: its sampling bucket is less than `sample` times 10 000,
    exactly, so that a bucket equal to it is not (H-DRIFT-12)."""
    return sampling_bucket(run_id) < sample * BUCKETS


@dataclass(frozen=True)
class Features:
    """What the distribution measures read of one live run (H-DRIFT-15): the steps its path
    holds, the names of the skills it called, its tokens, whether a person overrode it, and
    the value of each member of its input that a measure names, as canonical JSON, or
    ``None`` when the input has no such member."""

    steps: frozenset[str] = frozenset()
    tools: frozenset[str] = frozenset()
    tokens: int = 0
    overridden: bool = False
    inputs: Mapping[str, str | None] = field(default_factory=dict[str, str | None])


@dataclass(frozen=True)
class TimedRun:
    """One live run: its identifier, the instant it ended, its score for each metric when it
    is sampled (``None`` when it is not), and what the distribution measures read of it."""

    run: str
    at: int
    scores: Mapping[str, Fraction] | None
    features: Features = field(default_factory=Features)


@dataclass(frozen=True)
class MetricDrift:
    """The drift of one metric in one window (H-DRIFT-5, H-DRIFT-6)."""

    score: Fraction
    baseline: Fraction
    drift: Fraction
    breached: bool


@dataclass(frozen=True)
class MeasureShift:
    """The distance of one distribution measure in one window, and its threshold (H-DRIFT-15)."""

    distance: Fraction
    threshold: Fraction
    breached: bool


@dataclass(frozen=True)
class Reevaluation:
    """The scheduled re-evaluation of one window (H-DRIFT-13): the number of its runs, one for
    each record, and the score of each drift metric, ``None`` when it is without scores."""

    runs: int
    scores: Mapping[str, Fraction] | None


@dataclass
class Window:
    """One analysed window: its bounds, its runs and the verdict of each source (H-DRIFT-4,
    H-DRIFT-7)."""

    start: int
    end: int
    runs: int
    sampled: int = 0
    verdicts: dict[str, str] = field(default_factory=dict[str, str])
    metrics: dict[str, MetricDrift] = field(default_factory=dict[str, MetricDrift])
    reevaluated: dict[str, MetricDrift] = field(default_factory=dict[str, MetricDrift])
    reevaluation_runs: int = 0
    measures: dict[str, MeasureShift] = field(default_factory=dict[str, MeasureShift])
    baseline: "Window | None" = None

    @property
    def verdict(self) -> str:
        """The verdict of the source every drift gate has, `sampling`."""
        return self.verdicts[SAMPLING]


@dataclass(frozen=True)
class Timeline:
    """When the watch began, the instant the case ends at, and the live runs that ended."""

    start: int
    until: int
    runs: list[TimedRun]


@dataclass(frozen=True)
class Gate:
    """What the drift gate gives: the window in milliseconds, `minRuns`, `maxDrift`, whether it
    re-evaluates, and the threshold of each distribution measure — `branches`, `toolCalls`,
    `tokens`, `overrides`, and `inputs/<member>` for each member `inputs` lists."""

    window_ms: int
    min_runs: int
    max_drift: Fraction
    reevaluate: bool = False
    measures: Mapping[str, Fraction] = field(default_factory=dict[str, Fraction])


INPUTS_PREFIX = "inputs/"


def window_count(timeline: Timeline, gate: Gate) -> int:
    """How many windows end at or before the end of the timeline (H-DRIFT-4)."""
    length = gate.window_ms * _PER_MILLISECOND
    if length <= 0 or timeline.until < timeline.start:
        return 0
    return (timeline.until - timeline.start) // length


def _share(runs: list[TimedRun], has: Callable[[TimedRun], bool]) -> Fraction:
    return Fraction(sum(1 for run in runs if has(run)), len(runs))


def _greatest_shift(
    base: list[TimedRun], window: list[TimedRun], members: Callable[[TimedRun], frozenset[str]]
) -> Fraction:
    """The greatest difference, without its sign, of the shares of the two sets of runs that
    have a member, over every member a run of either has; 0 when none has one."""
    names = {name for run in base + window for name in members(run)}
    shifts = [
        abs(
            Fraction(sum(name in members(run) for run in base), len(base))
            - Fraction(sum(name in members(run) for run in window), len(window))
        )
        for name in names
    ]
    return max(shifts, default=Fraction(0))


def _mean(values: list[int]) -> Fraction:
    return Fraction(sum(values), len(values))


def distance(measure: str, base: list[TimedRun], window: list[TimedRun]) -> Fraction:
    """The distance of one distribution measure between two non-empty sets of runs
    (H-DRIFT-15), exactly."""
    if measure == "branches":
        return _greatest_shift(base, window, lambda run: run.features.steps)
    if measure == "toolCalls":
        return _greatest_shift(base, window, lambda run: run.features.tools)
    if measure == "tokens":
        b = _mean([run.features.tokens for run in base])
        w = _mean([run.features.tokens for run in window])
        return abs(b - w) / max(b, w) if max(b, w) else Fraction(0)
    if measure == "overrides":
        return abs(
            _share(base, lambda run: run.features.overridden)
            - _share(window, lambda run: run.features.overridden)
        )
    member = measure.removeprefix(INPUTS_PREFIX)
    base_values = [run.features.inputs.get(member) for run in base]
    window_values = [run.features.inputs.get(member) for run in window]
    total = sum(
        (
            abs(
                Fraction(base_values.count(value), len(base))
                - Fraction(window_values.count(value), len(window))
            )
            for value in set(base_values) | set(window_values)
        ),
        start=Fraction(0),
    )
    return total / 2


def _drifts(
    scores: Mapping[str, Fraction], baseline: Mapping[str, Fraction], gate: Gate
) -> dict[str, MetricDrift]:
    found: dict[str, MetricDrift] = {}
    for metric, score in scores.items():
        before = baseline[metric]
        drift = max(before - score, Fraction(0))
        found[metric] = MetricDrift(score, before, drift, drift > gate.max_drift)
    return found


def _decide(breached: bool) -> str:
    return BREACHED if breached else HELD


def analyse(
    timeline: Timeline,
    gate: Gate,
    baseline: Mapping[str, Fraction] | None,
    aggregates: Mapping[str, Aggregate],
    reevaluations: list[Reevaluation] | None = None,
) -> list[Window]:
    """Every window that ends at or before the end of the timeline and holds a run, or that
    has a scheduled re-evaluation, with the verdict of each source of the gate, in order.

    A window holds the live runs that ended at or after its start and before its end. For
    `sampling`, a window with fewer than `minRuns` sampled runs, or of a watch without a
    release baseline, is insufficient; for `distribution`, one with fewer than `minRuns`
    live runs or before the baseline window; for `evaluation`, one whose re-evaluation is
    without scores or of a watch without a release baseline. A window that holds no run and
    has no re-evaluation is insufficient for every source and changes nothing (H-DRIFT-8):
    it is stepped over rather than listed, so that a short window over a long timeline
    costs nothing but its runs. `window_count` counts every window.
    """
    length = gate.window_ms * _PER_MILLISECOND
    count = window_count(timeline, gate)
    held: dict[int, list[TimedRun]] = {}
    for run in timeline.runs:
        index = (run.at - timeline.start) // length if length > 0 else -1
        if 0 <= index < count:
            held.setdefault(index, []).append(run)
    indices = set(held)
    if gate.reevaluate and reevaluations is not None:
        indices |= set(range(min(count, len(reevaluations))))
    analysed: list[Window] = []
    base: tuple[Window, list[TimedRun]] | None = None
    for index in sorted(indices):
        inside = held.get(index, [])
        sampled = [run for run in inside if run.scores is not None]
        begin = timeline.start + index * length
        window = Window(begin, begin + length, len(inside), len(sampled))
        window.verdicts[SAMPLING] = INSUFFICIENT
        if baseline is not None and len(sampled) >= gate.min_runs:
            scores = {
                metric: method([run.scores[metric] for run in sampled if run.scores is not None])
                for metric, method in aggregates.items()
            }
            window.metrics = _drifts(scores, baseline, gate)
            window.verdicts[SAMPLING] = _decide(any(d.breached for d in window.metrics.values()))
        if gate.reevaluate:
            window.verdicts[EVALUATION] = INSUFFICIENT
            again = reevaluations[index] if reevaluations and index < len(reevaluations) else None
            if again is not None:
                window.reevaluation_runs = again.runs
                if baseline is not None and again.scores is not None:
                    window.reevaluated = _drifts(again.scores, baseline, gate)
                    breached = any(d.breached for d in window.reevaluated.values())
                    window.verdicts[EVALUATION] = _decide(breached)
        if gate.measures:
            window.verdicts[DISTRIBUTION] = INSUFFICIENT
            if base is None and len(inside) >= gate.min_runs:
                base = (window, inside)
            if base is not None and len(inside) >= gate.min_runs:
                window.baseline = base[0]
                for measure, threshold in gate.measures.items():
                    gap = distance(measure, base[1], inside)
                    window.measures[measure] = MeasureShift(gap, threshold, gap > threshold)
                breached = any(m.breached for m in window.measures.values())
                window.verdicts[DISTRIBUTION] = _decide(breached)
        analysed.append(window)
    return analysed


def breaches(windows: list[Window]) -> list[tuple[Window, str]]:
    """The windows at whose end an event `drift.breached` is recorded, each with its source,
    in the order of the windows and, within one, of `SOURCES` (H-DRIFT-8, -9).

    A source records one for a window it breached when the latest earlier window that was
    not insufficient for it held for it, or when there is none; a window insufficient for
    a source changes nothing for it.
    """
    recorded: list[tuple[Window, str]] = []
    latest: dict[str, str] = {}
    for window in windows:
        for source in SOURCES:
            verdict = window.verdicts.get(source, INSUFFICIENT)
            if verdict == INSUFFICIENT:
                continue
            if verdict == BREACHED and latest.get(source) != BREACHED:
                recorded.append((window, source))
            latest[source] = verdict
    return recorded
