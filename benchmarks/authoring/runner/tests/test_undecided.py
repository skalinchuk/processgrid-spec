"""An answer the checker cannot decide (`PGB007`): it suspends the run before any further call,
counts in no number, and is checked again before a continued run calls a model."""

from __future__ import annotations

import io
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from authoring_runner.checking import CheckOutcome, run_check
from authoring_runner.config import load_config
from authoring_runner.fake import FakeModel, FakeScript
from authoring_runner.jsonvalue import JsonObject, JsonValue, as_list, as_object, read_json
from authoring_runner.loop import RunOutcome, UndecidedError, rescore, run_benchmark
from authoring_runner.model import CallContext, Message, ModelResponse
from authoring_runner.providers import Secrets
from authoring_runner.recording import Recorder
from authoring_runner.tasks import discover_tasks
from authoring_runner.taxonomy import write_taxonomy

from .conftest import StubChecker, StubResult, fake_model, write_config
from .test_run import cells, run_cli

SCRIPT = {"answers": {"route-sample": {"cel": [{"wrong": "misspelt-field"}, {"solution": True}]}}}
CELL = ("route-sample", "big", "cel")
ROUND_0 = Path("recordings/route-sample/big/cel/round-0.json")


def undecided_validity(path: str) -> StubResult:
    """What the checker gives when its engine misses the deadline of validation."""
    found: dict[str, JsonValue] = {
        "code": "PGB007",
        "message": "The checker could not decide.",
        "source": path,
        "pointer": "",
    }
    return StubResult(False, (found,), {"validity": False, "assertions": False, "behaviour": False})


def undecided_case(path: str) -> StubResult:
    """What the checker gives when its engine misses the deadline of one behaviour case."""
    found: list[dict[str, JsonValue]] = [
        {"code": "PGB003", "message": "a wrong value", "source": path, "pointer": "/x"},
        {"code": "PGB007", "message": "could not decide", "source": path, "pointer": "/x"},
    ]
    return StubResult(False, tuple(found), {"validity": True, "assertions": True})


UNDECIDED = {"validity": undecided_validity, "evaluation": undecided_case}


@dataclass
class Events:
    """The calls of the model and of the checker, in order."""

    log: list[str] = field(default_factory=list[str])


@dataclass
class UndecidingChecker(StubChecker):
    """The stub checker, except that it cannot decide the cell ``CELL`` while ``deciding`` is
    false."""

    events: Events = field(default_factory=Events)
    kind: str = "validity"
    deciding: bool = False
    undecided_calls: int = 0

    def __call__(self, task_dir: Path, language: str, files: Mapping[str, str]) -> StubResult:
        self.events.log.append(f"check {task_dir.name} {language}")
        if (task_dir.name, language) == (CELL[0], CELL[2]) and not self.deciding:
            self.undecided_calls += 1
            return UNDECIDED[self.kind]("processes/route.yaml")
        return super().__call__(task_dir, language, files)


@dataclass
class CountingModel:
    """The scripted model, counting every call and logging it beside the checker's."""

    inner: FakeModel
    events: Events

    @property
    def calls(self) -> int:
        return len(self.inner.calls)

    def complete(self, messages: tuple[Message, ...], context: CallContext) -> ModelResponse:
        self.events.log.append(f"call {context.task_id} {context.language} {context.round}")
        return self.inner.complete(messages, context)


def run_once(
    tmp_path: Path, bench: Path, checker: StubChecker, events: Events, name: str = "results"
) -> tuple[RunOutcome, CountingModel, Recorder]:
    config_path = write_config(
        tmp_path / "conf", [fake_model("big", "frontier")], SCRIPT, languages=["cel"]
    )
    config = load_config(config_path)
    model = CountingModel(FakeModel(FakeScript.parse(SCRIPT), bench), events)
    recorder = Recorder(tmp_path / "runs" / name, Secrets(), stream=io.StringIO())
    outcome = run_benchmark(
        config,
        bench,
        tasks=discover_tasks(bench),
        models={"big": model},
        check=checker,
        recorder=recorder,
    )
    return outcome, model, recorder


