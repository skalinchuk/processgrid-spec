"""Drift: the windows of a timeline, their verdicts, the events, and the checker of the cases.

The arithmetic of semantics/host/drift.md is tested on small timelines written here; every
kind of finding about an eval case with a timeline is seeded once into a copy of a committed
case, and the committed cases have none of them.
"""

import copy
import shutil
import subprocess
from collections.abc import Callable
from decimal import Decimal
from fractions import Fraction
from functools import partial
from pathlib import Path

import pytest

from pgspec.cli import main
from pgspec.diagnostics import DiagnosticTable
from pgspec.documents import JsonValue, load_document
from pgspec.drift import (
    BREACHED,
    HELD,
    INSUFFICIENT,
    Aggregate,
    Features,
    Gate,
    Reevaluation,
    TimedRun,
    Timeline,
    Window,
    analyse,
    breaches,
    distance,
    instant_ns,
    is_leap_second,
    is_sampled,
    sampling_bucket,
    sampling_integer,
    timestamp_text,
    window_count,
)
from pgspec.eval_cases import EVAL_CASES, aggregate, check_eval_case, check_eval_cases
from pgspec.repo import list_files
from pgspec.rollouts import bucket as rollout_bucket
from pgspec.schemas import SchemaSet

from .conftest import REPOSITORY_ROOT

type Json = dict[str, JsonValue]

RULES = {f"H-EVAL-{n}" for n in range(1, 16)} | {f"H-DRIFT-{n}" for n in range(1, 16)}
BEYOND = "eval-drift-fall-beyond-max-drift-breaches"
CANARY = "eval-drift-canary-version-is-watched"
DAY = 86_400_000
HOUR_NS = 3_600 * 1_000_000_000
START = instant_ns("2026-03-02T00:00:00Z") or 0
GATE = Gate(window_ms=DAY, min_runs=2, max_drift=Fraction(1, 20))
MEAN: dict[str, Aggregate] = {"m": partial(aggregate, "mean")}
BASELINE = {"m": Fraction(9, 10)}


def runs(*items: tuple[float, str]) -> list[TimedRun]:
    """Runs that end ``hours`` after the start, each with its score of the metric ``m``."""
    return [
        TimedRun(f"run-{index}", START + int(hours * HOUR_NS), {"m": Fraction(score)})
        for index, (hours, score) in enumerate(items)
    ]


def windows_of(
    timed: list[TimedRun], days: int = 3, baseline: dict[str, Fraction] | None = None
) -> list[Window]:
    until = START + days * 24 * HOUR_NS
    chosen = BASELINE if baseline is None else baseline
    return analyse(Timeline(START, until, timed), GATE, chosen, MEAN)


# ------------------------------------------------------------------ instants


def test_a_time_within_a_leap_second_has_no_instant() -> None:
    """23:59:60 lies between 23:59:59 and the next midnight, where no count of seconds that
    leaves out leap seconds has a place; it is never read as the next midnight."""
    assert is_leap_second("2026-03-02T23:59:60Z")
    assert is_leap_second("2026-03-02T23:59:60.5Z")
    assert not is_leap_second("2026-03-02T23:59:59Z")
    assert not is_leap_second("not a time")
    assert instant_ns("2026-03-02T23:59:60Z") is None
    assert (
        instant_ns("2026-03-02T23:59:59.999999999Z")
        == (instant_ns("2026-03-03T00:00:00Z") or 0) - 1
    )


def test_instants_are_read_to_the_nanosecond_and_written_back() -> None:
    assert instant_ns("1970-01-01T00:00:01Z") == 1_000_000_000
    assert instant_ns("1970-01-01T00:00:00.5Z") == 500_000_000
    assert instant_ns("1970-01-01T00:00:00.000000001Z") == 1
    assert instant_ns("2026-03-02T00:00:00.000Z") == instant_ns("2026-03-02T00:00:00Z")
    assert timestamp_text(START) == "2026-03-02T00:00:00Z"
    assert timestamp_text(START + 250_000_000) == "2026-03-02T00:00:00.25Z"


@pytest.mark.parametrize(
    "text", ["2026-03-02", "2026-03-02T00:00:00+01:00", "2026-13-02T00:00:00Z", "soon"]
)
def test_other_texts_are_not_instants(text: str) -> None:
    assert instant_ns(text) is None


