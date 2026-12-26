"""The windows of the canary of a channel, from the history of the canary and of its analysis.

semantics/host/rollouts.md (H-ROLL-5) fixes the windows in which a host analyses a canary:
the first begins at the later of the move that set the canary and the moment a canary
analysis came into force; each lasts the `window` of the analysis in force when it began and
is followed at once by the next; a change of the analysis in force ends the window that has
not ended, which is not analysed, and the next begins at the change when an analysis is in
force after it. The runs of a window are those whose final event has a time at or after its
start and before its end. An eval case with a canary history gives the clock of the host:
when the canary was set, every change of the analysis and when each run ended; this module
derives the windows that end by the time the case ends, and which runs each holds. Which
verdict each window gives, and that no window follows one that promoted or aborted the
canary (H-ROLL-7, H-ROLL-8, H-ROLL-9), is decided with the score records of the windows by
the checker of the eval cases.
"""

from dataclasses import dataclass, field

from pgspec.documents import JsonValue

type Json = dict[str, JsonValue]

_NS_PER_MS = 1_000_000


@dataclass(frozen=True)
class Change:
    """A change of the canary analysis in force: from `at` on, `analysis`, or none."""

    at: int
    analysis: Json | None
    window_ms: int = 0


@dataclass(frozen=True)
class History:
    """The clock of a canary: the move that set it, the changes of its analysis, when the
    case ends and when each run assigned to it ended, all in nanoseconds since 1970."""

    moved: int
    changes: list[Change]
    until: int
    ended: dict[str, int] = field(default_factory=dict[str, int])


@dataclass(frozen=True)
class CanaryWindow:
    """One window that ends by `until`: its bounds, its analysis and its runs in order."""

    start: int
    end: int
    analysis: Json
    runs: list[str]


def runs_between(history: History, start: int, end: int) -> list[str]:
    """The runs whose final event is at or after ``start`` and before ``end``, in ascending
    order of that time and then of their identifiers (H-ROLL-5, H-ROLL-6)."""
    held = [(at, run) for run, at in history.ended.items() if start <= at < end]
    return [run for _, run in sorted(held)]


def windows(history: History) -> list[CanaryWindow]:
    """Every window that ends at or before `until` and is not ended early by a change of the
    analysis, in the order of their ends.

    For each change that puts an analysis in force, the windows begin at the later of the
    change and the move and follow each other until the next change, or until `until`: one
    that would end after the next change is ended by it and not analysed, and one that would
    end after `until` has not ended when the case ends. A window that ends at the very
    instant of the next change has ended before the change ends anything.
    """
    found: list[CanaryWindow] = []
    for index, change in enumerate(history.changes):
        if change.analysis is None or change.window_ms <= 0:
            continue
        following = history.changes[index + 1 :]
        stop = min([following[0].at, history.until] if following else [history.until])
        length = change.window_ms * _NS_PER_MS
        start = max(change.at, history.moved)
        while start + length <= stop:
            end = start + length
            found.append(
                CanaryWindow(start, end, change.analysis, runs_between(history, start, end))
            )
            start = end
    return found