@pytest.mark.parametrize("kind", ["validity", "evaluation"])
def test_an_undecided_answer_suspends_the_run_before_any_further_call(
    tmp_path: Path, bench: Path, kind: str
) -> None:
    events = Events()
    checker = UndecidingChecker(events=events, kind=kind)
    outcome, model, recorder = run_once(tmp_path, bench, checker, events)
    assert outcome.status == "suspended"
    assert "could not decide" in outcome.message
    # The undecided answer is the last thing that happened: no correction round was bought for
    # it, and no other cell was called after it.
    assert events.log[-2:] == ["call route-sample cel 0", "check route-sample cel"]
    assert model.calls == sum(1 for e in events.log if e.startswith("call"))
    # The answer is kept, with the verdict the checker could not give.
    record = as_object(read_json(recorder.root / ROUND_0), "round")
    assert record["status"] == "undecided"
    assert "PGB007" in json.dumps(record["check"])
    assert "misspelt" in str(record["text"]) or "```" in str(record["text"])
    assert isinstance(record["response"], dict)
    # It counts in no number: no attempt, no tokens, no cost; the run is incomplete.
    scores = outcome.scores
    row = cells(scores)[CELL]
    assert (row["attempts"], row["solved"], row["solved_first"], row["complete"]) == (
        0, False, False, False,
    )  # fmt: skip
    assert (row["input_tokens"], row["output_tokens"], row["cost_usd"]) == (0, 0, 0.0)
    totals = as_object(scores["totals"], "totals")
    assert totals["calls"] == model.calls - 1
    assert scores["complete"] is False
    run = as_object(read_json(recorder.run_path()), "run")
    assert run["status"] == "suspended"


def test_a_continued_run_checks_the_answer_again_before_any_call(
    tmp_path: Path, bench: Path
) -> None:
    events = Events()
    checker = UndecidingChecker(events=events)
    run_once(tmp_path, bench, checker, events)
    before = len(events.log)

    checker.deciding = True
    outcome, model, recorder = run_once(tmp_path, bench, checker, events)
    assert outcome.status == "complete"
    resumed = events.log[before:]
    # The saved answer is checked first, then the run goes on: the wrong answer is now a
    # decided failure, so its correction round is the first call.
    assert resumed[:2] == ["check route-sample cel", "call route-sample cel 1"]
    record = as_object(read_json(recorder.root / ROUND_0), "round")
    assert record["status"] == "ok"
    assert as_object(record["check"], "check")["solved"] is False

    # The numbers are those of a run whose checker decided every answer at once.
    reference_events = Events()
    reference = UndecidingChecker(events=reference_events, deciding=True)
    expected, _, _ = run_once(tmp_path / "other", bench, reference, reference_events)
    assert outcome.scores == expected.scores
    assert model.calls == sum(1 for e in reference_events.log if e.startswith("call")) - (
        sum(1 for e in events.log[:before] if e.startswith("call"))
    )
    assert rescore(bench, StubChecker(), recorder) == outcome.scores


def test_a_continued_run_stays_suspended_while_the_answer_is_undecided(
    tmp_path: Path, bench: Path
) -> None:
    events = Events()
    checker = UndecidingChecker(events=events)
    run_once(tmp_path, bench, checker, events)
    before = len(events.log)

    outcome, model, recorder = run_once(tmp_path, bench, checker, events)
    assert outcome.status == "suspended"
    assert model.calls == 0
    assert events.log[before:] == ["check route-sample cel"]
    assert checker.undecided_calls == 2
    record = as_object(read_json(recorder.root / ROUND_0), "round")
    assert record["status"] == "undecided"
    assert "checking it again before any call" in (recorder.root / "run.log").read_text()