# ------------------------------------------------------------------ windows and verdicts


def test_windows_follow_one_another_and_only_ended_ones_are_analysed() -> None:
    timeline = Timeline(START, START + 60 * HOUR_NS, runs((1, "0"), (30, "0"), (50, "0")))
    found = analyse(timeline, GATE, BASELINE, MEAN)
    assert [(w.start - START) // HOUR_NS for w in found] == [0, 24]
    assert all(w.verdict == INSUFFICIENT for w in found)
    assert window_count(timeline, GATE) == 2


def test_a_window_without_a_run_is_stepped_over_but_counted() -> None:
    """An empty window is insufficient whatever `minRuns` is, and changes nothing."""
    empty = Timeline(START, START + 60 * HOUR_NS, [])
    assert analyse(empty, GATE, BASELINE, MEAN) == []
    assert window_count(empty, GATE) == 2


def test_a_short_window_over_a_long_timeline_costs_only_its_runs() -> None:
    """A window of 1 ms over three days is 259 200 000 windows; only the two with a run are
    analysed, and the analysis does not walk the others."""
    gate = Gate(window_ms=1, min_runs=1, max_drift=Fraction(0))
    timeline = Timeline(START, START + 72 * HOUR_NS, runs((1, "0.9"), (70, "0.5")))
    found = analyse(timeline, gate, BASELINE, MEAN)
    assert [w.verdict for w in found] == [HELD, BREACHED]
    assert [w.end - w.start for w in found] == [1_000_000, 1_000_000]
    assert window_count(timeline, gate) == 259_200_000
    assert window_count(Timeline(START, START - 1, []), gate) == 0


def test_a_window_that_ends_at_until_is_analysed_and_one_after_it_is_not() -> None:
    timed = runs((1, "0.7"), (2, "0.7"))
    at_until = analyse(Timeline(START, START + 24 * HOUR_NS, timed), GATE, BASELINE, MEAN)
    assert [(w.end - START) // HOUR_NS for w in at_until] == [24]
    assert breaches(at_until) == [(window, "sampling") for window in at_until]
    just_before = analyse(Timeline(START, START + 24 * HOUR_NS - 1, timed), GATE, BASELINE, MEAN)
    assert just_before == []


def test_a_run_at_the_end_of_a_window_belongs_to_the_next() -> None:
    found = windows_of(runs((0, "0.9"), (12, "0.9"), (24, "0.5"), (30, "0.9")), days=2)
    assert [w.runs for w in found] == [2, 2]
    assert [w.verdict for w in found] == [HELD, BREACHED]


def test_a_fall_of_exactly_max_drift_holds_and_a_larger_one_breaches() -> None:
    exact = windows_of(runs((1, "0.9"), (2, "0.8")), days=1)
    assert exact[0].metrics["m"].drift == Fraction(1, 20)
    assert exact[0].verdict == HELD
    beyond = windows_of(runs((1, "0.9"), (2, "0.78")), days=1)
    assert beyond[0].metrics["m"].drift == Fraction(3, 50)
    assert beyond[0].verdict == BREACHED


def test_a_rise_is_no_drift() -> None:
    found = windows_of(runs((1, "1"), (2, "1")), days=1)
    assert found[0].metrics["m"].drift == 0
    assert found[0].verdict == HELD


def test_too_few_runs_or_no_baseline_is_insufficient() -> None:
    assert windows_of(runs((1, "0")), days=1)[0].verdict == INSUFFICIENT
    no_baseline = analyse(
        Timeline(START, START + 24 * HOUR_NS, runs((1, "0"), (2, "0"))), GATE, None, MEAN
    )
    assert no_baseline[0].verdict == INSUFFICIENT
    assert no_baseline[0].metrics == {}


def test_a_window_of_no_length_analyses_nothing() -> None:
    gate = Gate(window_ms=0, min_runs=1, max_drift=Fraction(0))
    assert analyse(Timeline(START, START + HOUR_NS, runs((0, "1"))), gate, BASELINE, MEAN) == []
    assert window_count(Timeline(START, START + HOUR_NS, []), gate) == 0


# ------------------------------------------------------------------ events


def test_a_breach_that_lasts_records_one_event() -> None:
    found = windows_of(runs((1, "0.7"), (2, "0.7"), (25, "0.7"), (26, "0.7")), days=2)
    assert [w.verdict for w in found] == [BREACHED, BREACHED]
    assert [(w.start, source) for w, source in breaches(found)] == [(START, "sampling")]


def test_a_held_window_ends_a_breach() -> None:
    timed = runs((1, "0.7"), (2, "0.7"), (25, "0.9"), (26, "0.9"), (49, "0.7"), (50, "0.7"))
    found = windows_of(timed)
    assert [w.verdict for w in found] == [BREACHED, HELD, BREACHED]
    assert len(breaches(found)) == 2


def test_a_gap_neither_ends_nor_starts_a_breach() -> None:
    found = windows_of(runs((1, "0.7"), (2, "0.7"), (49, "0.7"), (50, "0.7")))
    assert [w.verdict for w in found] == [BREACHED, BREACHED]
    assert len(breaches(found)) == 1
    thin = windows_of(runs((1, "0.7"), (2, "0.7"), (25, "0.9"), (49, "0.7"), (50, "0.7")))
    assert [w.verdict for w in thin] == [BREACHED, INSUFFICIENT, BREACHED]
    assert len(breaches(thin)) == 1
    held_then_gap = windows_of(runs((1, "0.9"), (2, "0.9"), (49, "0.7"), (50, "0.7")))
    assert len(breaches(held_then_gap)) == 1


# ------------------------------------------------------------------ the checker: PGC016


def load(identifier: str) -> Json:
    document = load_document(REPOSITORY_ROOT / EVAL_CASES / f"{identifier}.yaml")
    assert isinstance(document, dict)
    return copy.deepcopy(document)


def at(value: JsonValue, *path: str | int) -> Json:
    for part in path:
        if isinstance(part, int):
            assert isinstance(value, list)
            value = value[part]
        else:
            assert isinstance(value, dict)
            value = value[part]
    assert isinstance(value, dict)
    return value


def items(value: JsonValue, *path: str) -> list[JsonValue]:
    for part in path:
        assert isinstance(value, dict)
        value = value[part]
    assert isinstance(value, list)
    return value


def findings(case: Json, schemas: SchemaSet, table: DiagnosticTable) -> list[str]:
    return [
        f"{f.code.value} {f.pointer} {f.message}"
        for f in check_eval_case("case.yaml", case, schemas, table, RULES)
    ]


def _policy(case: Json) -> Json:
    return at(case, "given", "manifests", "policies/prod-drift.yaml", "spec")


def _without_breaches(case: Json) -> None:
    del at(case, "expect")["breaches"]


def _breaches_without_timeline(case: Json) -> None:
    del at(case, "given")["timeline"]


def _with_a_canary(case: Json) -> None:
    at(case, "given")["canary"] = {"channel": "stable"}


def _without_drift_gate(case: Json) -> None:
    del at(_policy(case), "gates")["drift"]


def _two_policies(case: Json) -> None:
    manifests = at(case, "given", "manifests")
    other = copy.deepcopy(at(manifests, "policies/prod-drift.yaml"))
    at(other, "metadata")["name"] = "prod-other"
    manifests["policies/prod-other.yaml"] = other


def _gate_on_another_suite(case: Json) -> None:
    at(_policy(case), "gates", "drift")["suite"] = "ph-other"


def _gate_metric_not_in_suite(case: Json) -> None:
    at(_policy(case), "gates", "drift")["metrics"] = ["reading-plausible", "reading-other"]


def _version_not_watched(case: Json) -> None:
    channels = at(case, "given", "manifests", "environments/prod.yaml", "spec", "channels")
    at(channels, "agents", "ph-reader")["stable"] = "1.0.0"


def _ends_before_it_begins(case: Json) -> None:
    at(case, "given", "timeline")["until"] = "2026-03-01T00:00:00Z"


def _run_twice(case: Json) -> None:
    timed = items(case, "given", "timeline", "runs")
    timed.append(copy.deepcopy(timed[0]))


def _run_without_a_metric(case: Json) -> None:
    del at(case, "given", "timeline", "runs", 0, "answers")["reading-plausible"]


def _run_before_the_watch(case: Json) -> None:
    at(case, "given", "timeline", "runs", 0)["at"] = "2026-03-01T23:59:59Z"


def _run_at_until(case: Json) -> None:
    at(case, "given", "timeline", "runs", 0)["at"] = "2026-03-05T00:00:00Z"


def _answer_with_output_and_error(case: Json) -> None:
    answer = at(case, "given", "timeline", "runs", 0, "answers", "reading-plausible")
    answer["error"] = {"type": "unavailable"}


def _answer_with_neither(case: Json) -> None:
    answer = at(case, "given", "timeline", "runs", 0, "answers", "reading-plausible")
    del answer["output"]


def _canary_run_of_the_version(case: Json) -> None:
    at(case, "given", "timeline", "runs", 0)["run"] = "run-031333"


SEEDS_016 = [
    (BEYOND, _without_breaches, "`expect.breaches` is missing"),
    (BEYOND, _breaches_without_timeline, "`expect.breaches` is given, but the case gives no"),
    (BEYOND, _with_a_canary, "a timeline or a canary, not both"),
    (BEYOND, _without_drift_gate, "no one policy of the case with a drift gate applies"),
    (BEYOND, _two_policies, "no one policy of the case with a drift gate applies"),
    (BEYOND, _gate_on_another_suite, "the drift gate of the policy is on 'ph-other'"),
    (BEYOND, _gate_metric_not_in_suite, "lists 'reading-other', which is no metric"),
    (BEYOND, _version_not_watched, "so it is not watched"),
    (BEYOND, _ends_before_it_begins, "the timeline does not end after it begins"),
    (BEYOND, _run_twice, "is in the timeline twice"),
    (BEYOND, _run_without_a_metric, "does not give exactly the drift metrics"),
    (BEYOND, _run_before_the_watch, "ended at 2026-03-01T23:59:59Z, outside the watch"),
    (BEYOND, _run_at_until, "ended at 2026-03-05T00:00:00Z, outside the watch"),
    (BEYOND, _answer_with_output_and_error, "has not exactly one of `output` and `error`"),
    (BEYOND, _answer_with_neither, "has not exactly one of `output` and `error`"),
    (
        CANARY,
        _canary_run_of_the_version,
        "run 0 of the timeline, the run 'run-031333' of bucket 1000, is assigned to the version "
        "of the channel at 10 %, not to its canary (H-ROLL-4)",
    ),
]


@pytest.mark.parametrize(("identifier", "seed", "fragment"), SEEDS_016)
def test_a_timeline_that_does_not_hold_together_is_a_finding(
    identifier: str,
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(identifier)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def test_the_canary_version_is_watched(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    assert findings(load(CANARY), repository_schemas, repository_table) == []


def test_a_canary_version_that_is_also_the_version_of_a_channel_runs_any_bucket(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """A live run of a version that a channel points to as its version may have any bucket."""
    case = load(CANARY)
    _canary_run_of_the_version(case)
    channels = at(case, "given", "manifests", "environments/prod.yaml", "spec", "channels")
    at(channels, "agents", "ph-reader")["beta"] = "1.1.0"
    found = findings(case, repository_schemas, repository_table)
    assert not [line for line in found if "assigned" in line], found


# ------------------------------------------------------------------ PGC017, PGC018


def test_a_rule_of_drift_without_a_timeline_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(BEYOND)
    del at(case, "given")["timeline"]
    del at(case, "expect")["breaches"]
    found = [
        line for line in findings(case, repository_schemas, repository_table) if "PGC017" in line
    ]
    assert found
    assert all("is a rule of drift, but the case gives no timeline" in line for line in found)


JUDGED = "eval-drift-judge-answers-are-read-whole"
ZEROED = "eval-drift-failed-or-invalid-answers-score-zero"


def test_a_judge_whose_answer_requires_an_explanation_scores_a_timeline(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """The answer of a run is read whole: a required member beside the score is no problem."""
    case = load(JUDGED)
    skill = at(case, "given", "manifests", "skills/judge-reading.yaml", "spec", "output")
    assert "explanation" in items(skill, "required")
    assert findings(case, repository_schemas, repository_table) == []


def test_an_answer_without_its_required_member_scores_zero(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """An output the skill cannot give is no mistake of the case: it scores 0 (H-EVAL-4), and a
    case that expects the breach it then gives has no finding, while one that does not has."""
    case = load(JUDGED)
    del at(case, "given", "timeline", "runs", 0, "answers", "reading-plausible", "output")[
        "explanation"
    ]
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1, found
    assert found[0].startswith("PGC019 /expect/breaches"), found
    assert "'score': '0.45'" in found[0], found


def test_a_failed_call_scores_zero(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(ZEROED)
    assert findings(case, repository_schemas, repository_table) == []
    answer = at(case, "given", "timeline", "runs", 3, "answers", "reading-plausible")
    del answer["error"]
    answer["output"] = {"score": Decimal("0.9"), "explanation": "The reading is plausible."}
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1, found
    assert found[0].startswith("PGC019 /expect/breaches"), found


def test_a_score_of_a_breach_in_another_form_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(BEYOND)
    at(case, "expect", "breaches", 0, "metrics", "reading-plausible")["drift"] = "0.060"
    found = findings(case, repository_schemas, repository_table)
    pointer = "/expect/breaches/0/metrics/reading-plausible/drift"
    assert any(line.startswith(f"PGC018 {pointer} ") for line in found), found


# ------------------------------------------------------------------ PGC019


def _no_breach(case: Json) -> None:
    at(case, "expect")["breaches"] = []


def _breach_at_max_drift(case: Json) -> None:
    metric = at(case, "expect", "breaches", 0, "metrics", "reading-plausible")
    metric["breached"] = False


def _other_window(case: Json) -> None:
    at(case, "expect", "breaches", 0, "window")["start"] = "2026-03-02T00:00:00Z"


def _other_runs(case: Json) -> None:
    at(case, "expect", "breaches", 0)["runs"] = 3


def _second_breach(case: Json) -> None:
    breached = items(case, "expect", "breaches")
    breached.append(copy.deepcopy(breached[0]))


@pytest.mark.parametrize(
    "seed", [_no_breach, _breach_at_max_drift, _other_window, _other_runs, _second_breach]
)
def test_wrong_breaches_are_a_finding(
    seed: Callable[[Json], None], repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(BEYOND)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1, found
    assert found[0].startswith(
        "PGC019 /expect/breaches `breaches` is not what the rules of drift give"
    ), found


def test_a_window_is_compared_as_instants(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(BEYOND)
    at(case, "expect", "breaches", 0, "window")["start"] = "2026-03-03T00:00:00.000Z"
    assert findings(case, repository_schemas, repository_table) == []


def test_claiming_a_breach_at_exactly_max_drift_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load("eval-drift-fall-of-exactly-max-drift-does-not-breach")
    at(case, "expect")["breaches"] = [
        {
            "window": {"start": "2026-03-03T00:00:00Z", "end": "2026-03-04T00:00:00Z"},
            "runs": 2,
            "metrics": {
                "reading-plausible": {
                    "score": "0.85",
                    "baseline": "0.9",
                    "drift": "0.05",
                    "breached": True,
                }
            },
        }
    ]
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1
    assert found[0].startswith("PGC019 /expect/breaches")


# ------------------------------------------------------------------ counts


def _copy_repository(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    shutil.copytree(
        REPOSITORY_ROOT, root, ignore=shutil.ignore_patterns(".git", ".venv", ".verify-logs")
    )
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    return root


def test_a_suite_without_timelines_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    for path in (root / EVAL_CASES).glob("eval-drift-*.yaml"):
        path.unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert report.timelines == 0
    rendered = [f.render() for f in report.findings]
    assert f"{EVAL_CASES}: PGC016 no eval case gives a timeline of drift" in rendered
    assert main(["--root", str(root), "evals"]) == 1


def test_a_suite_without_runs_of_a_canary_is_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    """Without a case that gives runs of a canary, the check of assignment counts nothing."""
    root = _copy_repository(tmp_path)
    for path in (root / EVAL_CASES).glob("eval-*canary*.yaml"):
        path.unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert report.assigned == 0
    rendered = [f.render() for f in report.findings]
    message = "no eval case gives a run of a canary whose assignment could be checked"
    assert f"{EVAL_CASES}: PGC016 {message}" in rendered
    assert main(["--root", str(root), "evals"]) == 1


def test_timelines_that_end_before_any_window_are_a_finding(
    tmp_path: Path, repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    root = _copy_repository(tmp_path)
    for path in (root / EVAL_CASES).glob("eval-drift-*.yaml"):
        text = path.read_text(encoding="utf-8")
        start = text.index('    until: "') + len('    until: "')
        end = text.index('"', start)
        path.write_text(text[:start] + "2026-03-02T12:00:00Z" + text[end:], encoding="utf-8")
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    assert report.timelines >= 10
    assert report.windows == 0
    rendered = [f.render() for f in report.findings]
    message = f"{EVAL_CASES}: PGC016 the {report.timelines} timelines of drift end before any"
    assert any(line.startswith(message) for line in rendered), rendered


# ------------------------------------------------------------------ sources of drift

SAMPLED = "eval-drift-sampling-scores-only-sampled-runs"
REEVALUATED = "eval-drift-scheduled-re-evaluation-breaches"
SHIFTED = "eval-drift-distribution-shift-at-constant-score-breaches"
AT_THRESHOLD = "eval-drift-distribution-shift-at-the-threshold-holds"
VECTORS = "<!-- sampling-vectors -->"


def _sampling_rows(chapter: str) -> list[list[str]]:
    lines = chapter.split(VECTORS, 1)[1].strip("\n").splitlines()
    rows: list[list[str]] = []
    for line in lines[2:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip().strip("`") for cell in line.strip().strip("|").split("|")])
    return rows


def _sampling_row_problems(rows: list[list[str]], samples: list[str]) -> list[str]:
    problems: list[str] = []
    for run_id, written_bytes, integer, bucket_text, *cells in rows:
        computed = sampling_integer(run_id)
        if written_bytes != f"{computed:016x}" or integer != str(computed):
            problems.append(f"{run_id}: the bytes or the integer are not what the hash gives")
        if bucket_text != str(sampling_bucket(run_id)):
            problems.append(f"{run_id}: the sampling bucket is not {sampling_bucket(run_id)}")
        for sample, cell in zip(samples, cells, strict=True):
            expected = "yes" if is_sampled(run_id, Fraction(Decimal(sample))) else "no"
            if cell != expected:
                problems.append(f"{run_id} at {sample}: the table says {cell}, not {expected}")
    return problems


def test_the_sampling_vectors_of_the_chapter_are_computed_again() -> None:
    chapter = (REPOSITORY_ROOT / "semantics/host/drift.md").read_text(encoding="utf-8")
    rows = _sampling_rows(chapter)
    assert len(rows) >= 7
    assert _sampling_row_problems(rows, ["0.25", "0.5", "1"]) == []
    # a bucket exactly at a threshold is in the table, and it is not sampled there
    assert any(row[3] == "5000" and row[5] == "no" for row in rows)
    seeded = [list(row) for row in rows]
    seeded[0][3] = "1"
    seeded[1][4] = "no"
    problems = _sampling_row_problems(seeded, ["0.25", "0.5", "1"])
    assert len(problems) == 2, problems


def test_the_sampling_bucket_is_not_the_bucket_of_a_canary() -> None:
    """The bytes differ, so a sample does not follow the assignment to a canary."""
    assert sampling_bucket("run-000147") == 5000
    assert not is_sampled("run-000147", Fraction(1, 2))
    assert is_sampled("run-002217", Fraction(1, 2))
    assert all(is_sampled(f"run-{n}", Fraction(1)) for n in range(200))
    assert any(sampling_bucket(f"run-{n}") != rollout_bucket(f"run-{n}") for n in range(10))


def _run(
    steps: tuple[str, ...] = (),
    tools: tuple[str, ...] = (),
    tokens: int = 0,
    overridden: bool = False,
    lighting: str | None = None,
) -> TimedRun:
    features = Features(
        frozenset(steps), frozenset(tools), tokens, overridden, {"lighting": lighting}
    )
    return TimedRun("run", START, None, features)


def test_branches_and_tool_calls_take_the_share_that_moved_most() -> None:
    base = [_run(("a", "b")), _run(("a", "b")), _run(("a",)), _run(("a",))]
    window = [_run(("a", "c")), _run(("a", "b")), _run(("a",)), _run(("a",))]
    # b: 1/2 -> 1/4, c: 0 -> 1/4; a step visited twice counts once
    assert distance("branches", base, window) == Fraction(1, 4)
    looped = [_run(("a", "b", "a")) for _ in range(4)]
    assert distance("branches", [_run(("a", "b"))] * 4, looped) == 0
    assert distance("branches", [_run()], [_run()]) == 0
    assert distance("toolCalls", [_run(tools=("x",))], [_run()]) == 1
    assert distance("toolCalls", [_run()], [_run()]) == 0


def test_tokens_change_relative_to_the_greater_mean() -> None:
    assert distance("tokens", [_run(tokens=332)] * 2, [_run(tokens=498)] * 2) == Fraction(1, 3)
    assert distance("tokens", [_run(tokens=498)] * 2, [_run(tokens=332)] * 2) == Fraction(1, 3)
    assert distance("tokens", [_run()], [_run()]) == 0
    assert distance("tokens", [_run()], [_run(tokens=5)]) == 1


def test_overrides_and_inputs_are_total_variation_distances() -> None:
    assert distance("overrides", [_run()] * 4, [_run(overridden=True)] * 3 + [_run()]) == Fraction(
        3, 4
    )
    base = [_run(lighting="daylight")] * 4
    window = [_run(lighting="daylight")] * 2 + [_run(lighting="lamp"), _run()]
    assert distance("inputs/lighting", base, window) == Fraction(1, 2)
    assert distance("inputs/lighting", base, base) == 0


def _timed(hours: float, score: str | None, **features: object) -> TimedRun:
    scores = None if score is None else {"m": Fraction(score)}
    return TimedRun(
        f"run-{hours}",
        START + int(hours * HOUR_NS),
        scores,
        Features(**features),  # type: ignore[arg-type]
    )


def test_unsampled_runs_count_for_the_distribution_but_not_for_min_runs_of_sampling() -> None:
    gate = Gate(DAY, 2, Fraction(1, 20), measures={"overrides": Fraction(1, 4)})
    timeline = Timeline(
        START,
        START + 48 * HOUR_NS,
        [
            _timed(1, "0.9"),
            _timed(2, None),
            _timed(25, "0.1"),
            _timed(26, None, overridden=True),
            _timed(27, None, overridden=True),
        ],
    )
    first, second = analyse(timeline, gate, BASELINE, MEAN)
    assert first.verdicts == {"sampling": INSUFFICIENT, "distribution": HELD}
    assert first.baseline is first
    assert second.verdicts == {"sampling": INSUFFICIENT, "distribution": BREACHED}
    assert second.baseline is first
    assert second.measures["overrides"].distance == Fraction(2, 3)
    assert breaches([first, second]) == [(second, "distribution")]


def test_a_re_evaluation_is_its_own_source_and_its_events_come_first() -> None:
    gate = Gate(DAY, 1, Fraction(1, 20), reevaluate=True)
    timeline = Timeline(START, START + 72 * HOUR_NS, [_timed(25, "0.5")])
    again = [
        Reevaluation(2, {"m": Fraction(1)}),
        Reevaluation(2, {"m": Fraction(4, 5)}),
        Reevaluation(2, None),
    ]
    found = analyse(timeline, gate, BASELINE, MEAN, again)
    assert [w.verdicts for w in found] == [
        {"sampling": INSUFFICIENT, "evaluation": HELD},
        {"sampling": BREACHED, "evaluation": BREACHED},
        {"sampling": INSUFFICIENT, "evaluation": INSUFFICIENT},
    ]
    assert [(w.start, s) for w, s in breaches(found)] == [
        (found[1].start, "evaluation"),
        (found[1].start, "sampling"),
    ]
    assert found[1].reevaluated["m"].drift == Fraction(1, 10)
    assert analyse(timeline, gate, None, MEAN, again)[1].verdicts["evaluation"] == INSUFFICIENT


def _answers_of_an_unsampled_run(case: Json) -> None:
    at(case, "given", "timeline", "runs", 2)["answers"] = {
        "reading-plausible": {"output": {"score": Decimal("0.9")}}
    }


def _sampled_run_without_answers(case: Json) -> None:
    del at(case, "given", "timeline", "runs", 0)["answers"]


def _run_without_observation(case: Json) -> None:
    del at(case, "given", "timeline", "runs", 0)["observation"]


def _input_of_another_type(case: Json) -> None:
    at(case, "given", "timeline", "runs", 0)["input"] = {"lighting": "candle"}


def _one_re_evaluation_too_few(case: Json) -> None:
    items(case, "given", "timeline", "reevaluations").pop()


def _re_evaluations_without_reevaluate(case: Json) -> None:
    del at(_policy(case), "gates", "drift")["reevaluate"]


def _re_evaluation_without_an_answer(case: Json) -> None:
    again = at(case, "given", "timeline", "reevaluations", 0)
    items(again, "answers").pop()


SEEDS_SOURCES = [
    (SAMPLED, _answers_of_an_unsampled_run, "is not sampled at 0.5 and gives answers"),
    (SAMPLED, _sampled_run_without_answers, "does not give exactly the drift metrics"),
    (SHIFTED, _run_without_observation, "gives no observation"),
    (AT_THRESHOLD, _input_of_another_type, "the `input` of run 0 of the timeline is not valid"),
    (REEVALUATED, _one_re_evaluation_too_few, "gives 2 scheduled re-evaluations"),
    (REEVALUATED, _re_evaluations_without_reevaluate, "but the drift gate does not re-evaluate"),
    (
        REEVALUATED,
        _re_evaluation_without_an_answer,
        "scheduled re-evaluation 0: no answer of the metric 'reading-plausible' for the record",
    ),
]


@pytest.mark.parametrize(("identifier", "seed", "fragment"), SEEDS_SOURCES)
def test_a_timeline_of_a_source_that_does_not_hold_together_is_a_finding(
    identifier: str,
    seed: Callable[[Json], None],
    fragment: str,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(identifier)
    assert findings(case, repository_schemas, repository_table) == []
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert any(line.startswith("PGC016 /given") and fragment in line for line in found), found


def _other_source(case: Json) -> None:
    at(case, "expect", "breaches", 0)["source"] = "evaluation"


def _sources_in_the_other_order(case: Json) -> None:
    items(case, "expect", "breaches").reverse()


def _distance_at_its_threshold_breached(case: Json) -> None:
    breach = at(case, "expect", "breaches", 0, "measures")
    at(breach, "overrides")["breached"] = True


def _other_baseline_window(case: Json) -> None:
    at(case, "expect", "breaches", 0, "baseline")["runs"] = 3


def _unsampled_runs_counted(case: Json) -> None:
    at(case, "expect", "breaches", 0)["runs"] = 5


@pytest.mark.parametrize(
    ("identifier", "seed"),
    [
        (SAMPLED, _other_source),
        (SAMPLED, _unsampled_runs_counted),
        (REEVALUATED, _sources_in_the_other_order),
        (SHIFTED, _other_baseline_window),
        (AT_THRESHOLD, _distance_at_its_threshold_breached),
    ],
)
def test_wrong_breaches_of_a_source_are_a_finding(
    identifier: str,
    seed: Callable[[Json], None],
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    case = load(identifier)
    seed(case)
    found = findings(case, repository_schemas, repository_table)
    assert len(found) == 1, found
    assert found[0].startswith("PGC019 /expect/breaches"), found


def test_a_distance_in_another_form_is_a_finding(
    repository_schemas: SchemaSet, repository_table: DiagnosticTable
) -> None:
    case = load(AT_THRESHOLD)
    at(case, "expect", "breaches", 0, "measures", "inputs", "lighting")["distance"] = "0.50"
    found = findings(case, repository_schemas, repository_table)
    pointer = "/expect/breaches/0/measures/inputs/lighting/distance"
    assert any(line.startswith(f"PGC018 {pointer} ") for line in found), found


@pytest.mark.parametrize(
    ("pattern", "message"),
    [
        (SAMPLED, "no eval case gives a live run of a timeline that is not sampled"),
        (REEVALUATED, "no eval case gives a scheduled re-evaluation"),
        ("eval-drift-distribution-*", "no eval case compares a window with a distribution"),
    ],
)
def test_a_suite_without_a_source_is_a_finding(
    pattern: str,
    message: str,
    tmp_path: Path,
    repository_schemas: SchemaSet,
    repository_table: DiagnosticTable,
) -> None:
    root = _copy_repository(tmp_path)
    for path in (root / EVAL_CASES).glob(f"{pattern}.yaml"):
        path.unlink()
    report = check_eval_cases(root, list_files(root), repository_schemas, repository_table)
    rendered = [f.render() for f in report.findings]
    assert any(line.startswith(f"{EVAL_CASES}: PGC016 {message}") for line in rendered), rendered
