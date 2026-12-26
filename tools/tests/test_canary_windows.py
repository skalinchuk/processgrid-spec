"""The windows of a canary derived from its history (semantics/host/rollouts.md, H-ROLL-5)."""

from pgspec.canary_windows import Change, History, windows
from pgspec.documents import JsonValue

MS = 1_000_000
HOUR = 3_600_000 * MS
ANALYSIS: dict[str, JsonValue] = {"suites": ["live"], "window": "1h", "maxErrorRate": 0}


def bounds(history: History) -> list[tuple[int, int, list[str]]]:
    return [(w.start // HOUR, w.end // HOUR, w.runs) for w in windows(history)]


def test_the_first_window_begins_at_the_later_of_the_move_and_the_analysis() -> None:
    late = History(9 * HOUR, [Change(10 * HOUR, ANALYSIS, 3_600_000)], 12 * HOUR)
    assert bounds(late) == [(10, 11, []), (11, 12, [])]
    early = History(9 * HOUR, [Change(7 * HOUR, ANALYSIS, 3_600_000)], 11 * HOUR)
    assert bounds(early) == [(9, 10, []), (10, 11, [])]


def test_a_change_ends_the_open_window_and_a_window_ending_at_it_is_analysed() -> None:
    changes = [Change(0, ANALYSIS, 3_600_000), Change(2 * HOUR + HOUR // 2, None)]
    assert bounds(History(0, changes, 5 * HOUR)) == [(0, 1, []), (1, 2, [])]
    at_the_change = [Change(0, ANALYSIS, 3_600_000), Change(2 * HOUR, None)]
    assert bounds(History(0, at_the_change, 5 * HOUR)) == [(0, 1, []), (1, 2, [])]


def test_a_window_ends_by_until_or_is_not_analysed() -> None:
    history = History(0, [Change(0, ANALYSIS, 3_600_000)], 2 * HOUR + 1)
    assert len(windows(history)) == 2
    assert len(windows(History(0, [Change(0, ANALYSIS, 3_600_000)], 2 * HOUR - 1))) == 1


def test_runs_fall_in_the_window_of_their_end_in_order_of_time_then_identifier() -> None:
    ended = {"b": HOUR // 2, "a": HOUR // 2, "c": 0, "d": HOUR, "e": HOUR - 1}
    history = History(0, [Change(0, ANALYSIS, 3_600_000)], HOUR, ended)
    assert bounds(history) == [(0, 1, ["c", "a", "b", "e"])]


def test_an_analysis_without_a_window_or_removed_gives_no_window() -> None:
    assert windows(History(0, [Change(0, ANALYSIS, 0)], HOUR)) == []
    assert windows(History(0, [Change(0, None)], HOUR)) == []