def test_a_rescoring_that_cannot_decide_gives_no_numbers(tmp_path: Path, bench: Path) -> None:
    events = Events()
    outcome, _, recorder = run_once(
        tmp_path, bench, UndecidingChecker(events=events, deciding=True), events
    )
    assert outcome.status == "complete"
    with pytest.raises(UndecidedError, match=r"route-sample/big/cel round 0"):
        rescore(bench, UndecidingChecker(), recorder)

    # Replaying the run (rescore --check) and re-scoring it fail, naming the answer, and write
    # nothing.
    args = ("rescore", "--results", str(recorder.root), "--bench", str(bench))
    code, out, _ = run_cli(*args, "--check", check=UndecidingChecker())
    assert code == 1
    assert "could not decide 2 recorded answers" in out
    assert "route-sample/big/cel round 0" in out
    code, out, _ = run_cli(*args, check=UndecidingChecker())
    assert (code, "could not decide" in out) == (1, True)
    assert not (recorder.root / "rescore.json").exists()
    code, out, _ = run_cli(*args, "--check", check=StubChecker())
    assert (code, "the same numbers" in out) == (0, True)


def _compare(results: Path, bench: Path, output: Path, check: StubChecker) -> tuple[int, str]:
    code, out, _ = run_cli(
        "compare", "--results", str(results), "--bench", str(bench),
        "--backend", "reference", "--output", str(output), check=check,
    )  # fmt: skip
    return code, out


def _rows(output: Path) -> dict[tuple[str, str, str], JsonObject]:
    comparison = as_object(read_json(output), "comparison")
    rows = [as_object(r, "row") for r in as_list(comparison["cells"], "cells")]
    return {(str(r["task"]), str(r["model"]), str(r["language"])): r for r in rows}


def test_an_answer_the_backend_cannot_decide_is_left_out_of_the_comparison(
    tmp_path: Path, bench: Path
) -> None:
    events = Events()
    _, _, recorder = run_once(
        tmp_path, bench, UndecidingChecker(events=events, deciding=True), events
    )
    output = tmp_path / "comparison.json"
    code, out = _compare(recorder.root, bench, output, UndecidingChecker())
    assert code == 1
    assert "UNDECIDED route-sample big cel" in out
    assert "3 cells, 2 same, 0 differ, 1 undecided" in out
    row = _rows(output)[CELL]
    assert (row["same"], row["undecided"], row["backend"]) == (None, True, None)
    rounds = [as_object(r, "round") for r in as_list(row["rounds"], "rounds")]
    assert [(r["backend"], r.get("undecided")) for r in rounds] == [(None, True), (None, True)]
    summary = as_object(as_object(read_json(output), "c")["summary"], "summary")
    assert (summary["same"], summary["differ"], summary["undecided"]) == (2, 0, 1)
    assert as_object(summary["solved"], "solved") == {"recorded": 2, "backend": 2}


def test_an_answer_the_run_left_undecided_is_left_out_of_the_comparison(
    tmp_path: Path, bench: Path
) -> None:
    events = Events()
    _, _, recorder = run_once(tmp_path, bench, UndecidingChecker(events=events), events)
    output = tmp_path / "comparison.json"
    code, out = _compare(recorder.root, bench, output, StubChecker())
    assert code == 1
    assert "UNDECIDED route-sample big cel" in out
    row = _rows(output)[CELL]
    assert (row["same"], row["undecided"]) == (None, True)
    assert row["rounds"] == []


def test_the_taxonomy_counts_no_undecided_answer(tmp_path: Path, bench: Path) -> None:
    events = Events()
    _, _, recorder = run_once(tmp_path, bench, UndecidingChecker(events=events), events)
    out = io.StringIO()
    write_taxonomy(recorder.root, out)
    assert out.getvalue().startswith("Counted from 1 recorded rounds of 1 cells")


@pytest.mark.parametrize(
    ("checks", "undecided"),
    [({"validity": True, "behaviour": None}, True), ({"validity": True}, False)],
)
def test_a_check_without_a_value_is_undecided(
    checks: dict[str, bool | None], undecided: bool
) -> None:
    @dataclass(frozen=True)
    class Result:
        solved: bool
        diagnostics: tuple[dict[str, JsonValue], ...]
        checks: dict[str, bool | None]

    def check(task_dir: Path, language: str, files: Mapping[str, str]) -> Result:
        del task_dir, language, files
        return Result(False, (), checks)

    outcome = run_check(check, Path(), "cel", {})
    assert outcome.undecided is undecided
    assert CheckOutcome.from_json(outcome.to_json()).undecided is undecided
